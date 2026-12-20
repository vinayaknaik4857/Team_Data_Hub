"""Independent data processing & normalisation engine with lineage recording."""

import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ingestion.models import RawRecord
from app.integrations.base import BaseConnector
from app.integrations.registry import get_connector
from app.processing.models import Activity, ProcessedRecord, Project, Task
from app.quality.models import DataLineage

PROCESSING_VERSION = "1.0.0"


def _upsert_project(
    db: Session,
    *,
    organisation_id: uuid.UUID,
    provider: str,
    external_id: str,
    data: dict[str, Any],
) -> Project:
    proj = db.execute(
        select(Project).where(
            Project.organisation_id == organisation_id,
            Project.provider == provider,
            Project.external_id == external_id,
        )
    ).scalar_one_or_none()
    if proj is None:
        proj = Project(
            organisation_id=organisation_id,
            provider=provider,
            external_id=external_id,
            key=data.get("key"),
            name=str(data.get("name") or external_id)[:255],
            description=data.get("description"),
            url=data.get("url"),
            status=str(data.get("status") or "ACTIVE"),
            last_activity_at=data.get("last_activity_at"),
        )
        db.add(proj)
    else:
        proj.name = str(data.get("name") or proj.name)[:255]
        proj.description = data.get("description") or proj.description
        proj.url = data.get("url") or proj.url
        proj.status = str(data.get("status") or proj.status)
        if data.get("last_activity_at"):
            proj.last_activity_at = data["last_activity_at"]
    db.flush()
    return proj


def _upsert_task(
    db: Session,
    *,
    organisation_id: uuid.UUID,
    provider: str,
    external_id: str,
    raw_record_id: uuid.UUID,
    data: dict[str, Any],
) -> Task:
    project_id: uuid.UUID | None = None
    proj_ext = data.get("project_external_id")
    repo_full = data.get("repo_full_name")
    if proj_ext:
        p = db.execute(
            select(Project).where(
                Project.organisation_id == organisation_id,
                Project.provider == provider,
                Project.external_id == str(proj_ext),
            )
        ).scalar_one_or_none()
        project_id = p.id if p else None
    elif repo_full:
        p = db.execute(
            select(Project).where(
                Project.organisation_id == organisation_id,
                Project.provider == provider,
                Project.key == str(repo_full),
            )
        ).scalar_one_or_none()
        project_id = p.id if p else None

    task = db.execute(
        select(Task).where(
            Task.organisation_id == organisation_id,
            Task.provider == provider,
            Task.external_id == external_id,
        )
    ).scalar_one_or_none()

    if task is None:
        task = Task(
            organisation_id=organisation_id,
            project_id=project_id,
            provider=provider,
            external_id=external_id,
            issue_key=data.get("issue_key"),
            title=str(data.get("title") or external_id)[:500],
            task_type=str(data.get("task_type") or "ISSUE"),
            status=str(data.get("status") or "OPEN"),
            priority=str(data.get("priority") or "MEDIUM"),
            external_assignee=data.get("external_assignee"),
            source_url=data.get("source_url"),
            source_created_at=data.get("source_created_at"),
            source_updated_at=data.get("source_updated_at"),
            resolved_at=data.get("resolved_at"),
            raw_record_id=raw_record_id,
        )
        db.add(task)
    else:
        task.title = str(data.get("title") or task.title)[:500]
        task.status = str(data.get("status") or task.status)
        task.priority = str(data.get("priority") or task.priority)
        task.external_assignee = data.get("external_assignee") or task.external_assignee
        task.source_updated_at = data.get("source_updated_at") or task.source_updated_at
        task.resolved_at = data.get("resolved_at") or task.resolved_at
        task.raw_record_id = raw_record_id
        if project_id:
            task.project_id = project_id
    db.flush()
    return task


def _upsert_activity(
    db: Session,
    *,
    organisation_id: uuid.UUID,
    provider: str,
    raw_record_id: uuid.UUID,
    data: dict[str, Any],
) -> Activity:
    ext_ref = str(data.get("external_ref") or raw_record_id)
    act_type = str(data.get("activity_type") or "EVENT")
    existing = db.execute(
        select(Activity).where(
            Activity.organisation_id == organisation_id,
            Activity.provider == provider,
            Activity.external_ref == ext_ref,
            Activity.activity_type == act_type,
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    act = Activity(
        organisation_id=organisation_id,
        provider=provider,
        activity_type=act_type,
        external_actor=data.get("external_actor"),
        title=str(data.get("title") or ext_ref)[:500],
        summary=data.get("summary"),
        external_ref=ext_ref,
        source_url=data.get("source_url"),
        occurred_at=data.get("occurred_at") or datetime.now(UTC),
        raw_record_id=raw_record_id,
    )
    db.add(act)
    db.flush()
    return act


def process_raw_records_for_job(
    db: Session,
    *,
    organisation_id: uuid.UUID,
    provider: str,
    sync_job_id: uuid.UUID,
    connector: BaseConnector | None = None,
    processing_version: str = PROCESSING_VERSION,
) -> dict[str, int]:
    """Process all latest raw records collected by `sync_job_id` into unified tables & lineage."""
    conn_impl = connector or get_connector(provider)
    raw_rows = list(
        db.execute(
            select(RawRecord).where(
                RawRecord.organisation_id == organisation_id,
                RawRecord.sync_job_id == sync_job_id,
                RawRecord.is_latest.is_(True),
            )
        )
        .scalars()
        .all()
    )

    stats = {"processed": 0, "projects": 0, "tasks": 0, "activities": 0, "invalid": 0}
    for raw in raw_rows:
        val = conn_impl.validate_response(raw.record_type, raw.payload)
        entities = (
            conn_impl.normalise(raw.record_type, raw.payload)
            if val.valid or val.status == "PARTIAL"
            else []
        )
        if val.status == "INVALID":
            stats["invalid"] += 1

        primary_data = entities[0].data if entities else {}
        primary_kind = entities[0].entity_kind if entities else raw.record_type
        serialisable_data = {
            k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in primary_data.items()
        }

        proc = db.execute(
            select(ProcessedRecord).where(
                ProcessedRecord.organisation_id == organisation_id,
                ProcessedRecord.provider == provider,
                ProcessedRecord.record_type == raw.record_type,
                ProcessedRecord.external_record_id == raw.external_record_id,
                ProcessedRecord.processing_version == processing_version,
            )
        ).scalar_one_or_none()
        if proc is None:
            proc = ProcessedRecord(
                organisation_id=organisation_id,
                raw_record_id=raw.id,
                provider=provider,
                record_type=raw.record_type,
                external_record_id=raw.external_record_id,
                entity_kind=primary_kind,
                normalised_data=serialisable_data,
                validation_status=val.status,
                validation_errors=val.errors,
                processing_version=processing_version,
            )
            db.add(proc)
        else:
            proc.raw_record_id = raw.id
            proc.normalised_data = serialisable_data
            proc.validation_status = val.status
            proc.validation_errors = val.errors
            proc.processed_at = datetime.now(UTC)
        db.flush()
        stats["processed"] += 1

        target_table: str | None = None
        target_id: uuid.UUID | None = None
        for ent in entities:
            if ent.entity_kind == "project":
                p = _upsert_project(
                    db,
                    organisation_id=organisation_id,
                    provider=provider,
                    external_id=ent.external_record_id,
                    data=ent.data,
                )
                target_table, target_id = "projects", p.id
                stats["projects"] += 1
            elif ent.entity_kind in {"task", "issue", "pr"}:
                t = _upsert_task(
                    db,
                    organisation_id=organisation_id,
                    provider=provider,
                    external_id=ent.external_record_id,
                    raw_record_id=raw.id,
                    data=ent.data,
                )
                target_table, target_id = "tasks", t.id
                stats["tasks"] += 1
            elif ent.entity_kind == "activity":
                a = _upsert_activity(
                    db,
                    organisation_id=organisation_id,
                    provider=provider,
                    raw_record_id=raw.id,
                    data=ent.data,
                )
                if target_table is None:
                    target_table, target_id = "activities", a.id
                stats["activities"] += 1

        db.add(
            DataLineage(
                organisation_id=organisation_id,
                provider=provider,
                external_record_id=raw.external_record_id,
                raw_record_id=raw.id,
                sync_job_id=sync_job_id,
                processed_record_id=proc.id,
                processing_version=processing_version,
                target_table=target_table,
                target_record_id=target_id,
            )
        )
        db.flush()

    return stats
