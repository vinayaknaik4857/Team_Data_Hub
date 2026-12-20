"""Celery task definitions executing sync jobs inside strict tenant RLS contexts."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import select

from app.core.database import get_session_factory, set_rls_context
from app.core.logging import get_logger
from app.ingestion.service import execute_sync_job
from app.integrations.models import ProviderConnection, SyncJob
from app.workers.celery_app import celery_app

logger = get_logger(__name__)


@celery_app.task(name="app.workers.tasks.run_sync_job_task", bind=True, max_retries=3)
def run_sync_job_task(self, job_id: str, organisation_id: str) -> dict[str, str]:
    """Execute one sync job strictly scoped to its owning organisation via RLS."""
    session = get_session_factory()()
    try:
        org_uuid = uuid.UUID(organisation_id)
        job_uuid = uuid.UUID(job_id)
        set_rls_context(session, organisation_id=org_uuid, is_platform_admin=False)

        job = session.execute(select(SyncJob).where(SyncJob.id == job_uuid)).scalar_one_or_none()
        if job is None:
            return {"status": "missing", "job_id": job_id}

        conn = session.execute(
            select(ProviderConnection).where(ProviderConnection.id == job.provider_connection_id)
        ).scalar_one_or_none()
        if conn is None:
            return {"status": "missing_connection", "job_id": job_id}

        result_job = execute_sync_job(session, job=job, connection=conn)
        session.commit()
        return {"status": result_job.status, "job_id": job_id}
    except Exception:
        session.rollback()
        logger.exception("run_sync_job_task failed", extra={"extra_fields": {"job_id": job_id}})
        raise
    finally:
        session.close()


@celery_app.task(name="app.workers.tasks.dispatch_due_syncs")
def dispatch_due_syncs(provider: str) -> int:
    """Create and dispatch scheduled sync jobs for active connections that are due."""
    session = get_session_factory()()
    dispatched = 0
    try:
        set_rls_context(session, organisation_id=None, is_platform_admin=True)
        now = datetime.now(UTC)
        conns = list(
            session.execute(
                select(ProviderConnection).where(
                    ProviderConnection.provider == provider,
                    ProviderConnection.status.in_(["CONNECTED", "ERROR"]),
                )
            )
            .scalars()
            .all()
        )
        for conn in conns:
            interval = timedelta(minutes=max(5, conn.sync_interval_minutes))
            if conn.last_synced_at is None or (now - conn.last_synced_at) >= interval:
                job = SyncJob(
                    organisation_id=conn.organisation_id,
                    provider_connection_id=conn.id,
                    trigger_type="SCHEDULED",
                    status="PENDING",
                )
                session.add(job)
                session.flush()
                run_sync_job_task.delay(str(job.id), str(conn.organisation_id))
                dispatched += 1
        session.commit()
        return dispatched
    except Exception:
        session.rollback()
        logger.exception("dispatch_due_syncs failed")
        return dispatched
    finally:
        session.close()
