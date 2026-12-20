"""Data Quality and Lineage REST API router."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.auth.dependencies import require_active_org
from app.auth.service import SecurityContext
from app.core.database import get_db
from app.core.errors import ResourceNotFoundError
from app.ingestion.models import RawRecord
from app.integrations.models import ProviderConnection, SyncJob
from app.processing.models import ProcessedRecord
from app.quality.models import DataLineage, DataQualityMetric

router = APIRouter(prefix="/api/quality", tags=["quality"])


@router.get("/overview", response_model=dict[str, Any])
def get_quality_overview(
    ctx: SecurityContext = Depends(require_active_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    conns = list(
        db.execute(
            select(ProviderConnection).where(
                ProviderConnection.organisation_id == ctx.active_organisation_id
            )
        )
        .scalars()
        .all()
    )
    providers_summary: list[dict[str, Any]] = []
    trust_scores: list[float] = []
    for conn in conns:
        latest = db.execute(
            select(DataQualityMetric)
            .where(
                DataQualityMetric.organisation_id == ctx.active_organisation_id,
                DataQualityMetric.provider_connection_id == conn.id,
            )
            .order_by(desc(DataQualityMetric.measured_at))
            .limit(1)
        ).scalar_one_or_none()
        if latest:
            trust_scores.append(float(latest.trust_score))
        providers_summary.append(
            {
                "provider_connection_id": str(conn.id),
                "provider": conn.provider,
                "display_name": conn.display_name,
                "status": conn.status,
                "last_synced_at": conn.last_synced_at.isoformat() if conn.last_synced_at else None,
                "last_error": conn.last_error,
                "metric": (
                    {
                        "trust_score": float(latest.trust_score),
                        "freshness_score": float(latest.freshness_score),
                        "completeness_score": float(latest.completeness_score),
                        "validity_score": float(latest.validity_score),
                        "uniqueness_score": float(latest.uniqueness_score),
                        "sample_size": latest.sample_size,
                        "measured_at": latest.measured_at.isoformat(),
                        "issues": latest.issues_json,
                    }
                    if latest
                    else None
                ),
            }
        )

    trend_rows = list(
        db.execute(
            select(DataQualityMetric)
            .where(DataQualityMetric.organisation_id == ctx.active_organisation_id)
            .order_by(desc(DataQualityMetric.measured_at))
            .limit(20)
        )
        .scalars()
        .all()
    )
    overall = round(sum(trust_scores) / len(trust_scores), 2) if trust_scores else None
    return {
        "formula": "Trust Score = 0.30F + 0.25C + 0.25V + 0.20U",
        "overall_trust_score": overall,
        "providers": providers_summary,
        "recent_measurements": [
            {
                "id": str(m.id),
                "measured_at": m.measured_at.isoformat(),
                "trust_score": float(m.trust_score),
                "freshness_score": float(m.freshness_score),
                "completeness_score": float(m.completeness_score),
                "validity_score": float(m.validity_score),
                "uniqueness_score": float(m.uniqueness_score),
                "issues": m.issues_json,
            }
            for m in reversed(trend_rows)
        ],
    }


@router.get("/lineage/{record_id}", response_model=dict[str, Any])
def get_record_lineage(
    record_id: uuid.UUID,
    ctx: SecurityContext = Depends(require_active_org),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Trace lineage from raw provider record -> sync job -> processed record -> target entity."""
    lineage = db.execute(
        select(DataLineage)
        .where(
            DataLineage.organisation_id == ctx.active_organisation_id,
            (DataLineage.processed_record_id == record_id)
            | (DataLineage.raw_record_id == record_id)
            | (DataLineage.target_record_id == record_id),
        )
        .order_by(desc(DataLineage.processed_at))
        .limit(1)
    ).scalar_one_or_none()
    if lineage is None:
        raise ResourceNotFoundError("Lineage record not found for the given ID.")

    raw = db.execute(
        select(RawRecord).where(RawRecord.id == lineage.raw_record_id)
    ).scalar_one_or_none()
    proc = db.execute(
        select(ProcessedRecord).where(ProcessedRecord.id == lineage.processed_record_id)
    ).scalar_one_or_none()
    job = db.execute(select(SyncJob).where(SyncJob.id == lineage.sync_job_id)).scalar_one_or_none()

    return {
        "lineage_id": str(lineage.id),
        "provider": lineage.provider,
        "external_record_id": lineage.external_record_id,
        "processing_version": lineage.processing_version,
        "processed_at": lineage.processed_at.isoformat(),
        "target_table": lineage.target_table,
        "target_record_id": str(lineage.target_record_id) if lineage.target_record_id else None,
        "raw_record": (
            {
                "id": str(raw.id),
                "version": raw.version,
                "collected_at": raw.collected_at.isoformat(),
                "source_updated_at": raw.source_updated_at.isoformat()
                if raw.source_updated_at
                else None,
            }
            if raw
            else None
        ),
        "sync_job": (
            {
                "id": str(job.id),
                "trigger_type": job.trigger_type,
                "status": job.status,
                "completed_at": job.completed_at.isoformat() if job.completed_at else None,
            }
            if job
            else None
        ),
        "processed_record": (
            {
                "id": str(proc.id),
                "entity_kind": proc.entity_kind,
                "validation_status": proc.validation_status,
                "validation_errors": proc.validation_errors,
            }
            if proc
            else None
        ),
    }
