"""Unit tests for GitHub, Jira, and Slack provider connectors using httpx.MockTransport."""

import httpx
import pytest
from app.integrations.base import ConnectorRateLimitError
from app.integrations.github import GitHubConnector
from app.integrations.jira import JiraConnector
from app.integrations.slack import SlackConnector


@pytest.mark.unit
def test_github_connector_validates_and_normalises_pr_with_jira_key() -> None:
    conn = GitHubConnector()
    payload = {
        "id": 9001,
        "number": 42,
        "title": "Fix RLS leak (PROJ-102)",
        "body": "Implements security invoker for PROJ-102",
        "state": "open",
        "user": {"login": "alexchen"},
        "html_url": "https://github.com/acme/repo/pull/42",
        "_repo_full_name": "acme/repo",
    }
    assert conn.validate_response("pr", payload).valid is True
    entities = conn.normalise("pr", payload)
    pr_ent = next(e for e in entities if e.entity_kind == "pr")
    assert pr_ent.data["status"] == "IN_REVIEW"
    assert pr_ent.data["referenced_issue_keys"] == ["PROJ-102"]

    invalid = conn.validate_response("pr", {"number": 42})
    assert invalid.valid is False
    assert invalid.status == "PARTIAL"


@pytest.mark.unit
def test_github_connector_raises_rate_limit_error_on_429() -> None:
    def handler(_req: httpx.Request) -> httpx.Response:
        return httpx.Response(429, headers={"Retry-After": "12"})

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        conn = GitHubConnector(http_client=client)
        auth = conn.authenticate({"access_token": "tok_test", "org": "acme"})
        with pytest.raises(ConnectorRateLimitError) as exc:
            list(conn.fetch_data(auth))
        assert exc.value.retry_after_seconds == 12


@pytest.mark.unit
def test_jira_connector_normalises_status_priority_and_validation() -> None:
    conn = JiraConnector()
    payload = {
        "key": "PROJ-102",
        "fields": {
            "summary": "Enforce RLS",
            "status": {"name": "In Review", "statusCategory": {"key": "indeterminate"}},
            "priority": {"name": "Highest"},
            "issuetype": {"name": "Bug"},
            "project": {"id": "10001", "key": "PROJ"},
            "assignee": {"displayName": "Alex Chen"},
            "updated": "2026-12-19T10:00:00Z",
        },
        "_site_url": "https://acme.atlassian.net",
    }
    assert conn.validate_response("issue", payload).valid is True
    entities = conn.normalise("issue", payload)
    task = next(e for e in entities if e.entity_kind == "task")
    assert task.data["issue_key"] == "PROJ-102"
    assert task.data["status"] == "IN_REVIEW"
    assert task.data["priority"] == "CRITICAL"
    assert task.data["task_type"] == "BUG"


@pytest.mark.unit
def test_slack_connector_extracts_issue_refs_and_minimizes_message_body() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if "conversations.list" in request.url.path:
            return httpx.Response(
                200, json={"ok": True, "channels": [{"id": "C1", "name": "engineering"}]}
            )
        return httpx.Response(
            200,
            json={
                "ok": True,
                "messages": [
                    {
                        "ts": "1700000001.000100",
                        "user": "U123",
                        "text": "Reviewing PROJ-102 and sensitive confidential sentence.",
                        "reply_count": 3,
                    }
                ],
                "response_metadata": {"next_cursor": ""},
            },
        )

    with httpx.Client(transport=httpx.MockTransport(handler)) as client:
        conn = SlackConnector(http_client=client)
        auth = conn.authenticate({"access_token": "xoxb-test", "team_id": "T1"})
        batches = list(conn.fetch_data(auth))
        msg_batch = next(b for b in batches if b.items[0].record_type == "message")
        meta = msg_batch.items[0].payload
        assert meta["referenced_issue_keys"] == ["PROJ-102"]
        assert "confidential" not in str(meta)  # Privacy minimization verified!
