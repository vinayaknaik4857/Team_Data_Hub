"""GitHub REST API v3 connector (repos, PRs, issues, commits, users)."""

import re
from collections.abc import Iterator
from datetime import UTC, datetime
from typing import Any

import httpx

from app.integrations.base import (
    BaseConnector,
    ConnectorAuthContext,
    ConnectorAuthError,
    ConnectorError,
    ConnectorRateLimitError,
    HealthStatus,
    NormalisedEntity,
    RawBatch,
    RawBatchItem,
    ValidationResult,
)

ISSUE_KEY_RE = re.compile(r"\b([A-Z][A-Z0-9]+-\d+)\b")


def _parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)
    except ValueError:
        return None


def _extract_next_link(link_header: str | None) -> str | None:
    if not link_header:
        return None
    for part in link_header.split(","):
        segs = [s.strip() for s in part.split(";")]
        if len(segs) >= 2 and segs[1] == 'rel="next"':
            return segs[0].strip("<>")
    return None


class GitHubConnector(BaseConnector):
    provider_name = "github"
    default_interval_minutes = 15

    def __init__(self, http_client: httpx.Client | None = None) -> None:
        self._http_client = http_client

    def _headers(self, auth: ConnectorAuthContext) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {auth.access_token}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }

    def _get(
        self, client: httpx.Client, url: str, auth: ConnectorAuthContext, params: dict | None = None
    ) -> httpx.Response:
        resp = client.get(url, headers=self._headers(auth), params=params)
        if resp.status_code in {401, 403}:
            if resp.headers.get("X-RateLimit-Remaining") == "0":
                reset_ts = int(resp.headers.get("X-RateLimit-Reset", "0") or 0)
                wait = max(5, reset_ts - int(datetime.now(UTC).timestamp()))
                raise ConnectorRateLimitError(
                    "GitHub rate limit exhausted.", retry_after_seconds=wait
                )
            raise ConnectorAuthError(
                f"GitHub authentication/permission error ({resp.status_code})."
            )
        if resp.status_code == 429:
            retry_after = int(resp.headers.get("Retry-After", "60") or 60)
            raise ConnectorRateLimitError(
                "GitHub HTTP 429 rate limited.", retry_after_seconds=retry_after
            )
        if resp.status_code >= 400:
            raise ConnectorError(f"GitHub API error {resp.status_code} on {url}")
        return resp

    def authenticate(self, credentials: dict[str, Any]) -> ConnectorAuthContext:
        token = str(credentials.get("access_token") or "").strip()
        if not token:
            raise ConnectorAuthError("GitHub credentials missing access_token.")
        return ConnectorAuthContext(
            provider=self.provider_name,
            access_token=token,
            workspace_id=str(
                credentials.get("org") or credentials.get("workspace_id") or "default"
            ),
            base_url=str(credentials.get("base_url") or "https://api.github.com").rstrip("/"),
            extra={"repos": credentials.get("repos") or []},
        )

    def health_check(self, auth: ConnectorAuthContext) -> HealthStatus:
        owns = self._http_client is None
        client = self._http_client or httpx.Client(timeout=15.0)
        try:
            resp = self._get(client, f"{auth.base_url}/user", auth)
            data = resp.json()
            return HealthStatus(
                ok=True,
                provider=self.provider_name,
                message="GitHub API reachable",
                details={
                    "login": data.get("login"),
                    "rate_limit_remaining": resp.headers.get("X-RateLimit-Remaining"),
                },
            )
        except ConnectorError as exc:
            return HealthStatus(ok=False, provider=self.provider_name, message=str(exc))
        finally:
            if owns:
                client.close()

    def fetch_data(
        self,
        auth: ConnectorAuthContext,
        *,
        cursor: dict[str, Any] | None = None,
        since: datetime | None = None,
    ) -> Iterator[RawBatch]:
        owns = self._http_client is None
        client = self._http_client or httpx.Client(timeout=20.0)
        since_iso = since or _parse_iso((cursor or {}).get("since"))
        since_param = since_iso.isoformat().replace("+00:00", "Z") if since_iso else None
        try:
            # 1. Fetch repositories
            configured_repos: list[str] = list(auth.extra.get("repos") or [])
            repo_full_names: list[str] = []
            url: str | None = (
                f"{auth.base_url}/orgs/{auth.workspace_id}/repos"
                if auth.workspace_id not in {"", "default", "personal"}
                else f"{auth.base_url}/user/repos"
            )
            params: dict[str, Any] | None = {"per_page": 50, "sort": "updated"}
            while url:
                resp = self._get(client, url, auth, params=params)
                repos = resp.json()
                batch_items: list[RawBatchItem] = []
                for repo in repos:
                    full_name = str(repo.get("full_name") or "")
                    if configured_repos and full_name not in configured_repos:
                        continue
                    repo_full_names.append(full_name)
                    batch_items.append(
                        RawBatchItem(
                            record_type="repo",
                            external_record_id=str(repo["id"]),
                            payload=repo,
                            source_updated_at=_parse_iso(repo.get("updated_at")),
                        )
                    )
                if batch_items:
                    yield RawBatch(
                        items=batch_items, next_cursor={"since": since_param}, has_more=True
                    )
                url = _extract_next_link(resp.headers.get("Link"))
                params = None

            # 2. Fetch PRs, issues, commits per repository
            for full_name in repo_full_names[:20]:
                # Pull Requests
                pr_url: str | None = f"{auth.base_url}/repos/{full_name}/pulls"
                pr_params: dict[str, Any] | None = {
                    "state": "all",
                    "sort": "updated",
                    "direction": "desc",
                    "per_page": 50,
                }
                while pr_url:
                    resp = self._get(client, pr_url, auth, params=pr_params)
                    prs = resp.json()
                    items: list[RawBatchItem] = []
                    stop_early = False
                    for pr in prs:
                        updated = _parse_iso(pr.get("updated_at"))
                        if since_iso and updated and updated < since_iso:
                            stop_early = True
                            break
                        pr_copy = dict(pr)
                        pr_copy["_repo_full_name"] = full_name
                        items.append(
                            RawBatchItem(
                                record_type="pr",
                                external_record_id=f"{full_name}#pr#{pr['number']}",
                                payload=pr_copy,
                                source_updated_at=updated,
                            )
                        )
                    if items:
                        yield RawBatch(
                            items=items, next_cursor={"since": since_param}, has_more=not stop_early
                        )
                    pr_url = None if stop_early else _extract_next_link(resp.headers.get("Link"))
                    pr_params = None

                # Issues (excluding PR duplicates returned by GitHub issues endpoint)
                iss_params: dict[str, Any] = {"state": "all", "per_page": 50}
                if since_param:
                    iss_params["since"] = since_param
                resp = self._get(
                    client, f"{auth.base_url}/repos/{full_name}/issues", auth, params=iss_params
                )
                issue_items: list[RawBatchItem] = []
                for issue in resp.json():
                    if "pull_request" in issue:
                        continue
                    issue_copy = dict(issue)
                    issue_copy["_repo_full_name"] = full_name
                    issue_items.append(
                        RawBatchItem(
                            record_type="issue",
                            external_record_id=f"{full_name}#issue#{issue['number']}",
                            payload=issue_copy,
                            source_updated_at=_parse_iso(issue.get("updated_at")),
                        )
                    )
                if issue_items:
                    yield RawBatch(
                        items=issue_items, next_cursor={"since": since_param}, has_more=False
                    )

                # Recent Commits
                cm_params: dict[str, Any] = {"per_page": 30}
                if since_param:
                    cm_params["since"] = since_param
                resp = self._get(
                    client, f"{auth.base_url}/repos/{full_name}/commits", auth, params=cm_params
                )
                commit_items: list[RawBatchItem] = []
                for commit in resp.json():
                    commit_copy = dict(commit)
                    commit_copy["_repo_full_name"] = full_name
                    author_date = ((commit.get("commit") or {}).get("author") or {}).get("date")
                    commit_items.append(
                        RawBatchItem(
                            record_type="commit",
                            external_record_id=str(commit["sha"]),
                            payload=commit_copy,
                            source_updated_at=_parse_iso(author_date),
                        )
                    )
                if commit_items:
                    yield RawBatch(
                        items=commit_items, next_cursor={"since": since_param}, has_more=False
                    )
        finally:
            if owns:
                client.close()

    def validate_response(self, record_type: str, payload: dict[str, Any]) -> ValidationResult:
        required_map: dict[str, tuple[str, ...]] = {
            "repo": ("id", "full_name"),
            "pr": ("number", "title", "state"),
            "issue": ("number", "title", "state"),
            "commit": ("sha", "commit"),
            "user": ("id", "login"),
        }
        required = required_map.get(record_type, ("id",))
        errors = [
            {"field": field_name, "code": "MISSING_REQUIRED_FIELD"}
            for field_name in required
            if not payload.get(field_name)
        ]
        if not errors:
            return ValidationResult(valid=True, status="VALID", errors=[])
        status = "PARTIAL" if len(errors) < len(required) else "INVALID"
        return ValidationResult(valid=False, status=status, errors=errors)

    def normalise(self, record_type: str, payload: dict[str, Any]) -> list[NormalisedEntity]:
        if record_type == "repo":
            return [
                NormalisedEntity(
                    entity_kind="project",
                    external_record_id=str(payload.get("id")),
                    record_type="repo",
                    data={
                        "key": payload.get("full_name"),
                        "name": payload.get("name") or payload.get("full_name"),
                        "description": payload.get("description"),
                        "url": payload.get("html_url"),
                        "status": "ARCHIVED" if payload.get("archived") else "ACTIVE",
                        "last_activity_at": _parse_iso(payload.get("updated_at")),
                    },
                )
            ]

        if record_type == "pr":
            repo = payload.get("_repo_full_name") or ""
            number = payload.get("number")
            title = str(payload.get("title") or "")
            body = str(payload.get("body") or "")
            state = str(payload.get("state") or "open").lower()
            merged = bool(payload.get("merged_at"))
            status = "DONE" if merged else ("CLOSED" if state == "closed" else "IN_REVIEW")
            referenced_keys = sorted(set(ISSUE_KEY_RE.findall(f"{title} {body}")))
            ext_id = f"{repo}#pr#{number}" if repo else str(payload.get("id"))
            author = (payload.get("user") or {}).get("login")
            updated_at = _parse_iso(payload.get("updated_at"))
            return [
                NormalisedEntity(
                    entity_kind="pr",
                    external_record_id=ext_id,
                    record_type="pr",
                    data={
                        "title": title[:500],
                        "task_type": "PR",
                        "status": status,
                        "priority": "MEDIUM",
                        "external_assignee": author,
                        "source_url": payload.get("html_url"),
                        "source_created_at": _parse_iso(payload.get("created_at")),
                        "source_updated_at": updated_at,
                        "resolved_at": _parse_iso(
                            payload.get("merged_at") or payload.get("closed_at")
                        ),
                        "repo_full_name": repo,
                        "referenced_issue_keys": referenced_keys,
                    },
                ),
                NormalisedEntity(
                    entity_kind="activity",
                    external_record_id=ext_id,
                    record_type="pr",
                    data={
                        "activity_type": "PR_MERGED" if merged else "PR_OPENED",
                        "external_actor": author,
                        "title": f"PR #{number}: {title}"[:500],
                        "summary": f"Referenced keys: {', '.join(referenced_keys)}"
                        if referenced_keys
                        else None,
                        "external_ref": ext_id,
                        "source_url": payload.get("html_url"),
                        "occurred_at": _parse_iso(
                            payload.get("merged_at") or payload.get("created_at")
                        )
                        or datetime.now(UTC),
                        "repo_full_name": repo,
                    },
                ),
            ]

        if record_type == "issue":
            repo = payload.get("_repo_full_name") or ""
            number = payload.get("number")
            state = str(payload.get("state") or "open").lower()
            ext_id = f"{repo}#issue#{number}" if repo else str(payload.get("id"))
            return [
                NormalisedEntity(
                    entity_kind="issue",
                    external_record_id=ext_id,
                    record_type="issue",
                    data={
                        "title": str(payload.get("title") or "")[:500],
                        "task_type": "ISSUE",
                        "status": "CLOSED" if state == "closed" else "OPEN",
                        "priority": "MEDIUM",
                        "external_assignee": ((payload.get("assignee") or {}).get("login")),
                        "source_url": payload.get("html_url"),
                        "source_created_at": _parse_iso(payload.get("created_at")),
                        "source_updated_at": _parse_iso(payload.get("updated_at")),
                        "resolved_at": _parse_iso(payload.get("closed_at")),
                        "repo_full_name": repo,
                    },
                )
            ]

        if record_type == "commit":
            commit_obj = payload.get("commit") or {}
            message = str(commit_obj.get("message") or "").splitlines()[0][:500]
            author_login = (payload.get("author") or {}).get("login") or (
                (commit_obj.get("author") or {}).get("name")
            )
            occurred = _parse_iso((commit_obj.get("author") or {}).get("date")) or datetime.now(UTC)
            sha = str(payload.get("sha") or "")
            return [
                NormalisedEntity(
                    entity_kind="activity",
                    external_record_id=sha,
                    record_type="commit",
                    data={
                        "activity_type": "COMMIT",
                        "external_actor": author_login,
                        "title": message or f"Commit {sha[:8]}",
                        "summary": str(commit_obj.get("message") or "")[:500],
                        "external_ref": sha,
                        "source_url": payload.get("html_url"),
                        "occurred_at": occurred,
                        "repo_full_name": payload.get("_repo_full_name"),
                    },
                )
            ]

        if record_type == "user":
            return [
                NormalisedEntity(
                    entity_kind="user",
                    external_record_id=str(payload.get("id")),
                    record_type="user",
                    data={"handle": payload.get("login"), "email": payload.get("email")},
                )
            ]
        return []
