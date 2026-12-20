"""Allow-listed parameterized query templates for grounded natural-language analytics."""

from dataclasses import dataclass


@dataclass(frozen=True)
class QueryTemplate:
    template_id: str
    title: str
    example_question: str
    sql: str
    source_view: str
    keywords: tuple[str, ...]


APPROVED_TEMPLATES: tuple[QueryTemplate, ...] = (
    QueryTemplate(
        template_id="unresolved_issues_by_project",
        title="Projects with Most Unresolved Issues",
        example_question="Which projects have the most unresolved issues?",
        source_view="ai_v_project_unresolved_issues",
        keywords=("unresolved", "open issue", "most issue", "backlog", "projects have"),
        sql=(
            "SELECT project_name, project_key, provider, team_name, unresolved_count, "
            "high_priority_unresolved, resolved_count, latest_source_updated_at "
            "FROM ai_v_project_unresolved_issues "
            "WHERE organisation_id = :org_id "
            "ORDER BY unresolved_count DESC, high_priority_unresolved DESC "
            "LIMIT 25"
        ),
    ),
    QueryTemplate(
        template_id="highest_team_activity",
        title="Teams with Highest Activity",
        example_question="Which teams have the highest activity?",
        source_view="ai_v_team_activity_monthly",
        keywords=("highest activity", "most active team", "team activity", "teams have"),
        sql=(
            "SELECT team_name, SUM(total_activities) AS total_activities, "
            "SUM(commits) AS commits, SUM(pull_requests) AS pull_requests, "
            "SUM(issue_updates) AS issue_updates, SUM(discussion_refs) AS discussion_refs, "
            "MAX(latest_activity_at) AS latest_activity_at "
            "FROM ai_v_team_activity_monthly "
            "WHERE organisation_id = :org_id "
            "GROUP BY team_name "
            "ORDER BY total_activities DESC "
            "LIMIT 25"
        ),
    ),
    QueryTemplate(
        template_id="monthly_dev_activity",
        title="Development Activity for This Month",
        example_question="Show development activity for this month.",
        source_view="ai_v_team_activity_monthly",
        keywords=("this month", "monthly", "development activity", "dev activity"),
        sql=(
            "SELECT team_name, activity_month, total_activities, commits, pull_requests, "
            "issue_updates, discussion_refs, active_contributors, latest_activity_at "
            "FROM ai_v_team_activity_monthly "
            "WHERE organisation_id = :org_id "
            "ORDER BY activity_month DESC NULLS LAST, total_activities DESC "
            "LIMIT 25"
        ),
    ),
    QueryTemplate(
        template_id="tasks_with_pull_requests",
        title="Tasks Linked to Pull Requests",
        example_question="Which tasks have associated pull requests?",
        source_view="ai_v_task_pr_links",
        keywords=("pull request", "associated pr", "linked pr", "tasks have", "implements"),
        sql=(
            "SELECT issue_key, task_title, task_status, task_priority, pr_title, pr_url, "
            "evidence_type, confidence_score, linked_at "
            "FROM ai_v_task_pr_links "
            "WHERE organisation_id = :org_id "
            "ORDER BY confidence_score DESC, linked_at DESC "
            "LIMIT 50"
        ),
    ),
    QueryTemplate(
        template_id="failing_providers",
        title="Provider Synchronisation Health",
        example_question="Which providers have not synchronised successfully?",
        source_view="ai_v_provider_sync_health",
        keywords=("not synchronised", "failed", "failing", "sync health", "stale", "provider"),
        sql=(
            "SELECT provider, display_name, status, last_job_status, minutes_since_last_sync, "
            "last_records_failed, latest_trust_score, last_error "
            "FROM ai_v_provider_sync_health "
            "WHERE organisation_id = :org_id "
            "ORDER BY latest_trust_score ASC NULLS FIRST "
            "LIMIT 25"
        ),
    ),
)


def match_query_template(question: str) -> QueryTemplate | None:
    """Deterministically map a user question to an approved read-only query template."""
    q = question.lower().strip()
    if not q:
        return None
    best: tuple[int, QueryTemplate | None] = (0, None)
    for tmpl in APPROVED_TEMPLATES:
        score = sum(1 for kw in tmpl.keywords if kw in q)
        if score > best[0]:
            best = (score, tmpl)
    return best[1]
