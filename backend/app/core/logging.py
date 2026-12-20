"""Structured JSON logging with request correlation IDs and automatic secret redaction."""

import json
import logging
import sys
from contextvars import ContextVar
from datetime import UTC, datetime
from typing import Any

request_id_ctx: ContextVar[str | None] = ContextVar("request_id", default=None)
organisation_id_ctx: ContextVar[str | None] = ContextVar("organisation_id", default=None)
actor_user_id_ctx: ContextVar[str | None] = ContextVar("actor_user_id", default=None)

_REDACTED_KEYS = frozenset(
    {
        "access_token",
        "refresh_token",
        "id_token",
        "authorization",
        "cookie",
        "set-cookie",
        "client_secret",
        "password",
        "encrypted_credentials",
        "session_secret",
        "credential_encryption_key",
        "api_key",
        "token",
        "csrf_token",
    }
)


def redact_sensitive(value: Any) -> Any:
    """Recursively mask values whose keys indicate credentials or tokens."""
    if isinstance(value, dict):
        return {
            k: "[REDACTED]" if k.lower() in _REDACTED_KEYS else redact_sensitive(v)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [redact_sensitive(item) for item in value]
    return value


class JsonFormatter(logging.Formatter):
    """Formats log records as single-line JSON compatible with Cloud Logging."""

    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "timestamp": datetime.now(UTC).isoformat(),
            "severity": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": request_id_ctx.get(),
            "organisation_id": organisation_id_ctx.get(),
            "actor_user_id": actor_user_id_ctx.get(),
        }
        extra = getattr(record, "extra_fields", None)
        if isinstance(extra, dict):
            payload.update(redact_sensitive(extra))
        if record.exc_info:
            payload["exception"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO") -> None:
    """Configure root logger with structured JSON output to stdout."""
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())

    root = logging.getLogger()
    root.handlers.clear()
    root.addHandler(handler)
    root.setLevel(getattr(logging, level.upper(), logging.INFO))

    # Quiet noisy access logs; FastAPI middleware emits structured request logs
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
