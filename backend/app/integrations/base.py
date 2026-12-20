"""Abstract BaseConnector interface and shared data contracts for external providers."""

from abc import ABC, abstractmethod
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


class ConnectorError(Exception):
    """Base error raised by external provider connectors."""


class ConnectorAuthError(ConnectorError):
    """Raised when provider credentials are invalid, expired, or revoked."""


class ConnectorRateLimitError(ConnectorError):
    """Raised when a provider returns HTTP 429 or exhausts rate-limit quota."""

    def __init__(self, message: str, retry_after_seconds: int = 60) -> None:
        super().__init__(message)
        self.retry_after_seconds = retry_after_seconds


@dataclass(frozen=True)
class RawBatchItem:
    record_type: str  # repo | commit | pr | issue | project | channel | message | user
    external_record_id: str
    payload: dict[str, Any]
    source_updated_at: datetime | None = None


@dataclass(frozen=True)
class RawBatch:
    items: list[RawBatchItem]
    next_cursor: dict[str, Any] = field(default_factory=dict)
    has_more: bool = False


@dataclass(frozen=True)
class ValidationResult:
    valid: bool
    status: str  # VALID | PARTIAL | INVALID
    errors: list[dict[str, str]] = field(default_factory=list)


@dataclass(frozen=True)
class NormalisedEntity:
    entity_kind: str  # user | project | task | issue | pr | activity
    external_record_id: str
    record_type: str
    data: dict[str, Any]


@dataclass(frozen=True)
class HealthStatus:
    ok: bool
    provider: str
    message: str
    details: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class ConnectorAuthContext:
    provider: str
    access_token: str
    workspace_id: str
    base_url: str
    extra: dict[str, Any] = field(default_factory=dict)


class BaseConnector(ABC):
    """Reusable provider connector contract.

    Adding a new provider only requires implementing this interface and registering it
    in `app.integrations.registry` — the ingestion engine remains unchanged.
    """

    provider_name: str
    default_interval_minutes: int = 15

    @abstractmethod
    def authenticate(self, credentials: dict[str, Any]) -> ConnectorAuthContext:
        """Validate decrypted credentials and build request auth context."""

    @abstractmethod
    def fetch_data(
        self,
        auth: ConnectorAuthContext,
        *,
        cursor: dict[str, Any] | None = None,
        since: datetime | None = None,
    ) -> Iterator[RawBatch]:
        """Yield paginated raw record batches incrementally."""

    @abstractmethod
    def validate_response(self, record_type: str, payload: dict[str, Any]) -> ValidationResult:
        """Validate an individual raw provider payload before downstream processing."""

    @abstractmethod
    def normalise(self, record_type: str, payload: dict[str, Any]) -> list[NormalisedEntity]:
        """Pure, side-effect-free mapping from raw payload to unified internal entities."""

    @abstractmethod
    def health_check(self, auth: ConnectorAuthContext) -> HealthStatus:
        """Lightweight read-only connectivity probe against the provider API."""
