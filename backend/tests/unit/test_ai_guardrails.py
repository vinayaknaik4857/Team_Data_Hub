"""Security & unit tests for AI SQL guardrail validator and template matching."""

import pytest
from app.ai.templates import APPROVED_TEMPLATES, match_query_template
from app.ai.validator import validate_ai_sql


@pytest.mark.unit
@pytest.mark.security
def test_all_approved_templates_pass_sql_guardrail() -> None:
    for tmpl in APPROVED_TEMPLATES:
        result = validate_ai_sql(tmpl.sql, max_limit=100)
        assert result.valid is True, f"Template {tmpl.template_id} failed: {result.reason}"


@pytest.mark.unit
@pytest.mark.security
@pytest.mark.parametrize(
    "malicious_sql",
    [
        "DROP TABLE tasks; SELECT 1 FROM ai_v_project_unresolved_issues LIMIT 5",
        "DELETE FROM ai_v_project_unresolved_issues LIMIT 5",
        "SELECT encrypted_credentials FROM provider_connections LIMIT 10",
        "SELECT * FROM ai_v_project_unresolved_issues -- bypass",
        "SELECT * FROM ai_v_project_unresolved_issues LIMIT 5000",
        "SELECT * FROM ai_v_project_unresolved_issues",
        "SELECT * FROM users LIMIT 10",
    ],
)
def test_sql_guardrail_blocks_injection_ddl_secret_tables_and_unbounded_queries(
    malicious_sql: str,
) -> None:
    result = validate_ai_sql(malicious_sql, max_limit=100)
    assert result.valid is False


@pytest.mark.unit
def test_template_matching_maps_expected_questions_and_rejects_unknown() -> None:
    t1 = match_query_template("Which projects have the most unresolved issues?")
    assert t1 is not None and t1.template_id == "unresolved_issues_by_project"

    t2 = match_query_template("Which tasks have associated pull requests?")
    assert t2 is not None and t2.template_id == "tasks_with_pull_requests"

    assert match_query_template("Tell me a joke about databases") is None
