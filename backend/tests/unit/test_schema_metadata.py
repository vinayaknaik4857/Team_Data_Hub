"""Phase 1 tests verifying SQLAlchemy metadata integrity & PostgreSQL DDL compilation."""

import pytest
from app.core.models_registry import Base
from sqlalchemy.dialects import postgresql
from sqlalchemy.schema import CreateTable

EXPECTED_TABLES = {
    "organisations",
    "users",
    "organisation_memberships",
    "teams",
    "team_memberships",
    "user_sessions",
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
    "audit_logs",
    "notification_events",
    "ai_query_logs",
    "security_test_runs",
}

TENANT_TABLES_REQUIRING_ORG_ID = {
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
    "audit_logs",
    "notification_events",
    "ai_query_logs",
}


@pytest.mark.unit
def test_all_expected_tables_registered() -> None:
    actual = set(Base.metadata.tables.keys())
    assert EXPECTED_TABLES.issubset(actual), f"Missing tables: {EXPECTED_TABLES - actual}"


@pytest.mark.unit
def test_all_tenant_tables_have_organisation_id_column() -> None:
    for table_name in TENANT_TABLES_REQUIRING_ORG_ID:
        table = Base.metadata.tables[table_name]
        assert "organisation_id" in table.c, f"{table_name} missing organisation_id column"


@pytest.mark.unit
def test_all_tables_compile_under_postgresql_dialect() -> None:
    dialect = postgresql.dialect()
    for table in Base.metadata.sorted_tables:
        ddl = str(CreateTable(table).compile(dialect=dialect))
        assert f"CREATE TABLE {table.name}" in ddl
