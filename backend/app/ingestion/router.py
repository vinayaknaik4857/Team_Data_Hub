"""Synchronisation job history and failed-job replay REST API router."""

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, ConfigDict
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.auth.permissions import require_roles, require_roles_with_csrf
from app.auth.service import SecurityContext
from app.core.database import get_db
from app.core.errors import ResourceNotFoundError, ValidationFailedError
from app.core.logging import get_logger
from app.integrations.models import ProviderConnection, SyncJob, SyncJobEvent
from app.organisations.models import OrgRole

logger = get_logger(__name__)
router = APIRouter(prefix="/api/sync", tags=["sync"])


class SyncJobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organisation_id: uuid.UUID
    provider_connection_id: uuid.UUID
    trigger_type: str
    parent_job_id: uuid.UUID | None
    status: str
    started_at: datetime | None
    completed_at: datetime | None
    records_fetched: int
    records_inserted: int
    records_updated: int
    records_skipped: int
    records_failed: int
    retry_count: int
    error_summary: str | None
    created_at: datetime


class SyncEventOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    level: str
    stage: str
    message: str
    metadata_json: dict[str, Any]
    created_at: datetime


@router.get("/jobs", response_model=dict[str, Any])
def list_sync_jobs(
    status: str | None = Query(default=None),
    limit: int = Query(default=50, ge=1, le=200),
    ctx: SecurityContext = Depends(require_roles(OrgRole.ADMIN, OrgRole.MANAGER)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    stmt = (
        select(SyncJob, ProviderConnection.provider, ProviderConnection.display_name)
        .join(ProviderConnection, ProviderConnection.id == SyncJob.provider_connection_id)
        .where(SyncJob.organisation_id == ctx.active_organisation_id)
        .order_by(desc(SyncJob.created_at))
        .limit(limit)
    )
    if status:
        stmt = stmt.where(SyncJob.status == status.upper())

    items = []
    for job, provider, display_name in db.execute(stmt).all():
        d = SyncJobOut.model_validate(job).model_dump(mode="json")
        d["provider"] = provider
        d["connection_name"] = display_name
        items.append(d)
    return {"items": items, "count": len(items)}


@router.get("/jobs/{job_id}", response_model=dict[str, Any])
def get_sync_job_detail(
    job_id: uuid.UUID,
    ctx: SecurityContext = Depends(require_roles(OrgRole.ADMIN, OrgRole.MANAGER)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    job = db.execute(
        select(SyncJob).where(
            SyncJob.id == job_id,
            SyncJob.organisation_id == ctx.active_organisation_id,
        )
    ).scalar_one_or_none()
    if job is None:
        raise ResourceNotFoundError("Sync job not found.")
    events = list(
        db.execute(
            select(SyncJobEvent)
            .where(SyncJobEvent.sync_job_id == job.id)
            .order_by(SyncJobEvent.created_at.asc())
        )
        .scalars()
        .all()
    )
    return {
        "job": SyncJobOut.model_validate(job).model_dump(mode="json"),
        "events": [SyncEventOut.model_validate(e).model_dump(mode="json") for e in events],
    }


@router.post("/jobs/{job_id}/replay", status_code=202)
def replay_sync_job(
    job_id: uuid.UUID,
    request: Request,
    ctx: SecurityContext = Depends(require_roles_with_csrf(OrgRole.ADMIN)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    original = db.execute(
        select(SyncJob).where(
            SyncJob.id == job_id,
            SyncJob.organisation_id == ctx.active_organisation_id,
        )
    ).scalar_one_or_none()
    if original is None:
        raise ResourceNotFoundError("Sync job not found.")
    if original.status not in {"FAILED", "PARTIAL"}:
        raise ValidationFailedError("Only FAILED or PARTIAL sync jobs can be replayed.")

    replay = SyncJob(
        organisation_id=original.organisation_id,
        provider_connection_id=original.provider_connection_id,
        trigger_type="REPLAY",
        parent_job_id=original.id,
        status="PENDING",
        triggered_by_user_id=ctx.user.id,
    )
    db.add(replay)
    db.flush()

    record_audit_event(
        db,
        organisation_id=original.organisation_id,
        actor_user_id=ctx.user.id,
        action="sync_job.replayed",
        resource_type="sync_job",
        resource_id=str(replay.id),
        ip_address=request.client.host if request.client else None,
        details={"parent_job_id": str(original.id)},
    )
    try:
        from app.workers.tasks import run_sync_job_task

        run_sync_job_task.delay(str(replay.id), str(replay.organisation_id))
    except Exception as exc:
        logger.warning(
            "Celery broker unavailable; replay job queued in DB as PENDING",
            extra={"extra_fields": {"job_id": str(replay.id), "error": str(exc)}},
        )
    return {"job_id": str(replay.id), "parent_job_id": str(original.id), "status": replay.status}
