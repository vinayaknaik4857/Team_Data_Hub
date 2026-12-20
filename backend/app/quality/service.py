"""Data Trust Engine: Trust Score = 0.30*F + 0.25*C + 0.25*V + 0.20*U."""

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import desc, select
from sqlalchemy.orm import Session

from app.audit.service import emit_notification
from app.integrations.models import ProviderConnection
from app.processing.models import ProcessedRecord
from app.quality.models import DataQualityMetric


def calculate_freshness_score(
    last_synced_at: datetime | None,
    sync_interval_minutes: int,
    *,
    now: datetime | None = None,
) -> tuple[float, float | None]:
    """Return `(freshness_score_0_100, lag_minutes)`.

    - `<= 1x` interval -> 100.0
    - `1x..4x` interval -> linear decay from 100.0 to 0.0
    - `> 4x` interval or never synced -> 0.0
    """
    if last_synced_at is None:
        return 0.0, None
    ref = now or datetime.now(UTC)
    if last_synced_at.tzinfo is None:
        last_synced_at = last_synced_at.replace(tzinfo=UTC)
    lag_min = max(0.0, (ref - last_synced_at).total_seconds() / 60.0)
    interval = max(1.0, float(sync_interval_minutes))
    if lag_min <= interval:
        return 100.0, round(lag_min, 1)
    if lag_min >= 4.0 * interval:
        return 0.0, round(lag_min, 1)
    score = 100.0 * (1.0 - (lag_min - interval) / (3.0 * interval))
    return round(max(0.0, min(100.0, score)), 2), round(lag_min, 1)


def calculate_weighted_trust_score(
    freshness: float, completeness: float, validity: float, uniqueness: float
) -> float:
    """Compute `0.30F + 0.25C + 0.25V + 0.20U` clamped to [0, 100]."""
    raw = 0.30 * freshness + 0.25 * completeness + 0.25 * validity + 0.20 * uniqueness
    return round(max(0.0, min(100.0, raw)), 2)


def compute_trust_metrics(
    db: Session,
    *,
    organisation_id: uuid.UUID,
    provider_connection_id: uuid.UUID | None = None,
) -> DataQualityMetric:
    """Evaluate real processed records and connection lag to persist a DataQualityMetric row."""
    now = datetime.now(UTC)
    conn: ProviderConnection | None = None
    if provider_connection_id is not None:
        conn = db.execute(
            select(ProviderConnection).where(ProviderConnection.id == provider_connection_id)
        ).scalar_one_or_none()

    if conn is not None:
        freshness, lag_min = calculate_freshness_score(
            conn.last_synced_at, conn.sync_interval_minutes, now=now
        )
        proc_stmt = select(ProcessedRecord).where(
            ProcessedRecord.organisation_id == organisation_id,
            ProcessedRecord.provider == conn.provider,
        )
    else:
        conns = list(
            db.execute(
                select(ProviderConnection).where(
                    ProviderConnection.organisation_id == organisation_id
                )
            )
            .scalars()
            .all()
        )
        if conns:
            scores = [
                calculate_freshness_score(c.last_synced_at, c.sync_interval_minutes, now=now)[0]
                for c in conns
            ]
            freshness = round(sum(scores) / len(scores), 2)
        else:
            freshness = 0.0
        lag_min = None
        proc_stmt = select(ProcessedRecord).where(
            ProcessedRecord.organisation_id == organisation_id
        )

    records = list(db.execute(proc_stmt.limit(5000)).scalars().all())
    total = len(records)
    explanations: list[str] = []

    if total == 0:
        completeness = validity = uniqueness = 100.0 if conn is None else 0.0
        missing_count = invalid_count = duplicate_count = 0
        explanations.append("No processed records available yet for quality evaluation.")
    else:
        missing_fields: dict[str, int] = {}
        invalid_count = 0
        duplicate_count = 0
        complete_count = 0
        for rec in records:
            errs = list(rec.validation_errors or [])
            if rec.validation_status == "INVALID":
                invalid_count += 1
            if rec.is_duplicate:
                duplicate_count += 1
            missing_here = [e for e in errs if e.get("code") == "MISSING_REQUIRED_FIELD"]
            if not missing_here:
                complete_count += 1
            for e in missing_here:
                fname = str(e.get("field") or "unknown")
                missing_fields[fname] = missing_fields.get(fname, 0) + 1

        missing_count = total - complete_count
        completeness = round((complete_count / total) * 100.0, 2)
        validity = round(((total - invalid_count) / total) * 100.0, 2)
        uniqueness = round(((total - duplicate_count) / total) * 100.0, 2)

        if missing_count > 0:
            explanations.append(f"{missing_count} record(s) missing required fields.")
        if invalid_count > 0:
            explanations.append(f"{invalid_count} record(s) failed schema validation.")
        if duplicate_count > 0:
            explanations.append(f"{duplicate_count} duplicate logical record(s) flagged.")
    if freshness < 60:
        explanations.append(
            f"Data freshness is stale ({lag_min}m since last sync)."
            if lag_min is not None
            else "Connection has never completed a sync."
        )

    trust = calculate_weighted_trust_score(freshness, completeness, validity, uniqueness)

    previous = db.execute(
        select(DataQualityMetric)
        .where(
            DataQualityMetric.organisation_id == organisation_id,
            DataQualityMetric.provider_connection_id == provider_connection_id,
        )
        .order_by(desc(DataQualityMetric.measured_at))
        .limit(1)
    ).scalar_one_or_none()
    delta = round(trust - float(previous.trust_score), 2) if previous else None

    issues_payload: dict[str, Any] = {
        "lag_minutes": lag_min,
        "missing_records": missing_count,
        "invalid_records": invalid_count,
        "duplicate_records": duplicate_count,
        "delta_vs_previous": delta,
        "explanations": explanations,
        "status": "HEALTHY" if trust >= 85 else ("DEGRADED" if trust >= 60 else "CRITICAL"),
    }

    metric = DataQualityMetric(
        organisation_id=organisation_id,
        provider_connection_id=provider_connection_id,
        measured_at=now,
        freshness_score=Decimal(str(freshness)),
        completeness_score=Decimal(str(completeness)),
        validity_score=Decimal(str(validity)),
        uniqueness_score=Decimal(str(uniqueness)),
        trust_score=Decimal(str(trust)),
        sample_size=total,
        issues_json=issues_payload,
    )
    db.add(metric)
    db.flush()

    if delta is not None and delta <= -10.0:
        emit_notification(
            db,
            organisation_id=organisation_id,
            severity="WARNING",
            category="QUALITY_DROP",
            title="Data Trust Score dropped significantly",
            message=f"Score dropped by {abs(delta):.1f} points to {trust:.1f}. "
            + " ".join(explanations),
            related_resource_type="data_quality_metric",
            related_resource_id=str(metric.id),
        )
    return metric
