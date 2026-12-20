"""Data Trust metrics and end-to-end data lineage ORM models."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, Integer, Numeric, String, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, UUIDPrimaryKeyMixin


class DataQualityMetric(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "data_quality_metrics"
    __table_args__ = (
        Index("ix_dq_metrics_org_measured", "organisation_id", text("measured_at DESC")),
        Index("ix_dq_metrics_conn_measured", "provider_connection_id", text("measured_at DESC")),
    )

    organisation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False
    )
    provider_connection_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("provider_connections.id", ondelete="CASCADE"),
        nullable=True,
    )
    measured_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    freshness_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    completeness_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    validity_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    uniqueness_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    trust_score: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False)
    sample_size: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    issues_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, server_default="{}"
    )


class DataLineage(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "data_lineage"
    __table_args__ = (
        Index("ix_lineage_org_processed", "organisation_id", "processed_record_id"),
        Index("ix_lineage_org_raw", "organisation_id", "raw_record_id"),
        Index("ix_lineage_org_target", "organisation_id", "target_table", "target_record_id"),
    )

    organisation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    external_record_id: Mapped[str] = mapped_column(String(255), nullable=False)
    raw_record_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("raw_records.id", ondelete="RESTRICT"), nullable=False
    )
    sync_job_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("sync_jobs.id", ondelete="RESTRICT"), nullable=False
    )
    processed_record_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("processed_records.id", ondelete="CASCADE"),
        nullable=False,
    )
    processing_version: Mapped[str] = mapped_column(String(32), nullable=False)
    target_table: Mapped[str | None] = mapped_column(String(64), nullable=True)
    target_record_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    processed_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
