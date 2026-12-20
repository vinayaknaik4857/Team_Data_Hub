"""Evidence-based ContextGraph builder (zero fabricated relationships)."""

import re
import uuid
from decimal import Decimal
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.graph.models import (
    GraphEntity,
    GraphRelationship,
    ProjectRepoMapping,
    ProviderUserMapping,
)
from app.ingestion.models import RawRecord
from app.processing.models import Project, Task

ISSUE_KEY_RE = re.compile(r"\b([A-Z][A-Z0-9]+-\d+)\b")


def _upsert_entity(
    db: Session,
    *,
    organisation_id: uuid.UUID,
    provider: str,
    entity_type: str,
    external_id: str,
    display_name: str,
    team_id: uuid.UUID | None = None,
    source_url: str | None = None,
    internal_table: str | None = None,
    internal_record_id: uuid.UUID | None = None,
    metadata: dict[str, Any] | None = None,
) -> GraphEntity:
    ent = db.execute(
        select(GraphEntity).where(
            GraphEntity.organisation_id == organisation_id,
            GraphEntity.provider == provider,
            GraphEntity.entity_type == entity_type,
            GraphEntity.external_id == external_id,
        )
    ).scalar_one_or_none()
    if ent is None:
        ent = GraphEntity(
            organisation_id=organisation_id,
            team_id=team_id,
            provider=provider,
            entity_type=entity_type,
            external_id=external_id,
            display_name=display_name[:300],
            source_url=source_url,
            internal_table=internal_table,
            internal_record_id=internal_record_id,
            metadata_json=metadata or {},
        )
        db.add(ent)
    else:
        ent.display_name = display_name[:300]
        ent.source_url = source_url or ent.source_url
        if team_id:
            ent.team_id = team_id
        if internal_table:
            ent.internal_table = internal_table
        if internal_record_id:
            ent.internal_record_id = internal_record_id
        if metadata:
            ent.metadata_json = metadata
    db.flush()
    return ent


def _upsert_edge(
    db: Session,
    *,
    organisation_id: uuid.UUID,
    source_entity_id: uuid.UUID,
    target_entity_id: uuid.UUID,
    relationship_type: str,
    evidence_type: str,
    evidence_ref: str,
    confidence_score: Decimal,
    raw_record_id: uuid.UUID | None = None,
) -> bool:
    existing = db.execute(
        select(GraphRelationship).where(
            GraphRelationship.organisation_id == organisation_id,
            GraphRelationship.source_entity_id == source_entity_id,
            GraphRelationship.target_entity_id == target_entity_id,
            GraphRelationship.relationship_type == relationship_type,
            GraphRelationship.evidence_type == evidence_type,
        )
    ).scalar_one_or_none()
    if existing is not None:
        return False
    db.add(
        GraphRelationship(
            organisation_id=organisation_id,
            source_entity_id=source_entity_id,
            target_entity_id=target_entity_id,
            relationship_type=relationship_type,
            evidence_type=evidence_type,
            evidence_ref=evidence_ref,
            confidence_score=confidence_score,
            raw_record_id=raw_record_id,
        )
    )
    db.flush()
    return True


def build_graph_for_organisation(db: Session, *, organisation_id: uuid.UUID) -> dict[str, int]:
    """Construct evidence-backed entities and relationships strictly inside `organisation_id`.

    Evidence rules:
    - Never fuzzy-match names across providers.
    - PR -> Jira Task (`IMPLEMENTS`) requires explicit issue key regex match on a real Jira task.
    - Slack Discussion -> Jira Task (`DISCUSSED_IN`) requires explicit issue key match in metadata.
    - Person -> Task/PR (`ASSIGNED_TO` / `CONTRIBUTED_TO`) requires verified user mappings.
    - Repo -> Project (`BELONGS_TO`) requires admin-configured `project_repo_mappings`.
    """
    entities_count = 0
    edges_created = 0

    # 1. Projects & Repos
    projects = list(
        db.execute(select(Project).where(Project.organisation_id == organisation_id))
        .scalars()
        .all()
    )
    project_entities: dict[uuid.UUID, GraphEntity] = {}
    for proj in projects:
        etype = "REPO" if proj.provider == "github" else "PROJECT"
        ent = _upsert_entity(
            db,
            organisation_id=organisation_id,
            provider=proj.provider,
            entity_type=etype,
            external_id=proj.external_id,
            display_name=proj.name,
            team_id=proj.team_id,
            source_url=proj.url,
            internal_table="projects",
            internal_record_id=proj.id,
            metadata={"key": proj.key, "status": proj.status},
        )
        project_entities[proj.id] = ent
        entities_count += 1

    # 2. Admin-configured project <-> repo mappings
    mappings = list(
        db.execute(
            select(ProjectRepoMapping).where(ProjectRepoMapping.organisation_id == organisation_id)
        )
        .scalars()
        .all()
    )
    for m in mappings:
        jira_ent = project_entities.get(m.jira_project_id)
        gh_ent = project_entities.get(m.github_project_id)
        if jira_ent and gh_ent:
            if _upsert_edge(
                db,
                organisation_id=organisation_id,
                source_entity_id=gh_ent.id,
                target_entity_id=jira_ent.id,
                relationship_type="BELONGS_TO",
                evidence_type="ADMIN_MAPPING",
                evidence_ref=f"project_repo_mapping:{m.id}",
                confidence_score=Decimal("1.00"),
            ):
                edges_created += 1

    # 3. Verified user mappings
    user_maps = list(
        db.execute(
            select(ProviderUserMapping).where(
                ProviderUserMapping.organisation_id == organisation_id
            )
        )
        .scalars()
        .all()
    )
    person_by_handle: dict[tuple[str, str], GraphEntity] = {}
    for um in user_maps:
        ent = _upsert_entity(
            db,
            organisation_id=organisation_id,
            provider="nexus",
            entity_type="PERSON",
            external_id=str(um.user_id),
            display_name=um.external_handle or str(um.user_id),
            internal_table="users",
            internal_record_id=um.user_id,
            metadata={"verified_by": um.verified_by},
        )
        if um.external_handle:
            person_by_handle[(um.provider, um.external_handle.lower())] = ent
        person_by_handle[(um.provider, um.external_user_id.lower())] = ent
        entities_count += 1

    # 4. Tasks / Issues / Pull Requests
    tasks = list(
        db.execute(select(Task).where(Task.organisation_id == organisation_id)).scalars().all()
    )
    task_by_issue_key: dict[str, GraphEntity] = {}
    pr_entities: list[tuple[Task, GraphEntity]] = []

    for task in tasks:
        etype = "PR" if task.task_type == "PR" else "ISSUE"
        ent = _upsert_entity(
            db,
            organisation_id=organisation_id,
            provider=task.provider,
            entity_type=etype,
            external_id=task.external_id,
            display_name=f"{task.issue_key}: {task.title}" if task.issue_key else task.title,
            team_id=task.team_id,
            source_url=task.source_url,
            internal_table="tasks",
            internal_record_id=task.id,
            metadata={
                "status": task.status,
                "priority": task.priority,
                "issue_key": task.issue_key,
            },
        )
        entities_count += 1
        if task.issue_key:
            task_by_issue_key[task.issue_key.upper()] = ent
        if task.task_type == "PR":
            pr_entities.append((task, ent))

        if task.project_id and task.project_id in project_entities:
            if _upsert_edge(
                db,
                organisation_id=organisation_id,
                source_entity_id=ent.id,
                target_entity_id=project_entities[task.project_id].id,
                relationship_type="BELONGS_TO",
                evidence_type="PROVIDER_PARENT",
                evidence_ref=f"project:{task.project_id}",
                confidence_score=Decimal("1.00"),
                raw_record_id=task.raw_record_id,
            ):
                edges_created += 1

        if task.external_assignee:
            person_ent = person_by_handle.get((task.provider, task.external_assignee.lower()))
            if person_ent:
                rel_type = "CONTRIBUTED_TO" if task.task_type == "PR" else "ASSIGNED_TO"
                if _upsert_edge(
                    db,
                    organisation_id=organisation_id,
                    source_entity_id=person_ent.id,
                    target_entity_id=ent.id,
                    relationship_type=rel_type,
                    evidence_type="VERIFIED_IDENTITY",
                    evidence_ref=f"{task.provider}:{task.external_assignee}",
                    confidence_score=Decimal("0.95"),
                    raw_record_id=task.raw_record_id,
                ):
                    edges_created += 1

    # 5. Evidence-based PR -> Jira Issue links (`IMPLEMENTS`)
    for pr_task, pr_ent in pr_entities:
        body_text = ""
        if pr_task.raw_record_id:
            raw = db.execute(
                select(RawRecord).where(RawRecord.id == pr_task.raw_record_id)
            ).scalar_one_or_none()
            if raw and isinstance(raw.payload, dict):
                body_text = str(raw.payload.get("body") or "")
        for key in set(ISSUE_KEY_RE.findall(f"{pr_task.title} {body_text}")):
            target = task_by_issue_key.get(key.upper())
            if target and target.id != pr_ent.id:
                if _upsert_edge(
                    db,
                    organisation_id=organisation_id,
                    source_entity_id=pr_ent.id,
                    target_entity_id=target.id,
                    relationship_type="IMPLEMENTS",
                    evidence_type="KEY_REGEX_PR",
                    evidence_ref=f"Matched issue key '{key}' in PR '{pr_task.external_id}'",
                    confidence_score=Decimal("0.90"),
                    raw_record_id=pr_task.raw_record_id,
                ):
                    edges_created += 1

    # 6. Evidence-based Slack message refs -> Jira Issue (`DISCUSSED_IN`)
    slack_raws = list(
        db.execute(
            select(RawRecord).where(
                RawRecord.organisation_id == organisation_id,
                RawRecord.record_type == "message",
                RawRecord.is_latest.is_(True),
            )
        )
        .scalars()
        .all()
    )
    for raw in slack_raws:
        refs = list((raw.payload or {}).get("referenced_issue_keys") or [])
        if not refs:
            continue
        channel_name = str((raw.payload or {}).get("channel_name") or "channel")
        disc_ent = _upsert_entity(
            db,
            organisation_id=organisation_id,
            provider="slack",
            entity_type="DISCUSSION",
            external_id=raw.external_record_id,
            display_name=f"#{channel_name} ({', '.join(refs[:2])})",
            internal_table="raw_records",
            internal_record_id=raw.id,
            metadata={"channel_name": channel_name, "referenced_issue_keys": refs},
        )
        entities_count += 1
        for key in refs:
            target = task_by_issue_key.get(str(key).upper())
            if target:
                if _upsert_edge(
                    db,
                    organisation_id=organisation_id,
                    source_entity_id=target.id,
                    target_entity_id=disc_ent.id,
                    relationship_type="DISCUSSED_IN",
                    evidence_type="KEY_REGEX_SLACK",
                    evidence_ref=f"Matched issue key '{key}' in #{channel_name}",
                    confidence_score=Decimal("0.85"),
                    raw_record_id=raw.id,
                ):
                    edges_created += 1

    return {"entities_processed": entities_count, "edges_created": edges_created}
