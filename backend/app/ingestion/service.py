"""Automated ingestion engine: idempotent append-only raw storage, retries & job replay."""

import random
import time
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import desc, select, update
from sqlalchemy.orm import Session

from app.audit.service import emit_notification
from app.core.config import get_settings
from app.core.crypto import CredentialCipher, canonical_payload_hash
from app.core.logging import get_logger
from app.ingestion.models import RawRecord
from app.integrations.base import (
    BaseConnector,
    ConnectorAuthError,
    ConnectorError,
    ConnectorRateLimitError,
    RawBatchItem,
)
from app.integrations.models import ProviderConnection, SyncJob, SyncJobEvent
from app.integrations.registry import get_connector

logger = get_logger(__name__)

MAX_RETRIES = 3


def log_job_event(
    db: Session,
    *,
    organisation_id: uuid.UUID,
    sync_job_id: uuid.UUID,
    level: str,
    stage: str,
    message: str,
    metadata: dict[str, Any] | None = None,
) -> None:
    db.add(
        SyncJobEvent(
            organisation_id=organisation_id,
            sync_job_id=sync_job_id,
            level=level,
            stage=stage,
            message=message,
            metadata_json=metadata or {},
        )
    )
    db.flush()


def store_raw_record_idempotent(
    db: Session,
    *,
    organisation_id: uuid.UUID,
    provider_connection_id: uuid.UUID,
    sync_job_id: uuid.UUID,
    item: RawBatchItem,
) -> tuple[RawRecord, str]:
    """Append an immutable raw JSONB record without overwriting history.

    Returns `(record, outcome)` where `outcome` is `'inserted'`, `'updated'`, or `'skipped'`.
    """
    digest = canonical_payload_hash(item.payload)

    # Identical payload already captured? Idempotent no-op.
    existing_same = db.execute(
        select(RawRecord).where(
            RawRecord.provider_connection_id == provider_connection_id,
            RawRecord.record_type == item.record_type,
            RawRecord.external_record_id == item.external_record_id,
            RawRecord.payload_hash == digest,
        )
    ).scalar_one_or_none()
    if existing_same is not None:
        return existing_same, "skipped"

    latest = db.execute(
        select(RawRecord)
        .where(
            RawRecord.provider_connection_id == provider_connection_id,
            RawRecord.record_type == item.record_type,
            RawRecord.external_record_id == item.external_record_id,
            RawRecord.is_latest.is_(True),
        )
        .order_by(desc(RawRecord.version))
        .limit(1)
    ).scalar_one_or_none()

    next_version = (latest.version + 1) if latest is not None else 1
    if latest is not None:
        # Column-level privilege allows flipping is_latest ONLY; payload stays immutable
        db.execute(update(RawRecord).where(RawRecord.id == latest.id).values(is_latest=False))

    rec = RawRecord(
        organisation_id=organisation_id,
        provider_connection_id=provider_connection_id,
        sync_job_id=sync_job_id,
        external_record_id=item.external_record_id,
        record_type=item.record_type,
        payload=item.payload,
        payload_hash=digest,
        version=next_version,
        is_latest=True,
        source_updated_at=item.source_updated_at,
    )
    db.add(rec)
    db.flush()
    return rec, ("updated" if latest is not None else "inserted")


def execute_sync_job(
    db: Session,
    *,
    job: SyncJob,
    connection: ProviderConnection,
    connector: BaseConnector | None = None,
    credentials_override: dict[str, Any] | None = None,
) -> SyncJob:
    """Run full ingestion -> raw storage -> processing -> graph -> quality pipeline for a job."""
    from app.graph.service import build_graph_for_organisation
    from app.processing.service import process_raw_records_for_job
    from app.quality.service import compute_trust_metrics

    conn_impl = connector or get_connector(connection.provider)
    job.status = "RUNNING"
    job.started_at = datetime.now(UTC)
    db.flush()
    log_job_event(
        db,
        organisation_id=job.organisation_id,
        sync_job_id=job.id,
        level="INFO",
        stage="FETCH",
        message=f"Starting {connection.provider} sync job ({job.trigger_type}).",
    )

    try:
        if credentials_override is not None:
            creds = credentials_override
        elif connection.encrypted_credentials:
            settings = get_settings()
            cipher = CredentialCipher(
                settings.credential_encryption_key, settings.credential_key_id
            )
            creds = cipher.decrypt_json(connection.encrypted_credentials)
        else:
            raise ConnectorAuthError("Provider connection has no stored credentials.")

        auth_ctx = conn_impl.authenticate(creds)

        fetched = inserted = updated = skipped = failed = 0
        latest_cursor = dict(connection.sync_cursor or {})

        attempt = 0
        while True:
            try:
                for batch in conn_impl.fetch_data(
                    auth_ctx,
                    cursor=connection.sync_cursor,
                    since=connection.last_synced_at,
                ):
                    for item in batch.items:
                        fetched += 1
                        val = conn_impl.validate_response(item.record_type, item.payload)
                        if val.status == "INVALID":
                            failed += 1
                            log_job_event(
                                db,
                                organisation_id=job.organisation_id,
                                sync_job_id=job.id,
                                level="WARN",
                                stage="VALIDATE",
                                message=(
                                    f"Invalid {item.record_type} payload "
                                    f"{item.external_record_id}"
                                ),
                                metadata={"errors": val.errors},
                            )
                            continue
                        _rec, outcome = store_raw_record_idempotent(
                            db,
                            organisation_id=job.organisation_id,
                            provider_connection_id=connection.id,
                            sync_job_id=job.id,
                            item=item,
                        )
                        if outcome == "inserted":
                            inserted += 1
                        elif outcome == "updated":
                            updated += 1
                        else:
                            skipped += 1
                    if batch.next_cursor:
                        latest_cursor.update(batch.next_cursor)
                break
            except ConnectorRateLimitError as rl_exc:
                attempt += 1
                job.retry_count = attempt
                if attempt > MAX_RETRIES:
                    raise
                backoff = min(rl_exc.retry_after_seconds, 2**attempt) + random.uniform(0.1, 0.5)  # noqa: S311
                log_job_event(
                    db,
                    organisation_id=job.organisation_id,
                    sync_job_id=job.id,
                    level="WARN",
                    stage="FETCH",
                    message=(
                        f"Rate limited; retrying attempt {attempt}/{MAX_RETRIES} "
                        f"after {backoff:.1f}s."
                    ),
                )
                time.sleep(min(backoff, 5.0))

        # Process newly stored raw records & write lineage
        proc_stats = process_raw_records_for_job(
            db,
            organisation_id=job.organisation_id,
            provider=connection.provider,
            sync_job_id=job.id,
            connector=conn_impl,
        )
        log_job_event(
            db,
            organisation_id=job.organisation_id,
            sync_job_id=job.id,
            level="INFO",
            stage="PROCESS",
            message="Processed raw records into unified entities and lineage.",
            metadata=proc_stats,
        )

        # Update evidence-based ContextGraph
        graph_stats = build_graph_for_organisation(db, organisation_id=job.organisation_id)
        log_job_event(
            db,
            organisation_id=job.organisation_id,
            sync_job_id=job.id,
            level="INFO",
            stage="GRAPH",
            message="Updated evidence-based ContextGraph entities and edges.",
            metadata=graph_stats,
        )

        # Recompute Data Trust Score
        connection.sync_cursor = latest_cursor
        connection.last_synced_at = datetime.now(UTC)
        connection.last_error = None
        connection.status = "CONNECTED"
        db.flush()

        compute_trust_metrics(
            db,
            organisation_id=job.organisation_id,
            provider_connection_id=connection.id,
        )

        job.records_fetched = fetched
        job.records_inserted = inserted
        job.records_updated = updated
        job.records_skipped = skipped
        job.records_failed = failed
        job.status = "PARTIAL" if failed > 0 else "SUCCEEDED"
        job.completed_at = datetime.now(UTC)
        db.flush()
        return job

    except ConnectorAuthError as exc:
        job.status = "FAILED"
        job.error_summary = str(exc)
        job.completed_at = datetime.now(UTC)
        connection.status = "NEEDS_REAUTH"
        connection.last_error = str(exc)
        log_job_event(
            db,
            organisation_id=job.organisation_id,
            sync_job_id=job.id,
            level="ERROR",
            stage="FETCH",
            message=str(exc),
        )
        emit_notification(
            db,
            organisation_id=job.organisation_id,
            severity="CRITICAL",
            category="SYNC_FAILURE",
            title=f"{connection.provider.title()} authentication failed",
            message=str(exc),
            related_resource_type="provider_connection",
            related_resource_id=str(connection.id),
        )
        db.flush()
        return job

    except (ConnectorError, Exception) as exc:
        job.status = "FAILED"
        job.error_summary = str(exc)[:500]
        job.error_details = {"exception_type": type(exc).__name__}
        job.completed_at = datetime.now(UTC)
        connection.status = "ERROR"
        connection.last_error = job.error_summary
        logger.exception("Sync job failed", extra={"extra_fields": {"job_id": str(job.id)}})
        log_job_event(
            db,
            organisation_id=job.organisation_id,
            sync_job_id=job.id,
            level="ERROR",
            stage="FETCH",
            message=f"Job failed: {job.error_summary}",
        )
        emit_notification(
            db,
            organisation_id=job.organisation_id,
            severity="WARNING",
            category="SYNC_FAILURE",
            title=f"{connection.provider.title()} sync failed",
            message=job.error_summary,
            related_resource_type="sync_job",
            related_resource_id=str(job.id),
        )
        db.flush()
        return job
