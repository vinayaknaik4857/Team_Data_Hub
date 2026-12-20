"""Audit logging and notification event services."""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.audit.models import AuditLog, NotificationEvent
from app.core.logging import redact_sensitive, request_id_ctx


def record_audit_event(
    db: Session,
    *,
    organisation_id: uuid.UUID | None,
    actor_user_id: uuid.UUID | None,
    action: str,
    resource_type: str,
    resource_id: str | None = None,
    outcome: str = "ALLOW",
    ip_address: str | None = None,
    details: dict[str, Any] | None = None,
) -> AuditLog:
    """Append an immutable audit log entry with sensitive keys redacted."""
    entry = AuditLog(
        organisation_id=organisation_id,
        actor_user_id=actor_user_id,
        action=action,
        resource_type=resource_type,
        resource_id=str(resource_id) if resource_id is not None else None,
        outcome=outcome,
        ip_address=ip_address,
        request_id=request_id_ctx.get(),
        details=redact_sensitive(details or {}),
    )
    db.add(entry)
    db.flush()
    return entry


def emit_notification(
    db: Session,
    *,
    organisation_id: uuid.UUID,
    severity: str,
    category: str,
    title: str,
    message: str,
    related_resource_type: str | None = None,
    related_resource_id: str | None = None,
) -> NotificationEvent:
    """Create a persistent operational or quality alert notification."""
    event = NotificationEvent(
        organisation_id=organisation_id,
        severity=severity,
        category=category,
        title=title[:255],
        message=message,
        related_resource_type=related_resource_type,
        related_resource_id=related_resource_id,
    )
    db.add(event)
    db.flush()
    return event


def list_audit_logs(
    db: Session,
    *,
    organisation_id: uuid.UUID | None,
    is_platform_admin: bool,
    limit: int = 50,
    action: str | None = None,
    outcome: str | None = None,
) -> list[AuditLog]:
    stmt = select(AuditLog).order_by(desc(AuditLog.created_at)).limit(min(limit, 200))
    if not is_platform_admin and organisation_id is not None:
        stmt = stmt.where(AuditLog.organisation_id == organisation_id)
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if outcome:
        stmt = stmt.where(AuditLog.outcome == outcome)
    return list(db.execute(stmt).scalars().all())


def acknowledge_notification(
    db: Session,
    *,
    notification_id: uuid.UUID,
    organisation_id: uuid.UUID,
    user_id: uuid.UUID,
) -> NotificationEvent | None:
    event = db.execute(
        select(NotificationEvent).where(
            NotificationEvent.id == notification_id,
            NotificationEvent.organisation_id == organisation_id,
        )
    ).scalar_one_or_none()
    if event is None:
        return None
    event.acknowledged_by = user_id
    event.acknowledged_at = datetime.now(UTC)
    db.flush()
    return event
