"""Idempotent development & evaluation seed script for NEXUS.

Populates two completely isolated organisations:
- Organisation A (Acme Platform): Engineering, Marketing, Operations
- Organisation B (Nova Labs): Development, Research, Support

Run strictly in development/evaluation environments (NEVER in production!).
Usage:
    cd backend
    python -m scripts.seed_dev
"""

import uuid
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from app.audit.service import emit_notification, record_audit_event
from app.auth.models import User
from app.core.config import get_settings
from app.core.crypto import canonical_payload_hash
from app.core.database import get_session_factory, set_rls_context
from app.graph.models import ProjectRepoMapping, ProviderUserMapping
from app.graph.service import build_graph_for_organisation
from app.ingestion.models import RawRecord
from app.integrations.models import ProviderConnection, SyncJob
from app.organisations.models import Organisation, OrganisationMembership, Team, TeamMembership
from app.processing.models import Activity, ProcessedRecord, Project, Task
from app.quality.models import DataLineage, DataQualityMetric
from sqlalchemy import select


def _get_or_create_org(db, slug: str, name: str) -> Organisation:
    org = db.execute(select(Organisation).where(Organisation.slug == slug)).scalar_one_or_none()
    if org is None:
        org = Organisation(
            name=name,
            slug=slug,
            status="ACTIVE",
            settings_json={
                "default_github_interval_minutes": 15,
                "default_jira_interval_minutes": 15,
                "default_slack_interval_minutes": 30,
                "quality_alert_threshold": 70,
                "raw_retention_days": 180,
            },
        )
        db.add(org)
        db.flush()
    return org


def _get_or_create_user(
    db, email: str, full_name: str, *, is_platform_admin: bool = False
) -> User:
    user = db.execute(select(User).where(User.email == email)).scalar_one_or_none()
    if user is None:
        user = User(
            email=email,
            full_name=full_name,
            auth_provider="google",
            auth_subject=f"seed-{email}",
            is_platform_admin=is_platform_admin,
        )
        db.add(user)
        db.flush()
    return user


def _ensure_membership(db, org_id: uuid.UUID, user_id: uuid.UUID, role: str) -> None:
    existing = db.execute(
        select(OrganisationMembership).where(
            OrganisationMembership.organisation_id == org_id,
            OrganisationMembership.user_id == user_id,
        )
    ).scalar_one_or_none()
    if existing is None:
        db.add(
            OrganisationMembership(
                organisation_id=org_id,
                user_id=user_id,
                role=role,
                status="ACTIVE",
            )
        )
        db.flush()


def _ensure_team(db, org_id: uuid.UUID, slug: str, name: str, description: str) -> Team:
    team = db.execute(
        select(Team).where(Team.organisation_id == org_id, Team.slug == slug)
    ).scalar_one_or_none()
    if team is None:
        team = Team(organisation_id=org_id, slug=slug, name=name, description=description)
        db.add(team)
        db.flush()
    return team


def _ensure_team_member(
    db, org_id: uuid.UUID, team_id: uuid.UUID, user_id: uuid.UUID, team_role: str = "MEMBER"
) -> None:
    existing = db.execute(
        select(TeamMembership).where(
            TeamMembership.team_id == team_id, TeamMembership.user_id == user_id
        )
    ).scalar_one_or_none()
    if existing is None:
        db.add(
            TeamMembership(
                organisation_id=org_id,
                team_id=team_id,
                user_id=user_id,
                team_role=team_role,
            )
        )
        db.flush()


def seed() -> None:
    settings = get_settings()
    if settings.is_production:
        raise RuntimeError("Refusing to run dev seed script in production environment.")

    session = get_session_factory()()
    now = datetime.now(UTC)
    try:
        set_rls_context(session, organisation_id=None, is_platform_admin=True)

        # --- Organisations ---
        org_a = _get_or_create_org(session, "acme-platform", "Acme Platform (Org A)")
        org_b = _get_or_create_org(session, "nova-labs", "Nova Labs (Org B)")

        # --- Users ---
        platform_admin = _get_or_create_user(
            session, "platform.admin@nexus.local", "Priya Platform Admin", is_platform_admin=True
        )
        alex = _get_or_create_user(session, "alex@acme.local", "Alex Chen")
        maya = _get_or_create_user(session, "maya@acme.local", "Maya Patel")
        sam = _get_or_create_user(session, "sam@acme.local", "Sam Rivera")
        nova_admin = _get_or_create_user(session, "admin@nova.local", "Jordan Nova")
        nova_dev = _get_or_create_user(session, "dev@nova.local", "Taylor Kim")

        _ensure_membership(session, org_a.id, platform_admin.id, "ADMIN")
        _ensure_membership(session, org_a.id, alex.id, "ADMIN")
        _ensure_membership(session, org_a.id, maya.id, "MANAGER")
        _ensure_membership(session, org_a.id, sam.id, "MEMBER")

        _ensure_membership(session, org_b.id, nova_admin.id, "ADMIN")
        _ensure_membership(session, org_b.id, nova_dev.id, "MEMBER")

        # --- Teams ---
        eng_a = _ensure_team(session, org_a.id, "engineering", "Engineering Team", "Core platform")
        mkt_a = _ensure_team(session, org_a.id, "marketing", "Marketing Team", "Growth & launch")
        ops_a = _ensure_team(session, org_a.id, "operations", "Operations Team", "Cloud SRE")

        _ensure_team_member(session, org_a.id, eng_a.id, alex.id, "LEAD")
        _ensure_team_member(session, org_a.id, eng_a.id, maya.id, "LEAD")
        _ensure_team_member(session, org_a.id, eng_a.id, sam.id, "MEMBER")
        _ensure_team_member(session, org_a.id, ops_a.id, sam.id, "MEMBER")  # Multi-team user!
        _ensure_team_member(session, org_a.id, mkt_a.id, maya.id, "MEMBER")

        dev_b = _ensure_team(session, org_b.id, "development", "Development Team", "Product eng")
        _ensure_team(session, org_b.id, "research", "Research Team", "Applied R&D")
        _ensure_team(session, org_b.id, "support", "Support Team", "Customer ops")
        _ensure_team_member(session, org_b.id, dev_b.id, nova_admin.id, "LEAD")
        _ensure_team_member(session, org_b.id, dev_b.id, nova_dev.id, "MEMBER")

        # --- Org A Provider Connections ---
        existing_conn = session.execute(
            select(ProviderConnection).where(ProviderConnection.organisation_id == org_a.id)
        ).scalars().first()
        if existing_conn is not None:
            session.commit()
            print("Seed data already present; skipping duplicate creation.")
            return

        gh_conn = ProviderConnection(
            organisation_id=org_a.id,
            provider="github",
            external_workspace_id="acme-org",
            display_name="Acme GitHub",
            status="CONNECTED",
            granted_scopes=["read:user", "user:email", "repo"],
            sync_interval_minutes=15,
            last_synced_at=now - timedelta(minutes=8),
        )
        jira_conn = ProviderConnection(
            organisation_id=org_a.id,
            provider="jira",
            external_workspace_id="acme-jira-cloud",
            display_name="Acme Jira Cloud",
            status="CONNECTED",
            granted_scopes=["read:jira-user", "read:jira-work"],
            sync_interval_minutes=15,
            last_synced_at=now - timedelta(minutes=11),
        )
        slack_conn = ProviderConnection(
            organisation_id=org_a.id,
            provider="slack",
            external_workspace_id="T_ACME_01",
            display_name="Acme Slack (#eng)",
            status="CONNECTED",
            granted_scopes=["users:read", "channels:read", "channels:history"],
            sync_interval_minutes=30,
            last_synced_at=now - timedelta(minutes=75),  # Intentionally slightly stale for demo!
        )
        session.add_all([gh_conn, jira_conn, slack_conn])
        session.flush()

        # Sync jobs
        gh_job = SyncJob(
            organisation_id=org_a.id,
            provider_connection_id=gh_conn.id,
            trigger_type="SCHEDULED",
            status="SUCCEEDED",
            started_at=now - timedelta(minutes=9),
            completed_at=now - timedelta(minutes=8),
            records_fetched=12,
            records_inserted=12,
        )
        jira_job = SyncJob(
            organisation_id=org_a.id,
            provider_connection_id=jira_conn.id,
            trigger_type="SCHEDULED",
            status="SUCCEEDED",
            started_at=now - timedelta(minutes=12),
            completed_at=now - timedelta(minutes=11),
            records_fetched=8,
            records_inserted=8,
        )
        slack_job = SyncJob(
            organisation_id=org_a.id,
            provider_connection_id=slack_conn.id,
            trigger_type="SCHEDULED",
            status="PARTIAL",
            started_at=now - timedelta(minutes=76),
            completed_at=now - timedelta(minutes=75),
            records_fetched=5,
            records_inserted=4,
            records_failed=1,
            retry_count=2,
            error_summary="Slack HTTP 429 rate limited on channel C_OPS_ARCHIVE",
        )
        session.add_all([gh_job, jira_job, slack_job])
        session.flush()

        # Projects
        jira_proj = Project(
            organisation_id=org_a.id,
            team_id=eng_a.id,
            provider="jira",
            external_id="10001",
            key="PROJ",
            name="Core Platform",
            status="ACTIVE",
            last_activity_at=now - timedelta(minutes=11),
        )
        gh_repo = Project(
            organisation_id=org_a.id,
            team_id=eng_a.id,
            provider="github",
            external_id="20001",
            key="acme-org/nexus-api",
            name="nexus-api",
            url="https://github.com/acme-org/nexus-api",
            status="ACTIVE",
            last_activity_at=now - timedelta(minutes=8),
        )
        session.add_all([jira_proj, gh_repo])
        session.flush()

        session.add(
            ProjectRepoMapping(
                organisation_id=org_a.id,
                jira_project_id=jira_proj.id,
                github_project_id=gh_repo.id,
                slack_channel_ref="#engineering",
                created_by_user_id=alex.id,
            )
        )
        session.add(
            ProviderUserMapping(
                organisation_id=org_a.id,
                user_id=alex.id,
                provider="github",
                external_user_id="gh-alex",
                external_handle="alexchen",
                verified_by="ADMIN_CONFIRMED",
            )
        )
        session.flush()

        # Raw + Processed + Tasks + Lineage
        jira_payload = {
            "key": "PROJ-102",
            "fields": {
                "summary": "Enforce PostgreSQL RLS on analytics views",
                "status": {"name": "In Review", "statusCategory": {"key": "indeterminate"}},
                "priority": {"name": "High"},
                "assignee": {"displayName": "Alex Chen"},
                "updated": now.isoformat(),
            },
        }
        raw_jira = RawRecord(
            organisation_id=org_a.id,
            provider_connection_id=jira_conn.id,
            sync_job_id=jira_job.id,
            external_record_id="PROJ-102",
            record_type="issue",
            payload=jira_payload,
            payload_hash=canonical_payload_hash(jira_payload),
            source_updated_at=now - timedelta(minutes=11),
        )
        pr_payload = {
            "number": 42,
            "title": "PROJ-102: Add security_invoker to AI analytical views",
            "body": "Implements Jira PROJ-102 with transaction-local RLS checks.",
            "state": "open",
            "user": {"login": "alexchen"},
            "html_url": "https://github.com/acme-org/nexus-api/pull/42",
        }
        raw_pr = RawRecord(
            organisation_id=org_a.id,
            provider_connection_id=gh_conn.id,
            sync_job_id=gh_job.id,
            external_record_id="acme-org/nexus-api#pr#42",
            record_type="pr",
            payload=pr_payload,
            payload_hash=canonical_payload_hash(pr_payload),
            source_updated_at=now - timedelta(minutes=8),
        )
        slack_payload = {
            "channel_id": "C_ENG",
            "channel_name": "engineering",
            "ts": str(now.timestamp()),
            "referenced_issue_keys": ["PROJ-102"],
            "reply_count": 4,
            "text_length": 148,
        }
        raw_slack = RawRecord(
            organisation_id=org_a.id,
            provider_connection_id=slack_conn.id,
            sync_job_id=slack_job.id,
            external_record_id=f"C_ENG:{now.timestamp()}",
            record_type="message",
            payload=slack_payload,
            payload_hash=canonical_payload_hash(slack_payload),
            source_updated_at=now - timedelta(minutes=75),
        )
        session.add_all([raw_jira, raw_pr, raw_slack])
        session.flush()

        task_jira = Task(
            organisation_id=org_a.id,
            project_id=jira_proj.id,
            team_id=eng_a.id,
            provider="jira",
            external_id="PROJ-102",
            issue_key="PROJ-102",
            title="Enforce PostgreSQL RLS on analytics views",
            task_type="TASK",
            status="IN_REVIEW",
            priority="HIGH",
            assignee_user_id=alex.id,
            external_assignee="Alex Chen",
            source_url="https://acme.atlassian.net/browse/PROJ-102",
            source_updated_at=now - timedelta(minutes=11),
            raw_record_id=raw_jira.id,
        )
        task_pr = Task(
            organisation_id=org_a.id,
            project_id=gh_repo.id,
            team_id=eng_a.id,
            provider="github",
            external_id="acme-org/nexus-api#pr#42",
            title="PROJ-102: Add security_invoker to AI analytical views",
            task_type="PR",
            status="IN_REVIEW",
            priority="HIGH",
            assignee_user_id=alex.id,
            external_assignee="alexchen",
            source_url="https://github.com/acme-org/nexus-api/pull/42",
            source_updated_at=now - timedelta(minutes=8),
            raw_record_id=raw_pr.id,
        )
        session.add_all([task_jira, task_pr])
        session.flush()

        proc_jira = ProcessedRecord(
            organisation_id=org_a.id,
            raw_record_id=raw_jira.id,
            provider="jira",
            record_type="issue",
            external_record_id="PROJ-102",
            entity_kind="task",
            normalised_data={"issue_key": "PROJ-102", "status": "IN_REVIEW", "priority": "HIGH"},
            validation_status="VALID",
        )
        proc_pr = ProcessedRecord(
            organisation_id=org_a.id,
            raw_record_id=raw_pr.id,
            provider="github",
            record_type="pr",
            external_record_id="acme-org/nexus-api#pr#42",
            entity_kind="pr",
            normalised_data={"title": task_pr.title, "referenced_issue_keys": ["PROJ-102"]},
            validation_status="VALID",
        )
        session.add_all([proc_jira, proc_pr])
        session.flush()

        session.add_all(
            [
                DataLineage(
                    organisation_id=org_a.id,
                    provider="jira",
                    external_record_id="PROJ-102",
                    raw_record_id=raw_jira.id,
                    sync_job_id=jira_job.id,
                    processed_record_id=proc_jira.id,
                    processing_version="1.0.0",
                    target_table="tasks",
                    target_record_id=task_jira.id,
                ),
                DataLineage(
                    organisation_id=org_a.id,
                    provider="github",
                    external_record_id="acme-org/nexus-api#pr#42",
                    raw_record_id=raw_pr.id,
                    sync_job_id=gh_job.id,
                    processed_record_id=proc_pr.id,
                    processing_version="1.0.0",
                    target_table="tasks",
                    target_record_id=task_pr.id,
                ),
                Activity(
                    organisation_id=org_a.id,
                    team_id=eng_a.id,
                    project_id=gh_repo.id,
                    task_id=task_pr.id,
                    provider="github",
                    activity_type="PR_OPENED",
                    actor_user_id=alex.id,
                    external_actor="alexchen",
                    title="Opened PR #42 for PROJ-102",
                    external_ref="acme-org/nexus-api#pr#42",
                    source_url=task_pr.source_url,
                    occurred_at=now - timedelta(minutes=8),
                    raw_record_id=raw_pr.id,
                ),
                Activity(
                    organisation_id=org_a.id,
                    team_id=eng_a.id,
                    project_id=jira_proj.id,
                    task_id=task_jira.id,
                    provider="jira",
                    activity_type="ISSUE_UPDATED",
                    actor_user_id=alex.id,
                    external_actor="Alex Chen",
                    title="PROJ-102 moved to In Review",
                    external_ref="PROJ-102@review",
                    occurred_at=now - timedelta(minutes=11),
                    raw_record_id=raw_jira.id,
                ),
                Activity(
                    organisation_id=org_a.id,
                    team_id=eng_a.id,
                    provider="slack",
                    activity_type="MESSAGE_REF",
                    external_actor="U_ALEX",
                    title="Discussion in #engineering",
                    summary="Referenced PROJ-102",
                    external_ref=raw_slack.external_record_id,
                    occurred_at=now - timedelta(minutes=75),
                    raw_record_id=raw_slack.id,
                ),
            ]
        )
        session.flush()

        # Build evidence-based ContextGraph for Org A
        build_graph_for_organisation(session, organisation_id=org_a.id)

        # Quality metrics snapshots
        session.add_all(
            [
                DataQualityMetric(
                    organisation_id=org_a.id,
                    provider_connection_id=gh_conn.id,
                    freshness_score=Decimal("100.00"),
                    completeness_score=Decimal("100.00"),
                    validity_score=Decimal("100.00"),
                    uniqueness_score=Decimal("100.00"),
                    trust_score=Decimal("100.00"),
                    sample_size=12,
                    issues_json={"status": "HEALTHY", "explanations": []},
                ),
                DataQualityMetric(
                    organisation_id=org_a.id,
                    provider_connection_id=jira_conn.id,
                    freshness_score=Decimal("100.00"),
                    completeness_score=Decimal("95.00"),
                    validity_score=Decimal("100.00"),
                    uniqueness_score=Decimal("100.00"),
                    trust_score=Decimal("98.75"),
                    sample_size=8,
                    issues_json={"status": "HEALTHY", "explanations": []},
                ),
                DataQualityMetric(
                    organisation_id=org_a.id,
                    provider_connection_id=slack_conn.id,
                    freshness_score=Decimal("50.00"),
                    completeness_score=Decimal("90.00"),
                    validity_score=Decimal("100.00"),
                    uniqueness_score=Decimal("100.00"),
                    trust_score=Decimal("82.50"),
                    sample_size=5,
                    issues_json={
                        "status": "DEGRADED",
                        "lag_minutes": 75.0,
                        "explanations": ["Data freshness is stale (75.0m since last sync)."],
                    },
                ),
            ]
        )

        emit_notification(
            session,
            organisation_id=org_a.id,
            severity="WARNING",
            category="SYNC_FAILURE",
            title="Slack sync completed with partial failures",
            message="HTTP 429 rate limited on 1 channel; automatic retry scheduled.",
            related_resource_type="sync_job",
            related_resource_id=str(slack_job.id),
        )
        record_audit_event(
            session,
            organisation_id=org_a.id,
            actor_user_id=platform_admin.id,
            action="seed.initialized",
            resource_type="organisation",
            resource_id=str(org_a.id),
            details={"note": "Evaluation seed data created"},
        )

        session.commit()
        print(f"Seed complete: Org A ({org_a.id}) & Org B ({org_b.id}) ready.")
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


if __name__ == "__main__":
    seed()
