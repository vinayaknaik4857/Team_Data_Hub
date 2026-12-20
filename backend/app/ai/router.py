"""AI Intelligence Centre REST API router (zero-trust read-only analytics + audit logging)."""

import time
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.ai.templates import APPROVED_TEMPLATES, match_query_template
from app.ai.validator import validate_ai_sql
from app.audit.models import AiQueryLog
from app.auth.dependencies import verify_csrf
from app.auth.service import SecurityContext
from app.core.database import get_ai_engine, get_db, set_rls_context
from app.core.errors import PermissionDeniedError

router = APIRouter(prefix="/api/ai", tags=["ai"])


class AiQueryRequest(BaseModel):
    question: str = Field(..., min_length=3, max_length=500)


@router.get("/templates", response_model=dict[str, Any])
def list_supported_templates(
    _ctx: SecurityContext = Depends(verify_csrf),
) -> dict[str, Any]:
    return {
        "items": [
            {
                "template_id": t.template_id,
                "title": t.title,
                "example_question": t.example_question,
                "source_view": t.source_view,
            }
            for t in APPROVED_TEMPLATES
        ]
    }


@router.post("/query", response_model=dict[str, Any])
def run_ai_query(
    payload: AiQueryRequest,
    ctx: SecurityContext = Depends(verify_csrf),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Execute a safe, validated, read-only natural-language analytics query."""
    if ctx.active_organisation_id is None:
        raise PermissionDeniedError("An active organisation context is required.")

    started = time.perf_counter()
    template = match_query_template(payload.question)
    if template is None:
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        reason = (
            "Question did not match an approved read-only analytics template. "
            "Try one of the supported example questions."
        )
        db.add(
            AiQueryLog(
                organisation_id=ctx.active_organisation_id,
                user_id=ctx.user.id,
                question_text=payload.question,
                template_id=None,
                generated_sql=None,
                validation_passed=False,
                rejection_reason=reason,
                row_count=0,
                execution_ms=elapsed_ms,
            )
        )
        db.flush()
        return {
            "status": "unsupported",
            "answer": reason,
            "supported_questions": [t.example_question for t in APPROVED_TEMPLATES],
            "rows": [],
            "sources": [],
        }

    validation = validate_ai_sql(template.sql, max_limit=100)
    if not validation.valid:
        elapsed_ms = int((time.perf_counter() - started) * 1000)
        db.add(
            AiQueryLog(
                organisation_id=ctx.active_organisation_id,
                user_id=ctx.user.id,
                question_text=payload.question,
                template_id=template.template_id,
                generated_sql=template.sql,
                validation_passed=False,
                rejection_reason=validation.reason,
                row_count=0,
                execution_ms=elapsed_ms,
            )
        )
        db.flush()
        return {
            "status": "rejected",
            "answer": f"Query rejected by SQL guardrail: {validation.reason}",
            "rows": [],
            "sources": [],
        }

    # Execute strictly under nexus_ai_ro read-only role with transaction-local RLS
    ai_engine = get_ai_engine()
    rows: list[dict[str, Any]] = []
    with ai_engine.connect() as conn:
        with conn.begin():
            conn.execute(
                text(
                    """
                    SELECT
                        set_config('app.current_org_id', :org_id, true),
                        set_config('app.current_user_id', :user_id, true),
                        set_config('app.is_platform_admin', :is_admin, true),
                        set_config('app.current_role', :role, true)
                    """
                ),
                {
                    "org_id": str(ctx.active_organisation_id),
                    "user_id": str(ctx.user.id),
                    "is_admin": "true" if ctx.is_platform_admin else "false",
                    "role": ctx.active_role or "",
                },
            )
            result = conn.execute(text(template.sql), {"org_id": ctx.active_organisation_id})
            for mapping in result.mappings().all():
                rows.append(
                    {
                        k: (v.isoformat() if isinstance(v, datetime) else v)
                        for k, v in dict(mapping).items()
                    }
                )

    elapsed_ms = int((time.perf_counter() - started) * 1000)
    freshness_at = datetime.now(UTC)

    set_rls_context(
        db,
        organisation_id=ctx.active_organisation_id,
        user_id=ctx.user.id,
        is_platform_admin=ctx.is_platform_admin,
        role=ctx.active_role,
        team_ids=ctx.team_ids,
    )
    db.add(
        AiQueryLog(
            organisation_id=ctx.active_organisation_id,
            user_id=ctx.user.id,
            question_text=payload.question,
            template_id=template.template_id,
            generated_sql=template.sql,
            validation_passed=True,
            row_count=len(rows),
            execution_ms=elapsed_ms,
            data_freshness_at=freshness_at,
        )
    )
    db.flush()

    answer = (
        f"Executed approved view `{template.source_view}` and returned {len(rows)} record(s) "
        f"scoped strictly to your organisation in {elapsed_ms} ms."
        if rows
        else f"No matching records found in `{template.source_view}` for your organisation."
    )
    return {
        "status": "ok",
        "template_id": template.template_id,
        "title": template.title,
        "answer": answer,
        "rows": rows,
        "row_count": len(rows),
        "execution_ms": elapsed_ms,
        "sources": [template.source_view],
        "data_freshness_at": freshness_at.isoformat(),
    }
