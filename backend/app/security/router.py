"""Security Centre REST API router surfacing real automated security test runs."""

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Header
from pydantic import BaseModel, Field
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.audit.models import SecurityTestRun
from app.auth.permissions import require_roles
from app.auth.service import SecurityContext
from app.core.config import Settings, get_settings
from app.core.crypto import constant_time_equals
from app.core.database import get_db
from app.core.errors import PermissionDeniedError
from app.organisations.models import OrgRole

router = APIRouter(prefix="/api/security", tags=["security"])


class SecurityRunIngest(BaseModel):
    commit_sha: str = Field(..., min_length=6, max_length=64)
    run_source: str = Field(default="CI", pattern=r"^(CI|MANUAL_CLI)$")
    started_at: datetime
    completed_at: datetime
    total_tests: int = Field(..., ge=0)
    passed: int = Field(..., ge=0)
    failed: int = Field(..., ge=0)
    results_json: list[dict[str, Any]] = Field(default_factory=list)


@router.get("/runs", response_model=dict[str, Any])
def list_security_runs(
    _ctx: SecurityContext = Depends(require_roles(OrgRole.ADMIN)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    rows = list(
        db.execute(select(SecurityTestRun).order_by(desc(SecurityTestRun.completed_at)).limit(20))
        .scalars()
        .all()
    )
    return {
        "items": [
            {
                "id": str(r.id),
                "commit_sha": r.commit_sha,
                "run_source": r.run_source,
                "started_at": r.started_at.isoformat(),
                "completed_at": r.completed_at.isoformat(),
                "total_tests": r.total_tests,
                "passed": r.passed,
                "failed": r.failed,
                "results": r.results_json,
            }
            for r in rows
        ],
        "count": len(rows),
    }


@router.post("/runs/ingest", status_code=201)
def ingest_security_run(
    payload: SecurityRunIngest,
    x_security_ingest_token: str = Header(default=""),
    settings: Settings = Depends(get_settings),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    if not settings.security_ingest_token or not constant_time_equals(
        x_security_ingest_token, settings.security_ingest_token
    ):
        raise PermissionDeniedError("Invalid security test ingest token.")
    run = SecurityTestRun(
        commit_sha=payload.commit_sha,
        run_source=payload.run_source,
        started_at=payload.started_at,
        completed_at=payload.completed_at,
        total_tests=payload.total_tests,
        passed=payload.passed,
        failed=payload.failed,
        results_json=payload.results_json,
    )
    db.add(run)
    db.flush()
    return {"id": str(run.id), "status": "recorded"}
