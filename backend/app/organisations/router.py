"""Organisation and settings REST API schemas and router."""

import re
import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.auth.dependencies import get_current_context
from app.auth.permissions import require_platform_admin, require_roles, require_roles_with_csrf
from app.auth.service import SecurityContext
from app.core.database import get_db
from app.core.errors import ConflictError, ResourceNotFoundError, ValidationFailedError
from app.organisations.models import Organisation, OrganisationMembership, OrgRole

router = APIRouter(prefix="/api", tags=["organisations"])


class OrganisationCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=200)
    slug: str = Field(..., min_length=2, max_length=100, pattern=r"^[a-z0-9-]+$")
    settings_json: dict[str, Any] = Field(default_factory=dict)


class OrganisationOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    name: str
    slug: str
    status: str
    settings_json: dict[str, Any]
    created_at: datetime
    updated_at: datetime


class SettingsUpdate(BaseModel):
    default_github_interval_minutes: int | None = Field(default=None, ge=5, le=1440)
    default_jira_interval_minutes: int | None = Field(default=None, ge=5, le=1440)
    default_slack_interval_minutes: int | None = Field(default=None, ge=5, le=1440)
    quality_alert_threshold: int | None = Field(default=None, ge=1, le=99)
    raw_retention_days: int | None = Field(default=None, ge=30, le=3650)


@router.get("/organisations", response_model=dict[str, Any])
def list_organisations(
    ctx: SecurityContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    if ctx.is_platform_admin:
        rows = list(db.execute(select(Organisation).order_by(Organisation.name)).scalars().all())
    else:
        rows = list(
            db.execute(
                select(Organisation)
                .join(
                    OrganisationMembership,
                    OrganisationMembership.organisation_id == Organisation.id,
                )
                .where(
                    OrganisationMembership.user_id == ctx.user.id,
                    OrganisationMembership.status == "ACTIVE",
                )
                .order_by(Organisation.name)
            )
            .scalars()
            .all()
        )
    return {
        "items": [OrganisationOut.model_validate(r).model_dump(mode="json") for r in rows],
        "count": len(rows),
    }


@router.post("/organisations", response_model=OrganisationOut, status_code=201)
def create_organisation(
    payload: OrganisationCreate,
    request: Request,
    ctx: SecurityContext = Depends(require_platform_admin),
    db: Session = Depends(get_db),
) -> OrganisationOut:
    if not re.match(r"^[a-z0-9-]+$", payload.slug):
        raise ValidationFailedError(
            "Organisation slug must contain only lowercase letters, digits, and hyphens."
        )
    existing = db.execute(
        select(Organisation).where(Organisation.slug == payload.slug)
    ).scalar_one_or_none()
    if existing is not None:
        raise ConflictError(f"Organisation with slug '{payload.slug}' already exists.")

    org = Organisation(
        name=payload.name.strip(),
        slug=payload.slug,
        status="ACTIVE",
        settings_json=payload.settings_json
        or {
            "default_github_interval_minutes": 15,
            "default_jira_interval_minutes": 15,
            "default_slack_interval_minutes": 30,
            "quality_alert_threshold": 70,
            "raw_retention_days": 180,
        },
    )
    db.add(org)
    db.flush()

    db.add(
        OrganisationMembership(
            organisation_id=org.id,
            user_id=ctx.user.id,
            role=OrgRole.ADMIN.value,
            status="ACTIVE",
        )
    )
    record_audit_event(
        db,
        organisation_id=org.id,
        actor_user_id=ctx.user.id,
        action="organisation.created",
        resource_type="organisation",
        resource_id=str(org.id),
        ip_address=request.client.host if request.client else None,
        details={"slug": org.slug, "name": org.name},
    )
    return OrganisationOut.model_validate(org)


@router.get("/settings", response_model=dict[str, Any])
def get_org_settings(
    ctx: SecurityContext = Depends(require_roles(OrgRole.ADMIN)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    org = db.execute(
        select(Organisation).where(Organisation.id == ctx.active_organisation_id)
    ).scalar_one_or_none()
    if org is None:
        raise ResourceNotFoundError("Organisation not found.")
    return {
        "organisation_id": str(org.id),
        "name": org.name,
        "slug": org.slug,
        "settings": org.settings_json,
    }


@router.patch("/settings", response_model=dict[str, Any])
def update_org_settings(
    payload: SettingsUpdate,
    request: Request,
    ctx: SecurityContext = Depends(require_roles_with_csrf(OrgRole.ADMIN)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    org = db.execute(
        select(Organisation).where(Organisation.id == ctx.active_organisation_id)
    ).scalar_one_or_none()
    if org is None:
        raise ResourceNotFoundError("Organisation not found.")

    merged = dict(org.settings_json or {})
    updates = payload.model_dump(exclude_none=True)
    merged.update(updates)
    org.settings_json = merged
    db.flush()

    record_audit_event(
        db,
        organisation_id=org.id,
        actor_user_id=ctx.user.id,
        action="organisation.settings_updated",
        resource_type="organisation",
        resource_id=str(org.id),
        ip_address=request.client.host if request.client else None,
        details={"updated_keys": sorted(updates.keys())},
    )
    return {"organisation_id": str(org.id), "settings": org.settings_json}
