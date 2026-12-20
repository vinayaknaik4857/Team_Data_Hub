"""Team management REST API router."""

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.auth.dependencies import require_active_org
from app.auth.permissions import allowed_team_filter, assert_team_access, require_roles_with_csrf
from app.auth.service import SecurityContext
from app.core.database import get_db
from app.core.errors import ConflictError, ResourceNotFoundError
from app.organisations.models import OrganisationMembership, OrgRole, Team, TeamMembership

router = APIRouter(prefix="/api/teams", tags=["teams"])


class TeamCreate(BaseModel):
    name: str = Field(..., min_length=2, max_length=160)
    slug: str = Field(..., min_length=2, max_length=100, pattern=r"^[a-z0-9-]+$")
    description: str | None = None
    lead_user_id: uuid.UUID | None = None


class TeamMemberAdd(BaseModel):
    user_id: uuid.UUID
    team_role: str = Field(default="MEMBER", pattern=r"^(LEAD|MEMBER)$")


class TeamOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organisation_id: uuid.UUID
    name: str
    slug: str
    description: str | None
    lead_user_id: uuid.UUID | None
    member_count: int = 0
    created_at: datetime


@router.get("", response_model=dict[str, Any])
def list_teams(
    ctx: SecurityContext = Depends(require_active_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    team_filter = allowed_team_filter(ctx)
    stmt = (
        select(Team, func.count(TeamMembership.id).label("member_count"))
        .outerjoin(TeamMembership, TeamMembership.team_id == Team.id)
        .where(Team.organisation_id == ctx.active_organisation_id)
        .group_by(Team.id)
        .order_by(Team.name.asc())
    )
    if team_filter is not None:
        if not team_filter:
            return {"items": [], "count": 0}
        stmt = stmt.where(Team.id.in_(team_filter))

    items = []
    for team, count in db.execute(stmt).all():
        out = TeamOut.model_validate(team)
        out.member_count = int(count)
        items.append(out.model_dump(mode="json"))
    return {"items": items, "count": len(items)}


@router.post("", response_model=TeamOut, status_code=201)
def create_team(
    payload: TeamCreate,
    request: Request,
    ctx: SecurityContext = Depends(require_roles_with_csrf(OrgRole.ADMIN)),
    db: Session = Depends(get_db),
) -> TeamOut:
    assert ctx.active_organisation_id is not None
    existing = db.execute(
        select(Team).where(
            Team.organisation_id == ctx.active_organisation_id,
            Team.slug == payload.slug,
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise ConflictError(f"Team with slug '{payload.slug}' already exists in this organisation.")

    team = Team(
        organisation_id=ctx.active_organisation_id,
        name=payload.name.strip(),
        slug=payload.slug,
        description=payload.description,
        lead_user_id=payload.lead_user_id,
    )
    db.add(team)
    db.flush()

    record_audit_event(
        db,
        organisation_id=ctx.active_organisation_id,
        actor_user_id=ctx.user.id,
        action="team.created",
        resource_type="team",
        resource_id=str(team.id),
        ip_address=request.client.host if request.client else None,
        details={"slug": team.slug, "name": team.name},
    )
    return TeamOut.model_validate(team)


@router.post("/{team_id}/members", status_code=201)
def add_team_member(
    team_id: uuid.UUID,
    payload: TeamMemberAdd,
    request: Request,
    ctx: SecurityContext = Depends(require_roles_with_csrf(OrgRole.ADMIN, OrgRole.MANAGER)),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    assert ctx.active_organisation_id is not None
    team = db.execute(
        select(Team).where(
            Team.id == team_id,
            Team.organisation_id == ctx.active_organisation_id,
        )
    ).scalar_one_or_none()
    if team is None:
        raise ResourceNotFoundError("Team not found.")
    assert_team_access(ctx, team.id)

    org_member = db.execute(
        select(OrganisationMembership).where(
            OrganisationMembership.organisation_id == ctx.active_organisation_id,
            OrganisationMembership.user_id == payload.user_id,
            OrganisationMembership.status == "ACTIVE",
        )
    ).scalar_one_or_none()
    if org_member is None:
        raise ResourceNotFoundError("User is not an active member of this organisation.")

    existing = db.execute(
        select(TeamMembership).where(
            TeamMembership.team_id == team.id,
            TeamMembership.user_id == payload.user_id,
        )
    ).scalar_one_or_none()
    if existing is not None:
        existing.team_role = payload.team_role
    else:
        db.add(
            TeamMembership(
                organisation_id=ctx.active_organisation_id,
                team_id=team.id,
                user_id=payload.user_id,
                team_role=payload.team_role,
            )
        )
    db.flush()
    record_audit_event(
        db,
        organisation_id=ctx.active_organisation_id,
        actor_user_id=ctx.user.id,
        action="team.member_added",
        resource_type="team",
        resource_id=str(team.id),
        ip_address=request.client.host if request.client else None,
        details={"member_user_id": str(payload.user_id), "team_role": payload.team_role},
    )
    return {"status": "ok"}


@router.delete("/{team_id}/members/{user_id}")
def remove_team_member(
    team_id: uuid.UUID,
    user_id: uuid.UUID,
    request: Request,
    ctx: SecurityContext = Depends(require_roles_with_csrf(OrgRole.ADMIN, OrgRole.MANAGER)),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    assert ctx.active_organisation_id is not None
    team = db.execute(
        select(Team).where(
            Team.id == team_id,
            Team.organisation_id == ctx.active_organisation_id,
        )
    ).scalar_one_or_none()
    if team is None:
        raise ResourceNotFoundError("Team not found.")
    assert_team_access(ctx, team.id)

    tm = db.execute(
        select(TeamMembership).where(
            TeamMembership.team_id == team.id,
            TeamMembership.user_id == user_id,
        )
    ).scalar_one_or_none()
    if tm is None:
        raise ResourceNotFoundError("Team membership not found.")
    db.delete(tm)
    db.flush()
    record_audit_event(
        db,
        organisation_id=ctx.active_organisation_id,
        actor_user_id=ctx.user.id,
        action="team.member_removed",
        resource_type="team",
        resource_id=str(team.id),
        ip_address=request.client.host if request.client else None,
        details={"member_user_id": str(user_id)},
    )
    return {"status": "removed"}
