"""Jira Cloud REST API v3 connector (projects, issues, statuses, priorities, assignees)."""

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


def _parse_iso(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return datetime.fromisoformat(value.replace("Z", "+00:00")).astimezone(UTC)
    except ValueError:
        return None


def _map_jira_status(status_name: str, category_key: str | None = None) -> str:
    cat = (category_key or "").lower()
    name = (status_name or "").lower()
    if cat == "done" or any(w in name for w in ("done", "resolved", "closed")):
        return "DONE"
    if "review" in name:
        return "IN_REVIEW"
    if cat == "indeterminate" or "progress" in name:
        return "IN_PROGRESS"
    return "OPEN"


def _map_jira_priority(priority_name: str | None) -> str:
    name = (priority_name or "").lower()
    if any(w in name for w in ("highest", "blocker", "critical")):
        return "CRITICAL"
    if "high" in name:
        return "HIGH"
    if any(w in name for w in ("low", "lowest", "minor")):
        return "LOW"
    return "MEDIUM"


class JiraConnector(BaseConnector):
    provider_name = "jira"
    default_interval_minutes = 15

    def __init__(self, http_client: httpx.Client | None = None) -> None:
        self._http_client = http_client

    def _headers(self, auth: ConnectorAuthContext) -> dict[str, str]:
        return {
            "Authorization": f"Bearer {auth.access_token}",
            "Accept": "application/json",
        }

    def _get(
        self, client: httpx.Client, url: str, auth: ConnectorAuthContext, params: dict | None = None
    ) -> httpx.Response:
        resp = client.get(url, headers=self._headers(auth), params=params)
        if resp.status_code in {401, 403}:
            raise ConnectorAuthError(f"Jira authentication/permission error ({resp.status_code}).")
        if resp.status_code == 429:
            retry_after = int(resp.headers.get("Retry-After", "60") or 60)
            raise ConnectorRateLimitError(
                "Jira HTTP 429 rate limited.", retry_after_seconds=retry_after
            )
        if resp.status_code >= 400:
            raise ConnectorError(f"Jira API error {resp.status_code} on {url}")
        return resp

    def authenticate(self, credentials: dict[str, Any]) -> ConnectorAuthContext:
        token = str(credentials.get("access_token") or "").strip()
        cloud_id = str(credentials.get("cloud_id") or credentials.get("workspace_id") or "").strip()
        if not token or not cloud_id:
            raise ConnectorAuthError("Jira credentials missing access_token or cloud_id.")
        base_url = str(
            credentials.get("base_url")
            or f"https://api.atlassian.com/ex/jira/{cloud_id}/rest/api/3"
        ).rstrip("/")
        return ConnectorAuthContext(
            provider=self.provider_name,
            access_token=token,
            workspace_id=cloud_id,
            base_url=base_url,
            extra={"site_url": str(credentials.get("site_url") or "").rstrip("/")},
        )

    def health_check(self, auth: ConnectorAuthContext) -> HealthStatus:
        owns = self._http_client is None
        client = self._http_client or httpx.Client(timeout=15.0)
        try:
            resp = self._get(client, f"{auth.base_url}/myself", auth)
            data = resp.json()
            return HealthStatus(
                ok=True,
                provider=self.provider_name,
                message="Jira Cloud API reachable",
                details={
                    "account_id": data.get("accountId"),
                    "display_name": data.get("displayName"),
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
        since_dt = since or _parse_iso((cursor or {}).get("since"))
        try:
            # 1. Projects
            resp = self._get(
                client, f"{auth.base_url}/project/search", auth, params={"maxResults": 50}
            )
            projects = resp.json().get("values") or []
            if projects:
                yield RawBatch(
                    items=[
                        RawBatchItem(
                            record_type="project",
                            external_record_id=str(p["id"]),
                            payload=p,
                        )
                        for p in projects
                    ],
                    next_cursor={},
                    has_more=True,
                )

            # 2. Issues (incremental JQL)
            jql = "ORDER BY updated ASC"
            if since_dt:
                formatted = since_dt.strftime("%Y-%m-%d %H:%M")
                jql = f'updated >= "{formatted}" ORDER BY updated ASC'

            start_at = 0
            max_results = 50
            while True:
                resp = self._get(
                    client,
                    f"{auth.base_url}/search",
                    auth,
                    params={
                        "jql": jql,
                        "startAt": start_at,
                        "maxResults": max_results,
                        "fields": (
                            "summary,status,priority,assignee,project,"
                            "issuetype,created,updated,resolutiondate"
                        ),
                    },
                )
                body = resp.json()
                issues = body.get("issues") or []
                if not issues:
                    break
                items: list[RawBatchItem] = []
                last_updated: str | None = None
                for issue in issues:
                    fields = issue.get("fields") or {}
                    updated = fields.get("updated")
                    if updated:
                        last_updated = updated
                    issue_copy = dict(issue)
                    issue_copy["_site_url"] = auth.extra.get("site_url") or ""
                    items.append(
                        RawBatchItem(
                            record_type="issue",
                            external_record_id=str(issue["key"]),
                            payload=issue_copy,
                            source_updated_at=_parse_iso(updated),
                        )
                    )
                total = int(body.get("total", start_at + len(issues)))
                start_at += len(issues)
                has_more = start_at < total
                yield RawBatch(
                    items=items,
                    next_cursor={"since": last_updated} if last_updated else {},
                    has_more=has_more,
                )
                if not has_more:
                    break
        finally:
            if owns:
                client.close()

    def validate_response(self, record_type: str, payload: dict[str, Any]) -> ValidationResult:
        if record_type == "project":
            required = ("id", "key", "name")
            errors = [
                {"field": f, "code": "MISSING_REQUIRED_FIELD"}
                for f in required
                if not payload.get(f)
            ]
        elif record_type == "issue":
            fields = payload.get("fields") or {}
            errors = []
            if not payload.get("key"):
                errors.append({"field": "key", "code": "MISSING_REQUIRED_FIELD"})
            if not fields.get("summary"):
                errors.append({"field": "fields.summary", "code": "MISSING_REQUIRED_FIELD"})
            if not (fields.get("status") or {}).get("name"):
                errors.append({"field": "fields.status", "code": "MISSING_REQUIRED_FIELD"})
            if not fields.get("updated"):
                errors.append({"field": "fields.updated", "code": "MISSING_REQUIRED_FIELD"})
        else:
            errors = []

        if not errors:
            return ValidationResult(valid=True, status="VALID", errors=[])
        return ValidationResult(
            valid=False,
            status="PARTIAL" if len(errors) <= 1 else "INVALID",
            errors=errors,
        )

    def normalise(self, record_type: str, payload: dict[str, Any]) -> list[NormalisedEntity]:
        if record_type == "project":
            return [
                NormalisedEntity(
                    entity_kind="project",
                    external_record_id=str(payload.get("id")),
                    record_type="project",
                    data={
                        "key": payload.get("key"),
                        "name": payload.get("name"),
                        "description": payload.get("description"),
                        "url": payload.get("self"),
                        "status": "ACTIVE",
                    },
                )
            ]

        if record_type == "issue":
            fields = payload.get("fields") or {}
            issue_key = str(payload.get("key") or "")
            status_obj = fields.get("status") or {}
            cat_key = (status_obj.get("statusCategory") or {}).get("key")
            itype = str((fields.get("issuetype") or {}).get("name") or "TASK").upper()
            task_type = "BUG" if "BUG" in itype else "TASK"
            assignee = fields.get("assignee") or {}
            site_url = str(payload.get("_site_url") or "")
            source_url = f"{site_url}/browse/{issue_key}" if site_url and issue_key else None
            project_obj = fields.get("project") or {}
            updated = _parse_iso(fields.get("updated"))
            return [
                NormalisedEntity(
                    entity_kind="task",
                    external_record_id=issue_key,
                    record_type="issue",
                    data={
                        "issue_key": issue_key,
                        "project_key": project_obj.get("key"),
                        "project_external_id": str(project_obj.get("id"))
                        if project_obj.get("id")
                        else None,
                        "title": str(fields.get("summary") or issue_key)[:500],
                        "task_type": task_type,
                        "status": _map_jira_status(status_obj.get("name", ""), cat_key),
                        "priority": _map_jira_priority((fields.get("priority") or {}).get("name")),
                        "external_assignee": assignee.get("emailAddress")
                        or assignee.get("displayName"),
                        "source_url": source_url,
                        "source_created_at": _parse_iso(fields.get("created")),
                        "source_updated_at": updated,
                        "resolved_at": _parse_iso(fields.get("resolutiondate")),
                    },
                ),
                NormalisedEntity(
                    entity_kind="activity",
                    external_record_id=f"{issue_key}@{fields.get('updated') or 'init'}",
                    record_type="issue",
                    data={
                        "activity_type": "ISSUE_UPDATED",
                        "external_actor": assignee.get("displayName"),
                        "title": f"{issue_key}: {fields.get('summary') or ''}"[:500],
                        "summary": f"Status: {status_obj.get('name', 'Unknown')}",
                        "external_ref": f"{issue_key}@{fields.get('updated') or 'init'}",
                        "source_url": source_url,
                        "occurred_at": updated or datetime.now(UTC),
                        "issue_key": issue_key,
                    },
                ),
            ]
        return []
