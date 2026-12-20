"""Initial NEXUS schema: 24 tables, indexes, PostgreSQL RLS policies, and read-only AI views.

Revision ID: 0001_initial_schema
Revises:
Create Date: 2026-12-19
"""

from collections.abc import Sequence

from alembic import op
from app.core.models_registry import Base

revision: str = "0001_initial_schema"
down_revision: str | Sequence[str] | None = None
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# All tenant-scoped tables enforcing strict organisation_id Row-Level Security
TENANT_RLS_TABLES: tuple[str, ...] = (
    "organisation_memberships",
    "teams",
    "team_memberships",
    "provider_connections",
    "sync_jobs",
    "sync_job_events",
    "raw_records",
    "processed_records",
    "projects",
    "tasks",
    "activities",
    "graph_entities",
    "graph_relationships",
    "provider_user_mappings",
    "project_repo_mappings",
    "data_quality_metrics",
    "data_lineage",
    "notification_events",
    "ai_query_logs",
)


def upgrade() -> None:
    bind = op.get_bind()
    # Offline mode (--sql) cannot execute Base.metadata.create_all directly via inspector,
    # so use checkfirst=False when running offline DDL emission.
    is_offline = op.get_context().as_sql
    if is_offline:
        from sqlalchemy.schema import CreateIndex, CreateTable

        for table in Base.metadata.sorted_tables:
            op.execute(str(CreateTable(table).compile(dialect=bind.dialect)))
            for idx in table.indexes:
                op.execute(str(CreateIndex(idx).compile(dialect=bind.dialect)))
    else:
        Base.metadata.create_all(bind=bind, checkfirst=True)

    # --- 1. Row-Level Security Policies (Fail-Closed + Transaction-Local Settings) ---
    op.execute("ALTER TABLE organisations ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE organisations FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY rls_organisations_isolation ON organisations
        USING (
            current_setting('app.is_platform_admin', true) = 'true'
            OR (
                NULLIF(current_setting('app.current_org_id', true), '') IS NOT NULL
                AND id = NULLIF(current_setting('app.current_org_id', true), '')::uuid
            )
        )
        WITH CHECK (
            current_setting('app.is_platform_admin', true) = 'true'
        )
        """
    )

    for table in TENANT_RLS_TABLES:
        op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
        op.execute(
            f"""
            CREATE POLICY rls_{table}_tenant_isolation ON {table}
            USING (
                current_setting('app.is_platform_admin', true) = 'true'
                OR (
                    NULLIF(current_setting('app.current_org_id', true), '') IS NOT NULL
                    AND organisation_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid
                )
            )
            WITH CHECK (
                current_setting('app.is_platform_admin', true) = 'true'
                OR (
                    NULLIF(current_setting('app.current_org_id', true), '') IS NOT NULL
                    AND organisation_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid
                )
            )
            """
        )

    # Audit logs: tenant-scoped read (or platform admin), append-only insert, no update/delete
    op.execute("ALTER TABLE audit_logs ENABLE ROW LEVEL SECURITY")
    op.execute("ALTER TABLE audit_logs FORCE ROW LEVEL SECURITY")
    op.execute(
        """
        CREATE POLICY rls_audit_logs_read ON audit_logs
        FOR SELECT USING (
            current_setting('app.is_platform_admin', true) = 'true'
            OR (
                NULLIF(current_setting('app.current_org_id', true), '') IS NOT NULL
                AND organisation_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid
            )
        )
        """
    )
    op.execute(
        """
        CREATE POLICY rls_audit_logs_insert ON audit_logs
        FOR INSERT WITH CHECK (
            current_setting('app.is_platform_admin', true) = 'true'
            OR organisation_id IS NULL
            OR (
                NULLIF(current_setting('app.current_org_id', true), '') IS NOT NULL
                AND organisation_id = NULLIF(current_setting('app.current_org_id', true), '')::uuid
            )
        )
        """
    )

    # --- 2. Append-only protection & Role Grants ---
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nexus_app') THEN
                REVOKE UPDATE, DELETE ON TABLE audit_logs FROM nexus_app;
                REVOKE UPDATE, DELETE ON TABLE raw_records FROM nexus_app;
                -- Allow flipping is_latest pointer only; payload and metadata remain immutable
                GRANT UPDATE (is_latest) ON TABLE raw_records TO nexus_app;
            END IF;
        END $$
        """
    )

    # --- 3. Approved Read-Only Analytical Views (security_invoker preserves RLS!) ---
    op.execute(
        """
        CREATE OR REPLACE VIEW ai_v_project_unresolved_issues
        WITH (security_invoker = true) AS
        SELECT
            p.organisation_id,
            p.id AS project_id,
            p.key AS project_key,
            p.name AS project_name,
            p.provider,
            t.id AS team_id,
            t.name AS team_name,
            COUNT(tk.id) FILTER (WHERE tk.status IN ('OPEN', 'IN_PROGRESS', 'IN_REVIEW')) AS unresolved_count,
            COUNT(tk.id) FILTER (WHERE tk.status IN ('OPEN', 'IN_PROGRESS', 'IN_REVIEW') AND tk.priority IN ('HIGH', 'CRITICAL')) AS high_priority_unresolved,
            COUNT(tk.id) FILTER (WHERE tk.status IN ('DONE', 'CLOSED')) AS resolved_count,
            MAX(tk.source_updated_at) AS latest_source_updated_at
        FROM projects p
        LEFT JOIN teams t ON t.id = p.team_id
        LEFT JOIN tasks tk ON tk.project_id = p.id
        GROUP BY p.organisation_id, p.id, p.key, p.name, p.provider, t.id, t.name
        """
    )

    op.execute(
        """
        CREATE OR REPLACE VIEW ai_v_team_activity_monthly
        WITH (security_invoker = true) AS
        SELECT
            t.organisation_id,
            t.id AS team_id,
            t.name AS team_name,
            date_trunc('month', a.occurred_at) AS activity_month,
            COUNT(a.id) AS total_activities,
            COUNT(a.id) FILTER (WHERE a.activity_type = 'COMMIT') AS commits,
            COUNT(a.id) FILTER (WHERE a.activity_type IN ('PR_OPENED', 'PR_MERGED')) AS pull_requests,
            COUNT(a.id) FILTER (WHERE a.activity_type = 'ISSUE_UPDATED') AS issue_updates,
            COUNT(a.id) FILTER (WHERE a.activity_type = 'MESSAGE_REF') AS discussion_refs,
            COUNT(DISTINCT COALESCE(a.actor_user_id::text, a.external_actor)) AS active_contributors,
            MAX(a.occurred_at) AS latest_activity_at
        FROM teams t
        LEFT JOIN activities a ON a.team_id = t.id
        GROUP BY t.organisation_id, t.id, t.name, date_trunc('month', a.occurred_at)
        """
    )

    op.execute(
        """
        CREATE OR REPLACE VIEW ai_v_task_pr_links
        WITH (security_invoker = true) AS
        SELECT
            tk.organisation_id,
            tk.id AS task_id,
            tk.issue_key,
            tk.title AS task_title,
            tk.status AS task_status,
            tk.priority AS task_priority,
            pr.display_name AS pr_title,
            pr.source_url AS pr_url,
            rel.evidence_type,
            rel.confidence_score,
            rel.created_at AS linked_at
        FROM tasks tk
        JOIN graph_entities task_ent
          ON task_ent.organisation_id = tk.organisation_id
         AND task_ent.internal_table = 'tasks'
         AND task_ent.internal_record_id = tk.id
        JOIN graph_relationships rel
          ON rel.organisation_id = tk.organisation_id
         AND rel.target_entity_id = task_ent.id
         AND rel.relationship_type = 'IMPLEMENTS'
        JOIN graph_entities pr
          ON pr.id = rel.source_entity_id
         AND pr.entity_type = 'PR'
        """
    )

    op.execute(
        """
        CREATE OR REPLACE VIEW ai_v_provider_sync_health
        WITH (security_invoker = true) AS
        SELECT
            pc.organisation_id,
            pc.id AS provider_connection_id,
            pc.provider,
            pc.display_name,
            pc.status,
            pc.sync_interval_minutes,
            pc.last_synced_at,
            ROUND(EXTRACT(EPOCH FROM (now() - pc.last_synced_at)) / 60.0, 1) AS minutes_since_last_sync,
            pc.last_error,
            sj.status AS last_job_status,
            sj.records_fetched AS last_records_fetched,
            sj.records_failed AS last_records_failed,
            dq.trust_score AS latest_trust_score
        FROM provider_connections pc
        LEFT JOIN LATERAL (
            SELECT j.status, j.records_fetched, j.records_failed
            FROM sync_jobs j
            WHERE j.provider_connection_id = pc.id
            ORDER BY j.started_at DESC NULLS LAST
            LIMIT 1
        ) sj ON true
        LEFT JOIN LATERAL (
            SELECT m.trust_score
            FROM data_quality_metrics m
            WHERE m.provider_connection_id = pc.id
            ORDER BY m.measured_at DESC
            LIMIT 1
        ) dq ON true
        """
    )

    # Grant read-only SELECT strictly on approved AI views to nexus_ai_ro
    op.execute(
        """
        DO $$
        BEGIN
            IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nexus_ai_ro') THEN
                GRANT SELECT ON
                    ai_v_project_unresolved_issues,
                    ai_v_team_activity_monthly,
                    ai_v_task_pr_links,
                    ai_v_provider_sync_health
                TO nexus_ai_ro;
            END IF;
        END $$
        """
    )


def downgrade() -> None:
    op.execute("DROP VIEW IF EXISTS ai_v_provider_sync_health")
    op.execute("DROP VIEW IF EXISTS ai_v_task_pr_links")
    op.execute("DROP VIEW IF EXISTS ai_v_team_activity_monthly")
    op.execute("DROP VIEW IF EXISTS ai_v_project_unresolved_issues")

    for table in reversed(Base.metadata.sorted_tables):
        op.execute(f"DROP TABLE IF EXISTS {table.name} CASCADE")
