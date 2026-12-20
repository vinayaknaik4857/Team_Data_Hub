"""Audit logs and notification events REST API router."""

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, ConfigDict
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.audit.models import NotificationEvent
from app.audit.service import acknowledge_notification, list_audit_logs
from app.auth.permissions import require_roles, require_roles_with_csrf
from app.auth.service import SecurityContext
from app.core.database import get_db
from app.core.errors import ResourceNotFoundError
from app.organisations.models import OrgRole

router = APIRouter(prefix="/api", tags=["audit"])


class AuditLogOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organisation_id: uuid.UUID | None
    actor_user_id: uuid.UUID | None
    action: str
    resource_type: str
    resource_id: str | None
    outcome: str
    ip_address: str | None
    request_id: str | None
    details: dict[str, Any]
    created_at: datetime


class NotificationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organisation_id: uuid.UUID
    severity: str
    category: str
    title: str
    message: str
    related_resource_type: str | None
    related_resource_id: str | None
    acknowledged_by: uuid.UUID | None
    acknowledged_at: datetime | None
    created_at: datetime


@router.get("/audit", response_model=dict[str, Any])
def get_audit_logs(
    limit: int = Query(default=50, ge=1, le=200),
    action: str | None = Query(default=None),
    outcome: str | None = Query(default=None),
    ctx: SecurityContext = Depends(require_roles(OrgRole.ADMIN)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    rows = list_audit_logs(
        db,
        organisation_id=ctx.active_organisation_id,
        is_platform_admin=ctx.is_platform_admin,
        limit=limit,
        action=action,
        outcome=outcome,
    )
    return {
        "items": [AuditLogOut.model_validate(r).model_dump(mode="json") for r in rows],
        "count": len(rows),
    }


@router.get("/notifications", response_model=dict[str, Any])
def get_notifications(
    unacknowledged_only: bool = Query(default=False),
    limit: int = Query(default=50, ge=1, le=200),
    ctx: SecurityContext = Depends(require_roles(OrgRole.ADMIN, OrgRole.MANAGER)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    stmt = (
        select(NotificationEvent)
        .where(NotificationEvent.organisation_id == ctx.active_organisation_id)
        .order_by(desc(NotificationEvent.created_at))
        .limit(limit)
    )
    if unacknowledged_only:
        stmt = stmt.where(NotificationEvent.acknowledged_at.is_(None))
    rows = list(db.execute(stmt).scalars().all())
    return {
        "items": [NotificationOut.model_validate(r).model_dump(mode="json") for r in rows],
        "count": len(rows),
    }


@router.post("/notifications/{notification_id}/ack", response_model=NotificationOut)
def ack_notification(
    notification_id: uuid.UUID,
    ctx: SecurityContext = Depends(require_roles_with_csrf(OrgRole.ADMIN, OrgRole.MANAGER)),
    db: Session = Depends(get_db),
) -> NotificationOut:
    assert ctx.active_organisation_id is not None
    event = acknowledge_notification(
        db,
        notification_id=notification_id,
        organisation_id=ctx.active_organisation_id,
        user_id=ctx.user.id,
    )
    if event is None:
        raise ResourceNotFoundError("Notification not found.")
    return NotificationOut.model_validate(event)
