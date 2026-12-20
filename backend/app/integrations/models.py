"""Provider connections, sync jobs, and sync event log ORM models."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, TimestampMixin, UUIDPrimaryKeyMixin


class ProviderConnection(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "provider_connections"
    __table_args__ = (
        UniqueConstraint(
            "organisation_id",
            "provider",
            "external_workspace_id",
            name="uq_provider_conn_org_provider_ws",
        ),
        CheckConstraint(
            "provider IN ('github', 'jira', 'slack')", name="ck_provider_conn_provider"
        ),
        CheckConstraint(
            "status IN ('CONNECTED', 'DISCONNECTED', 'ERROR', 'NEEDS_REAUTH')",
            name="ck_provider_conn_status",
        ),
        Index("ix_provider_conn_org", "organisation_id"),
    )

    organisation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    external_workspace_id: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="CONNECTED")
    encrypted_credentials: Mapped[str | None] = mapped_column(Text, nullable=True)
    credential_key_id: Mapped[str | None] = mapped_column(String(32), nullable=True)
    secret_ref: Mapped[str | None] = mapped_column(String(512), nullable=True)
    granted_scopes: Mapped[list[str]] = mapped_column(
        ARRAY(Text), nullable=False, default=list, server_default="{}"
    )
    sync_interval_minutes: Mapped[int] = mapped_column(
        Integer, nullable=False, default=15, server_default="15"
    )
    sync_cursor: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}"
    )
    last_synced_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_error: Mapped[str | None] = mapped_column(Text, nullable=True)


class SyncJob(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "sync_jobs"
    __table_args__ = (
        CheckConstraint(
            "trigger_type IN ('SCHEDULED', 'MANUAL', 'REPLAY')", name="ck_sync_jobs_trigger"
        ),
        CheckConstraint(
            "status IN ('PENDING', 'RUNNING', 'SUCCEEDED', 'PARTIAL', 'FAILED')",
            name="ck_sync_jobs_status",
        ),
        Index("ix_sync_jobs_org_started", "organisation_id", text("started_at DESC")),
        Index("ix_sync_jobs_conn_status", "provider_connection_id", "status"),
        Index(
            "ix_sync_jobs_active",
            "provider_connection_id",
            postgresql_where=text("status IN ('PENDING', 'RUNNING')"),
        ),
    )

    organisation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False
    )
    provider_connection_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("provider_connections.id", ondelete="CASCADE"),
        nullable=False,
    )
    trigger_type: Mapped[str] = mapped_column(String(16), nullable=False, default="MANUAL")
    parent_job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sync_jobs.id", ondelete="SET NULL"), nullable=True
    )
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="PENDING")
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    completed_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    records_fetched: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    records_inserted: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    records_updated: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    records_skipped: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    records_failed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    retry_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    error_details: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    triggered_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )


class SyncJobEvent(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "sync_job_events"
    __table_args__ = (
        CheckConstraint("level IN ('INFO', 'WARN', 'ERROR')", name="ck_sync_job_events_level"),
        Index("ix_sync_job_events_job_created", "sync_job_id", "created_at"),
    )

    organisation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False
    )
    sync_job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sync_jobs.id", ondelete="CASCADE"), nullable=False
    )
    level: Mapped[str] = mapped_column(String(8), nullable=False, default="INFO")
    stage: Mapped[str] = mapped_column(String(32), nullable=False)
    message: Mapped[str] = mapped_column(Text, nullable=False)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, default=dict, server_default="{}"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
