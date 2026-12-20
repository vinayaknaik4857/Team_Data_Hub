"""Strict SQL guardrail validator for the AI Intelligence Centre."""

import re
from dataclasses import dataclass

ALLOWED_AI_VIEWS = frozenset(
    {
        "ai_v_project_unresolved_issues",
        "ai_v_team_activity_monthly",
        "ai_v_task_pr_links",
        "ai_v_provider_sync_health",
    }
)

_FORBIDDEN_KEYWORDS = re.compile(
    r"\b(INSERT|UPDATE|DELETE|DROP|ALTER|TRUNCATE|CREATE|GRANT|REVOKE|COPY|EXECUTE|CALL|VACUUM|SET|pg_sleep|pg_catalog|information_schema|user_sessions|provider_connections|encrypted_credentials|token_hash|csrf_token_hash|secret_ref)\b",
    re.IGNORECASE,
)
_LIMIT_RE = re.compile(r"\bLIMIT\s+(\d+)\b", re.IGNORECASE)
_FROM_JOIN_RE = re.compile(r"\b(?:FROM|JOIN)\s+([a-zA-Z_][a-zA-Z0-9_]*)", re.IGNORECASE)


@dataclass(frozen=True)
class SqlValidationResult:
    valid: bool
    reason: str | None = None
    referenced_views: tuple[str, ...] = ()


def validate_ai_sql(sql: str, *, max_limit: int = 100) -> SqlValidationResult:
    """Validate that an AI-planned SQL query is strictly read-only, single-statement, and scoped."""
    cleaned = sql.strip()
    if not cleaned:
        return SqlValidationResult(False, "Empty SQL query.")
    if "--" in cleaned or "/*" in cleaned or "*/" in cleaned:
        return SqlValidationResult(False, "SQL comments are forbidden.")
    # Allow a single trailing semicolon only; reject chained statements
    without_trailing = cleaned[:-1].strip() if cleaned.endswith(";") else cleaned
    if ";" in without_trailing:
        return SqlValidationResult(False, "Multiple SQL statements are forbidden.")
    if not without_trailing.upper().startswith("SELECT"):
        return SqlValidationResult(False, "Only SELECT queries are permitted.")
    bad = _FORBIDDEN_KEYWORDS.search(without_trailing)
    if bad:
        return SqlValidationResult(
            False, f"Forbidden SQL keyword or restricted identifier detected: '{bad.group(1)}'."
        )

    referenced = tuple(
        sorted({m.group(1).lower() for m in _FROM_JOIN_RE.finditer(without_trailing)})
    )
    if not referenced:
        return SqlValidationResult(False, "Query must select from an approved AI view.")
    disallowed = [v for v in referenced if v not in ALLOWED_AI_VIEWS]
    if disallowed:
        return SqlValidationResult(
            False,
            f"Access to unapproved relation(s) denied: {', '.join(disallowed)}.",
        )

    limit_match = _LIMIT_RE.search(without_trailing)
    if not limit_match:
        return SqlValidationResult(False, f"Query must specify LIMIT <= {max_limit}.")
    if int(limit_match.group(1)) > max_limit:
        return SqlValidationResult(False, f"Query LIMIT exceeds maximum allowed ({max_limit}).")

    return SqlValidationResult(True, None, referenced)
