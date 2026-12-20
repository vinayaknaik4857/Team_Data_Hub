"""ContextGraph and explicit mapping REST API router."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.auth.dependencies import require_active_org
from app.auth.permissions import allowed_team_filter, require_roles_with_csrf
from app.auth.service import SecurityContext
from app.core.database import get_db
from app.graph.models import (
    GraphEntity,
    GraphRelationship,
    ProjectRepoMapping,
    ProviderUserMapping,
)
from app.organisations.models import OrgRole

router = APIRouter(prefix="/api", tags=["graph"])


class ProjectRepoMappingCreate(BaseModel):
    jira_project_id: uuid.UUID
    github_project_id: uuid.UUID
    slack_channel_ref: str | None = None


class UserMappingCreate(BaseModel):
    user_id: uuid.UUID
    provider: str = Field(..., pattern=r"^(github|jira|slack)$")
    external_user_id: str
    external_handle: str | None = None


def _serialise_entity(e: GraphEntity) -> dict[str, Any]:
    return {
        "id": str(e.id),
        "entity_type": e.entity_type,
        "provider": e.provider,
        "external_id": e.external_id,
        "display_name": e.display_name,
        "source_url": e.source_url,
        "metadata": e.metadata_json,
    }


@router.get("/graph/entities", response_model=dict[str, Any])
def list_graph_entities(
    entity_type: str | None = Query(default=None),
    q: str | None = Query(default=None),
    limit: int = Query(default=100, ge=1, le=200),
    ctx: SecurityContext = Depends(require_active_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    stmt = (
        select(GraphEntity)
        .where(GraphEntity.organisation_id == ctx.active_organisation_id)
        .order_by(GraphEntity.updated_at.desc())
        .limit(limit)
    )
    team_filter = allowed_team_filter(ctx)
    if team_filter is not None and team_filter:
        stmt = stmt.where((GraphEntity.team_id.in_(team_filter)) | (GraphEntity.team_id.is_(None)))
    if entity_type:
        stmt = stmt.where(GraphEntity.entity_type == entity_type.upper())
    if q:
        stmt = stmt.where(GraphEntity.display_name.ilike(f"%{q}%"))
    rows = list(db.execute(stmt).scalars().all())
    return {"items": [_serialise_entity(r) for r in rows], "count": len(rows)}


@router.get("/graph/relationships", response_model=dict[str, Any])
def get_graph_relationships(
    root_entity_id: uuid.UUID | None = Query(default=None),
    limit: int = Query(default=150, ge=1, le=300),
    ctx: SecurityContext = Depends(require_active_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    stmt = (
        select(GraphRelationship)
        .where(GraphRelationship.organisation_id == ctx.active_organisation_id)
        .limit(limit)
    )
    if root_entity_id is not None:
        stmt = stmt.where(
            (GraphRelationship.source_entity_id == root_entity_id)
            | (GraphRelationship.target_entity_id == root_entity_id)
        )
    edges = list(db.execute(stmt).scalars().all())
    entity_ids = {e.source_entity_id for e in edges} | {e.target_entity_id for e in edges}
    if root_entity_id:
        entity_ids.add(root_entity_id)

    nodes: list[GraphEntity] = []
    if entity_ids:
        nodes = list(
            db.execute(
                select(GraphEntity).where(
                    GraphEntity.organisation_id == ctx.active_organisation_id,
                    GraphEntity.id.in_(entity_ids),
                )
            )
            .scalars()
            .all()
        )
    return {
        "nodes": [_serialise_entity(n) for n in nodes],
        "edges": [
            {
                "id": str(r.id),
                "source": str(r.source_entity_id),
                "target": str(r.target_entity_id),
                "relationship_type": r.relationship_type,
                "evidence_type": r.evidence_type,
                "evidence_ref": r.evidence_ref,
                "confidence_score": float(r.confidence_score),
            }
            for r in edges
        ],
    }


@router.get("/mappings", response_model=dict[str, Any])
def list_mappings(
    ctx: SecurityContext = Depends(require_active_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    proj_maps = list(
        db.execute(
            select(ProjectRepoMapping).where(
                ProjectRepoMapping.organisation_id == ctx.active_organisation_id
            )
        )
        .scalars()
        .all()
    )
    user_maps = list(
        db.execute(
            select(ProviderUserMapping).where(
                ProviderUserMapping.organisation_id == ctx.active_organisation_id
            )
        )
        .scalars()
        .all()
    )
    return {
        "project_repo_mappings": [
            {
                "id": str(m.id),
                "jira_project_id": str(m.jira_project_id),
                "github_project_id": str(m.github_project_id),
                "slack_channel_ref": m.slack_channel_ref,
            }
            for m in proj_maps
        ],
        "user_mappings": [
            {
                "id": str(m.id),
                "user_id": str(m.user_id),
                "provider": m.provider,
                "external_user_id": m.external_user_id,
                "external_handle": m.external_handle,
                "verified_by": m.verified_by,
            }
            for m in user_maps
        ],
    }


@router.post("/mappings/project-repo", status_code=201)
def create_project_repo_mapping(
    payload: ProjectRepoMappingCreate,
    request: Request,
    ctx: SecurityContext = Depends(require_roles_with_csrf(OrgRole.ADMIN)),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    assert ctx.active_organisation_id is not None
    m = ProjectRepoMapping(
        organisation_id=ctx.active_organisation_id,
        jira_project_id=payload.jira_project_id,
        github_project_id=payload.github_project_id,
        slack_channel_ref=payload.slack_channel_ref,
        created_by_user_id=ctx.user.id,
    )
    db.add(m)
    db.flush()
    record_audit_event(
        db,
        organisation_id=ctx.active_organisation_id,
        actor_user_id=ctx.user.id,
        action="mapping.project_repo_created",
        resource_type="project_repo_mapping",
        resource_id=str(m.id),
        ip_address=request.client.host if request.client else None,
    )
    return {"id": str(m.id), "status": "created"}


@router.post("/mappings/user", status_code=201)
def create_user_mapping(
    payload: UserMappingCreate,
    request: Request,
    ctx: SecurityContext = Depends(require_roles_with_csrf(OrgRole.ADMIN)),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    assert ctx.active_organisation_id is not None
    m = ProviderUserMapping(
        organisation_id=ctx.active_organisation_id,
        user_id=payload.user_id,
        provider=payload.provider,
        external_user_id=payload.external_user_id,
        external_handle=payload.external_handle,
        verified_by="ADMIN_CONFIRMED",
    )
    db.add(m)
    db.flush()
    record_audit_event(
        db,
        organisation_id=ctx.active_organisation_id,
        actor_user_id=ctx.user.id,
        action="mapping.user_created",
        resource_type="provider_user_mapping",
        resource_id=str(m.id),
        ip_address=request.client.host if request.client else None,
    )
    return {"id": str(m.id), "status": "created"}
