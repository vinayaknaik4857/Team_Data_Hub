"""Data Explorer REST API router (raw JSONB, processed records, unified tasks/activities)."""

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.auth.dependencies import require_active_org
from app.auth.permissions import allowed_team_filter, require_roles
from app.auth.service import SecurityContext
from app.core.database import get_db
from app.ingestion.models import RawRecord
from app.organisations.models import OrgRole
from app.processing.models import Activity, ProcessedRecord, Task

router = APIRouter(prefix="/api/data", tags=["data-explorer"])


class RawRecordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    provider_connection_id: uuid.UUID
    sync_job_id: uuid.UUID
    external_record_id: str
    record_type: str
    version: int
    is_latest: bool
    payload: dict[str, Any]
    source_updated_at: datetime | None
    collected_at: datetime


class ProcessedRecordOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    raw_record_id: uuid.UUID
    provider: str
    record_type: str
    external_record_id: str
    entity_kind: str
    normalised_data: dict[str, Any]
    validation_status: str
    validation_errors: list[dict[str, Any]]
    processing_version: str
    processed_at: datetime


@router.get("/raw", response_model=dict[str, Any])
def list_raw_records(
    record_type: str | None = Query(default=None),
    latest_only: bool = Query(default=True),
    limit: int = Query(default=25, ge=1, le=100),
    ctx: SecurityContext = Depends(require_roles(OrgRole.ADMIN, OrgRole.MANAGER)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    stmt = (
        select(RawRecord)
        .where(RawRecord.organisation_id == ctx.active_organisation_id)
        .order_by(desc(RawRecord.collected_at))
        .limit(limit)
    )
    if record_type:
        stmt = stmt.where(RawRecord.record_type == record_type)
    if latest_only:
        stmt = stmt.where(RawRecord.is_latest.is_(True))
    rows = list(db.execute(stmt).scalars().all())
    return {
        "items": [RawRecordOut.model_validate(r).model_dump(mode="json") for r in rows],
        "count": len(rows),
    }


@router.get("/processed", response_model=dict[str, Any])
def list_processed_records(
    provider: str | None = Query(default=None),
    entity_kind: str | None = Query(default=None),
    validation_status: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    ctx: SecurityContext = Depends(require_active_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    stmt = (
        select(ProcessedRecord)
        .where(ProcessedRecord.organisation_id == ctx.active_organisation_id)
        .order_by(desc(ProcessedRecord.processed_at))
        .limit(limit)
    )
    if provider:
        stmt = stmt.where(ProcessedRecord.provider == provider.lower())
    if entity_kind:
        stmt = stmt.where(ProcessedRecord.entity_kind == entity_kind.lower())
    if validation_status:
        stmt = stmt.where(ProcessedRecord.validation_status == validation_status.upper())
    rows = list(db.execute(stmt).scalars().all())
    return {
        "items": [ProcessedRecordOut.model_validate(r).model_dump(mode="json") for r in rows],
        "count": len(rows),
    }


@router.get("/tasks", response_model=dict[str, Any])
def list_tasks(
    provider: str | None = Query(default=None),
    status: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    ctx: SecurityContext = Depends(require_active_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    stmt = (
        select(Task)
        .where(Task.organisation_id == ctx.active_organisation_id)
        .order_by(desc(Task.source_updated_at))
        .limit(limit)
    )
    team_filter = allowed_team_filter(ctx)
    if team_filter is not None:
        if team_filter:
            stmt = stmt.where((Task.team_id.in_(team_filter)) | (Task.team_id.is_(None)))
        else:
            stmt = stmt.where(Task.assignee_user_id == ctx.user.id)
    if provider:
        stmt = stmt.where(Task.provider == provider.lower())
    if status:
        stmt = stmt.where(Task.status == status.upper())
    rows = list(db.execute(stmt).scalars().all())
    items = [
        {
            "id": str(t.id),
            "provider": t.provider,
            "issue_key": t.issue_key,
            "title": t.title,
            "task_type": t.task_type,
            "status": t.status,
            "priority": t.priority,
            "external_assignee": t.external_assignee,
            "source_url": t.source_url,
            "source_updated_at": t.source_updated_at.isoformat() if t.source_updated_at else None,
        }
        for t in rows
    ]
    return {"items": items, "count": len(items)}


@router.get("/activities", response_model=dict[str, Any])
def list_activities(
    provider: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=100),
    ctx: SecurityContext = Depends(require_active_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    stmt = (
        select(Activity)
        .where(Activity.organisation_id == ctx.active_organisation_id)
        .order_by(desc(Activity.occurred_at))
        .limit(limit)
    )
    team_filter = allowed_team_filter(ctx)
    if team_filter is not None and team_filter:
        stmt = stmt.where((Activity.team_id.in_(team_filter)) | (Activity.team_id.is_(None)))
    if provider:
        stmt = stmt.where(Activity.provider == provider.lower())
    rows = list(db.execute(stmt).scalars().all())
    items = [
        {
            "id": str(a.id),
            "provider": a.provider,
            "activity_type": a.activity_type,
            "external_actor": a.external_actor,
            "title": a.title,
            "summary": a.summary,
            "source_url": a.source_url,
            "occurred_at": a.occurred_at.isoformat(),
        }
        for a in rows
    ]
    return {"items": items, "count": len(items)}
