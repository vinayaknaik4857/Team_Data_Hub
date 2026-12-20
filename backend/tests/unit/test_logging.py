"""Phase 1 unit tests for structured JSON logging & secret redaction."""

import json
import logging

import pytest
from app.core.logging import JsonFormatter, redact_sensitive


@pytest.mark.unit
def test_redact_sensitive_masks_nested_credentials() -> None:
    sample = {
        "provider": "github",
        "access_token": "gho_secret_value",
        "nested": {"authorization": "Bearer xyz", "count": 3},
        "items": [{"client_secret": "shh", "name": "repo"}],
    }
    redacted = redact_sensitive(sample)
    assert redacted["provider"] == "github"
    assert redacted["access_token"] == "[REDACTED]"
    assert redacted["nested"]["authorization"] == "[REDACTED]"
    assert redacted["nested"]["count"] == 3
    assert redacted["items"][0]["client_secret"] == "[REDACTED]"
    assert redacted["items"][0]["name"] == "repo"


@pytest.mark.unit
def test_json_formatter_emits_valid_redacted_json() -> None:
    formatter = JsonFormatter()
    record = logging.LogRecord(
        name="nexus.test",
        level=logging.INFO,
        pathname=__file__,
        lineno=1,
        msg="sync_event",
        args=(),
        exc_info=None,
    )
    record.extra_fields = {"token": "must-not-leak", "records_fetched": 42}
    parsed = json.loads(formatter.format(record))
    assert parsed["severity"] == "INFO"
    assert parsed["message"] == "sync_event"
    assert parsed["token"] == "[REDACTED]"
    assert parsed["records_fetched"] == 42
