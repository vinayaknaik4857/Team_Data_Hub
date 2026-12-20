"""Users and role management REST API router."""

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.auth.dependencies import require_active_org
from app.auth.models import User
from app.auth.permissions import allowed_team_filter, require_roles_with_csrf
from app.auth.service import SecurityContext
from app.core.database import get_db
from app.core.errors import ConflictError, ResourceNotFoundError
from app.organisations.models import OrganisationMembership, OrgRole, Team, TeamMembership

router = APIRouter(prefix="/api/users", tags=["users"])


class RoleUpdateRequest(BaseModel):
    role: str = Field(..., pattern=r"^(ADMIN|MANAGER|MEMBER)$")


class OrgUserOut(BaseModel):
    id: uuid.UUID
    email: str
    full_name: str
    avatar_url: str | None = None
    role: str
    status: str
    teams: list[str]
    last_login_at: datetime | None = None


@router.get("", response_model=dict[str, Any])
def list_users(
    ctx: SecurityContext = Depends(require_active_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    assert ctx.active_organisation_id is not None
    team_filter = allowed_team_filter(ctx)

    stmt = (
        select(User, OrganisationMembership.role, OrganisationMembership.status)
        .join(OrganisationMembership, OrganisationMembership.user_id == User.id)
        .where(OrganisationMembership.organisation_id == ctx.active_organisation_id)
        .order_by(User.full_name.asc())
    )
    if team_filter is not None:
        if team_filter:
            peer_ids_subq = (
                select(TeamMembership.user_id)
                .where(
                    TeamMembership.organisation_id == ctx.active_organisation_id,
                    TeamMembership.team_id.in_(team_filter),
                )
            )
            stmt = stmt.where(
                (User.id == ctx.user.id) | (User.id.in_(peer_ids_subq))
            )
        else:
            stmt = stmt.where(User.id == ctx.user.id)

    rows = db.execute(stmt).all()
    team_rows = db.execute(
        select(TeamMembership.user_id, Team.name)
        .join(Team, Team.id == TeamMembership.team_id)
        .where(TeamMembership.organisation_id == ctx.active_organisation_id)
        .order_by(Team.name.asc())
    ).all()
    teams_by_user: dict[uuid.UUID, list[str]] = {}
    for uid, tname in team_rows:
        teams_by_user.setdefault(uid, []).append(tname)

    items = [
        OrgUserOut(
            id=u.id,
            email=u.email,
            full_name=u.full_name,
            avatar_url=u.avatar_url,
            role=role,
            status=status,
            teams=teams_by_user.get(u.id, []),
            last_login_at=u.last_login_at,
        ).model_dump(mode="json")
        for u, role, status in rows
    ]
    return {"items": items, "count": len(items)}


@router.patch("/{user_id}/role", response_model=dict[str, str])
def update_user_role(
    user_id: uuid.UUID,
    payload: RoleUpdateRequest,
    request: Request,
    ctx: SecurityContext = Depends(require_roles_with_csrf(OrgRole.ADMIN)),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    assert ctx.active_organisation_id is not None
    membership = db.execute(
        select(OrganisationMembership).where(
            OrganisationMembership.organisation_id == ctx.active_organisation_id,
            OrganisationMembership.user_id == user_id,
        )
    ).scalar_one_or_none()
    if membership is None:
        raise ResourceNotFoundError("User not found in this organisation.")

    previous_role = membership.role
    if previous_role == OrgRole.ADMIN.value and payload.role != OrgRole.ADMIN.value:
        admin_count = db.execute(
            select(func.count(OrganisationMembership.id)).where(
                OrganisationMembership.organisation_id == ctx.active_organisation_id,
                OrganisationMembership.role == OrgRole.ADMIN.value,
                OrganisationMembership.status == "ACTIVE",
            )
        ).scalar_one()
        if admin_count <= 1:
            raise ConflictError("Cannot demote the last active ADMIN of an organisation.")

    membership.role = payload.role
    db.flush()

    record_audit_event(
        db,
        organisation_id=ctx.active_organisation_id,
        actor_user_id=ctx.user.id,
        action="user.role_updated",
        resource_type="organisation_membership",
        resource_id=str(membership.id),
        ip_address=request.client.host if request.client else None,
        details={
            "target_user_id": str(user_id),
            "previous_role": previous_role,
            "new_role": payload.role,
        },
    )
    return {"status": "updated", "user_id": str(user_id), "role": payload.role}
