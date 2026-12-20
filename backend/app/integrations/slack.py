"""Slack Web API connector (permitted public channels & message metadata with issue refs)."""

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


def _parse_slack_ts(ts: str | None) -> datetime | None:
    if not ts:
        return None
    try:
        return datetime.fromtimestamp(float(ts), tz=UTC)
    except ValueError:
        return None


class SlackConnector(BaseConnector):
    provider_name = "slack"
    default_interval_minutes = 30

    def __init__(self, http_client: httpx.Client | None = None) -> None:
        self._http_client = http_client

    def _headers(self, auth: ConnectorAuthContext) -> dict[str, str]:
        return {"Authorization": f"Bearer {auth.access_token}"}

    def _get(
        self,
        client: httpx.Client,
        method: str,
        auth: ConnectorAuthContext,
        params: dict | None = None,
    ) -> dict[str, Any]:
        resp = client.get(f"{auth.base_url}/{method}", headers=self._headers(auth), params=params)
        if resp.status_code == 429:
            retry_after = int(resp.headers.get("Retry-After", "60") or 60)
            raise ConnectorRateLimitError(
                "Slack HTTP 429 rate limited.", retry_after_seconds=retry_after
            )
        if resp.status_code >= 400:
            raise ConnectorError(f"Slack API HTTP {resp.status_code} on {method}")
        body = resp.json()
        if not body.get("ok"):
            err = str(body.get("error") or "unknown_error")
            if err in {"invalid_auth", "not_authed", "token_revoked", "account_inactive"}:
                raise ConnectorAuthError(f"Slack auth failed: {err}")
            raise ConnectorError(f"Slack API error on {method}: {err}")
        return body

    def authenticate(self, credentials: dict[str, Any]) -> ConnectorAuthContext:
        token = str(credentials.get("access_token") or "").strip()
        if not token:
            raise ConnectorAuthError("Slack credentials missing access_token.")
        return ConnectorAuthContext(
            provider=self.provider_name,
            access_token=token,
            workspace_id=str(
                credentials.get("team_id") or credentials.get("workspace_id") or "default"
            ),
            base_url=str(credentials.get("base_url") or "https://slack.com/api").rstrip("/"),
            extra={"allowed_channel_ids": list(credentials.get("allowed_channel_ids") or [])},
        )

    def health_check(self, auth: ConnectorAuthContext) -> HealthStatus:
        owns = self._http_client is None
        client = self._http_client or httpx.Client(timeout=15.0)
        try:
            body = self._get(client, "auth.test", auth)
            return HealthStatus(
                ok=True,
                provider=self.provider_name,
                message="Slack Web API reachable",
                details={"team": body.get("team"), "team_id": body.get("team_id")},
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
        oldest_ts = str(since.timestamp()) if since else str((cursor or {}).get("oldest") or "0")
        allowed_channels = set(auth.extra.get("allowed_channel_ids") or [])
        try:
            # 1. Public channels only (DMs intentionally excluded for privacy)
            channels_body = self._get(
                client,
                "conversations.list",
                auth,
                params={"types": "public_channel", "exclude_archived": "true", "limit": 100},
            )
            channels = [
                ch
                for ch in (channels_body.get("channels") or [])
                if (not allowed_channels or ch.get("id") in allowed_channels)
            ]
            if channels:
                yield RawBatch(
                    items=[
                        RawBatchItem(
                            record_type="channel",
                            external_record_id=str(ch["id"]),
                            payload=ch,
                        )
                        for ch in channels
                    ],
                    next_cursor={"oldest": oldest_ts},
                    has_more=True,
                )

            # 2. Message metadata per permitted channel (issue refs only; no full sensitive body)
            for ch in channels[:15]:
                channel_id = str(ch["id"])
                channel_name = str(ch.get("name") or channel_id)
                next_cursor = ""
                latest_ts = oldest_ts
                while True:
                    params: dict[str, Any] = {
                        "channel": channel_id,
                        "limit": 100,
                        "oldest": oldest_ts,
                    }
                    if next_cursor:
                        params["cursor"] = next_cursor
                    body = self._get(client, "conversations.history", auth, params=params)
                    messages = body.get("messages") or []
                    batch_items: list[RawBatchItem] = []
                    for msg in messages:
                        ts = str(msg.get("ts") or "")
                        if not ts:
                            continue
                        if float(ts) > float(latest_ts):
                            latest_ts = ts
                        text_content = str(msg.get("text") or "")
                        issue_refs = sorted(set(ISSUE_KEY_RE.findall(text_content)))
                        # Privacy minimization: store metadata & issue key references only
                        sanitized_meta = {
                            "channel_id": channel_id,
                            "channel_name": channel_name,
                            "ts": ts,
                            "thread_ts": msg.get("thread_ts"),
                            "user": msg.get("user"),
                            "subtype": msg.get("subtype"),
                            "reply_count": int(msg.get("reply_count") or 0),
                            "referenced_issue_keys": issue_refs,
                            "text_length": len(text_content),
                        }
                        batch_items.append(
                            RawBatchItem(
                                record_type="message",
                                external_record_id=f"{channel_id}:{ts}",
                                payload=sanitized_meta,
                                source_updated_at=_parse_slack_ts(ts),
                            )
                        )
                    next_cursor = str(
                        (body.get("response_metadata") or {}).get("next_cursor") or ""
                    )
                    if batch_items:
                        yield RawBatch(
                            items=batch_items,
                            next_cursor={"oldest": latest_ts},
                            has_more=bool(next_cursor),
                        )
                    if not next_cursor:
                        break
        finally:
            if owns:
                client.close()

    def validate_response(self, record_type: str, payload: dict[str, Any]) -> ValidationResult:
        if record_type == "channel":
            required = ("id", "name")
        elif record_type == "message":
            required = ("channel_id", "ts")
        else:
            required = ("id",)
        errors = [
            {"field": f, "code": "MISSING_REQUIRED_FIELD"} for f in required if not payload.get(f)
        ]
        if not errors:
            return ValidationResult(valid=True, status="VALID", errors=[])
        return ValidationResult(
            valid=False,
            status="PARTIAL" if len(errors) < len(required) else "INVALID",
            errors=errors,
        )

    def normalise(self, record_type: str, payload: dict[str, Any]) -> list[NormalisedEntity]:
        if record_type == "message":
            refs: list[str] = list(payload.get("referenced_issue_keys") or [])
            channel_name = str(payload.get("channel_name") or payload.get("channel_id"))
            ts = str(payload.get("ts") or "")
            ext_ref = f"{payload.get('channel_id')}:{ts}"
            summary = f"Referenced {', '.join(refs)}" if refs else "Channel discussion activity"
            return [
                NormalisedEntity(
                    entity_kind="activity",
                    external_record_id=ext_ref,
                    record_type="message",
                    data={
                        "activity_type": "MESSAGE_REF",
                        "external_actor": payload.get("user"),
                        "title": f"Discussion in #{channel_name}",
                        "summary": summary,
                        "external_ref": ext_ref,
                        "source_url": None,
                        "occurred_at": _parse_slack_ts(ts) or datetime.now(UTC),
                        "referenced_issue_keys": refs,
                        "channel_name": channel_name,
                    },
                )
            ]
        return []
