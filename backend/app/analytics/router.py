"""Analytics REST API router backed by real PostgreSQL joins and aggregations."""

from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import case, desc, func, select
from sqlalchemy.orm import Session

from app.auth.dependencies import require_active_org
from app.auth.permissions import allowed_team_filter
from app.auth.service import SecurityContext
from app.core.database import get_db
from app.graph.models import GraphRelationship
from app.integrations.models import ProviderConnection, SyncJob
from app.organisations.models import Team
from app.processing.models import Activity, Project, Task
from app.quality.models import DataQualityMetric

router = APIRouter(prefix="/api/analytics", tags=["analytics"])


@router.get("/overview", response_model=dict[str, Any])
def get_analytics_overview(
    ctx: SecurityContext = Depends(require_active_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    org_id = ctx.active_organisation_id
    team_filter = allowed_team_filter(ctx)

    proj_stmt = select(func.count(Project.id)).where(Project.organisation_id == org_id)
    task_stmt = select(
        func.count(Task.id).label("total_tasks"),
        func.sum(case((Task.status.in_(["OPEN", "IN_PROGRESS", "IN_REVIEW"]), 1), else_=0)).label(
            "unresolved_tasks"
        ),
        func.sum(case((Task.task_type == "PR", 1), else_=0)).label("total_prs"),
    ).where(Task.organisation_id == org_id)
    act_stmt = select(func.count(Activity.id)).where(Activity.organisation_id == org_id)

    if team_filter is not None and team_filter:
        proj_stmt = proj_stmt.where(
            (Project.team_id.in_(team_filter)) | (Project.team_id.is_(None))
        )
        task_stmt = task_stmt.where((Task.team_id.in_(team_filter)) | (Task.team_id.is_(None)))
        act_stmt = act_stmt.where(
            (Activity.team_id.in_(team_filter)) | (Activity.team_id.is_(None))
        )

    project_count = int(db.execute(proj_stmt).scalar_one() or 0)
    task_agg = db.execute(task_stmt).mappings().one()
    activity_count = int(db.execute(act_stmt).scalar_one() or 0)
    rel_count = int(
        db.execute(
            select(func.count(GraphRelationship.id)).where(
                GraphRelationship.organisation_id == org_id
            )
        ).scalar_one()
        or 0
    )
    conns = list(
        db.execute(select(ProviderConnection).where(ProviderConnection.organisation_id == org_id))
        .scalars()
        .all()
    )
    latest_jobs = list(
        db.execute(
            select(SyncJob)
            .where(SyncJob.organisation_id == org_id)
            .order_by(desc(SyncJob.created_at))
            .limit(5)
        )
        .scalars()
        .all()
    )
    latest_trust = db.execute(
        select(DataQualityMetric.trust_score)
        .where(DataQualityMetric.organisation_id == org_id)
        .order_by(desc(DataQualityMetric.measured_at))
        .limit(1)
    ).scalar_one_or_none()

    # Provider breakdown for charts
    prov_breakdown = db.execute(
        select(Activity.provider, func.count(Activity.id).label("count"))
        .where(Activity.organisation_id == org_id)
        .group_by(Activity.provider)
    ).mappings()

    return {
        "kpis": {
            "projects": project_count,
            "total_tasks": int(task_agg["total_tasks"] or 0),
            "unresolved_tasks": int(task_agg["unresolved_tasks"] or 0),
            "pull_requests": int(task_agg["total_prs"] or 0),
            "activities": activity_count,
            "graph_relationships": rel_count,
            "connected_providers": sum(1 for c in conns if c.status == "CONNECTED"),
            "trust_score": float(latest_trust) if latest_trust is not None else None,
        },
        "activity_by_provider": [dict(r) for r in prov_breakdown],
        "recent_jobs": [
            {
                "id": str(j.id),
                "status": j.status,
                "trigger_type": j.trigger_type,
                "records_fetched": j.records_fetched,
                "completed_at": j.completed_at.isoformat() if j.completed_at else None,
            }
            for j in latest_jobs
        ],
    }


@router.get("/projects", response_model=dict[str, Any])
def get_project_analytics(
    ctx: SecurityContext = Depends(require_active_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Meaningful SQL JOIN + conditional aggregation across projects, teams, and tasks."""
    org_id = ctx.active_organisation_id
    team_filter = allowed_team_filter(ctx)

    stmt = (
        select(
            Project.id.label("project_id"),
            Project.key.label("project_key"),
            Project.name.label("project_name"),
            Project.provider,
            Team.name.label("team_name"),
            func.count(Task.id).label("total_items"),
            func.sum(
                case((Task.status.in_(["OPEN", "IN_PROGRESS", "IN_REVIEW"]), 1), else_=0)
            ).label("unresolved_count"),
            func.sum(
                case(
                    (
                        Task.status.in_(["OPEN", "IN_PROGRESS", "IN_REVIEW"])
                        & Task.priority.in_(["HIGH", "CRITICAL"]),
                        1,
                    ),
                    else_=0,
                )
            ).label("high_priority_unresolved"),
            func.sum(case((Task.status.in_(["DONE", "CLOSED"]), 1), else_=0)).label(
                "resolved_count"
            ),
        )
        .outerjoin(Team, Team.id == Project.team_id)
        .outerjoin(Task, Task.project_id == Project.id)
        .where(Project.organisation_id == org_id)
        .group_by(Project.id, Project.key, Project.name, Project.provider, Team.name)
        .order_by(desc("unresolved_count"), Project.name.asc())
    )
    if team_filter is not None and team_filter:
        stmt = stmt.where((Project.team_id.in_(team_filter)) | (Project.team_id.is_(None)))

    rows = [
        {
            "project_id": str(r["project_id"]),
            "project_key": r["project_key"],
            "project_name": r["project_name"],
            "provider": r["provider"],
            "team_name": r["team_name"] or "Unassigned",
            "total_items": int(r["total_items"] or 0),
            "unresolved_count": int(r["unresolved_count"] or 0),
            "high_priority_unresolved": int(r["high_priority_unresolved"] or 0),
            "resolved_count": int(r["resolved_count"] or 0),
        }
        for r in db.execute(stmt).mappings().all()
    ]
    return {"items": rows, "count": len(rows)}


@router.get("/teams", response_model=dict[str, Any])
def get_team_analytics(
    ctx: SecurityContext = Depends(require_active_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Meaningful SQL JOIN + aggregation of activity volume per team."""
    org_id = ctx.active_organisation_id
    team_filter = allowed_team_filter(ctx)

    stmt = (
        select(
            Team.id.label("team_id"),
            Team.name.label("team_name"),
            func.count(Activity.id).label("total_activities"),
            func.sum(case((Activity.activity_type == "COMMIT", 1), else_=0)).label("commits"),
            func.sum(
                case((Activity.activity_type.in_(["PR_OPENED", "PR_MERGED"]), 1), else_=0)
            ).label("pull_requests"),
            func.sum(case((Activity.activity_type == "ISSUE_UPDATED", 1), else_=0)).label(
                "issue_updates"
            ),
            func.sum(case((Activity.activity_type == "MESSAGE_REF", 1), else_=0)).label(
                "discussion_refs"
            ),
        )
        .outerjoin(Activity, Activity.team_id == Team.id)
        .where(Team.organisation_id == org_id)
        .group_by(Team.id, Team.name)
        .order_by(desc("total_activities"), Team.name.asc())
    )
    if team_filter is not None:
        if not team_filter:
            return {"items": [], "count": 0}
        stmt = stmt.where(Team.id.in_(team_filter))

    rows = [
        {
            "team_id": str(r["team_id"]),
            "team_name": r["team_name"],
            "total_activities": int(r["total_activities"] or 0),
            "commits": int(r["commits"] or 0),
            "pull_requests": int(r["pull_requests"] or 0),
            "issue_updates": int(r["issue_updates"] or 0),
            "discussion_refs": int(r["discussion_refs"] or 0),
        }
        for r in db.execute(stmt).mappings().all()
    ]
    return {"items": rows, "count": len(rows)}
