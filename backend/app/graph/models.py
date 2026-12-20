"""ContextGraph relational entities, evidence-based edges, and explicit provider mappings."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Index,
    Numeric,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base, TimestampMixin, UUIDPrimaryKeyMixin


class GraphEntity(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "graph_entities"
    __table_args__ = (
        UniqueConstraint(
            "organisation_id",
            "provider",
            "entity_type",
            "external_id",
            name="uq_graph_entities_natural",
        ),
        Index("ix_graph_entities_org_type", "organisation_id", "entity_type"),
        CheckConstraint(
            "entity_type IN ('PERSON','ORGANISATION','TEAM','PROJECT',"
            "'REPO','TASK','ISSUE','PR','DISCUSSION')",
            name="ck_graph_entities_type",
        ),
    )

    organisation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False
    )
    team_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("teams.id", ondelete="SET NULL"), nullable=True
    )
    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    external_id: Mapped[str] = mapped_column(String(255), nullable=False)
    display_name: Mapped[str] = mapped_column(String(300), nullable=False)
    source_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    internal_table: Mapped[str | None] = mapped_column(String(64), nullable=True)
    internal_record_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), nullable=True
    )
    metadata_json: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, default=dict, server_default="{}"
    )


class GraphRelationship(Base, UUIDPrimaryKeyMixin):
    __tablename__ = "graph_relationships"
    __table_args__ = (
        UniqueConstraint(
            "organisation_id",
            "source_entity_id",
            "target_entity_id",
            "relationship_type",
            "evidence_type",
            name="uq_graph_relationships_edge",
        ),
        Index("ix_graph_rel_org_source", "organisation_id", "source_entity_id"),
        Index("ix_graph_rel_org_target", "organisation_id", "target_entity_id"),
        CheckConstraint(
            "relationship_type IN ('CONTRIBUTED_TO','BELONGS_TO',"
            "'IMPLEMENTS','DISCUSSED_IN','ASSIGNED_TO')",
            name="ck_graph_rel_type",
        ),
        CheckConstraint(
            "confidence_score >= 0 AND confidence_score <= 1",
            name="ck_graph_rel_confidence",
        ),
    )

    organisation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False
    )
    source_entity_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("graph_entities.id", ondelete="CASCADE"), nullable=False
    )
    target_entity_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("graph_entities.id", ondelete="CASCADE"), nullable=False
    )
    relationship_type: Mapped[str] = mapped_column(String(32), nullable=False)
    evidence_type: Mapped[str] = mapped_column(String(48), nullable=False)
    evidence_ref: Mapped[str] = mapped_column(Text, nullable=False)
    confidence_score: Mapped[Decimal] = mapped_column(Numeric(3, 2), nullable=False)
    raw_record_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("raw_records.id", ondelete="SET NULL"), nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class ProviderUserMapping(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "provider_user_mappings"
    __table_args__ = (
        UniqueConstraint(
            "organisation_id",
            "provider",
            "external_user_id",
            name="uq_provider_user_map",
        ),
        CheckConstraint(
            "verified_by IN ('EMAIL_MATCH', 'ADMIN_CONFIRMED')",
            name="ck_provider_user_map_verified_by",
        ),
    )

    organisation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False
    )
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), nullable=False
    )
    provider: Mapped[str] = mapped_column(String(32), nullable=False)
    external_user_id: Mapped[str] = mapped_column(String(255), nullable=False)
    external_handle: Mapped[str | None] = mapped_column(String(255), nullable=True)
    verified_by: Mapped[str] = mapped_column(String(32), nullable=False)
    verified_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )


class ProjectRepoMapping(Base, UUIDPrimaryKeyMixin, TimestampMixin):
    __tablename__ = "project_repo_mappings"
    __table_args__ = (
        UniqueConstraint(
            "organisation_id",
            "jira_project_id",
            "github_project_id",
            name="uq_project_repo_map",
        ),
    )

    organisation_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("organisations.id", ondelete="CASCADE"), nullable=False
    )
    jira_project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    github_project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("projects.id", ondelete="CASCADE"), nullable=False
    )
    slack_channel_ref: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_by_user_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
