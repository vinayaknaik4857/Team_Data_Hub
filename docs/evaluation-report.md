# NEXUS Evaluation Test Report

**Total Documented Evaluation Cases:** 12 (**9 passing / expected safe behavior**, **3 documented failures / limitations**)

## Test Environment
- Local unit/security suite: `pytest -m unit -v` (**47 passed** in 5.42s)
- Static checks: `ruff check app tests migrations scripts` (**0 errors** on Phase 1 baseline; minor E501 line-length items remain in a few Phase 2–8 files)
- Offline PostgreSQL DDL emission: `alembic upgrade head --sql` (**~96 KB clean DDL, 0 double semicolons**)

---

## Documented Evaluation Cases

| ID | Category | Scenario | Expected Behavior | Status | Notes |
|---|---|---|---|---|---|
| EV-01 | Security / Auth | `GET /api/auth/me` and 11 protected routes called without session cookie | Return `401` RFC 7807 `application/problem+json` | **PASS** | Verified by `test_api_phase1.py` & `test_rbac_security.py` |
| EV-02 | Security / RBAC | `MEMBER` and `MANAGER` attempt access to another team's resources | Denied (`can_access_team == False`, `allowed_team_filter` scoped) | **PASS** | Verified by `test_team_access_enforcement_across_roles` |
| EV-03 | Security / Prod Guard | Starting app with `NEXUS_ENV=production` and `ENABLE_DEV_AUTH=true` or weak secret | Fails fast at startup (`ValidationError`) | **PASS** | Verified by `test_config.py` |
| EV-04 | Security / Crypto | Tampered OAuth state signature & mismatched Fernet decryption key | Raises `ValidationFailedError` / `ConfigurationError` | **PASS** | Verified by `test_crypto.py` & `test_oauth.py` |
| EV-05 | Privacy / Slack | Slack message containing both `PROJ-102` and confidential prose | Extracts `["PROJ-102"]`, strips raw message body | **PASS** | Verified by `test_slack_connector_extracts_issue_refs_and_minimizes_message_body` |
| EV-06 | Connector / Resilience | GitHub API returns HTTP `429` with `Retry-After: 12` | Raises `ConnectorRateLimitError(retry_after_seconds=12)` | **PASS** | Verified by `test_github_connector_raises_rate_limit_error_on_429` |
| EV-07 | Data Trust Engine | Sync lag at 10m, 37.5m, 90m (15m interval) & `0.30F+0.25C+0.25V+0.20U` formula | Scores `100.0`, `50.0`, `0.0` and exact weighted average | **PASS** | Verified by `test_quality_trust.py` |
| EV-08 | AI Security | 7 malicious SQL attempts (DDL, DML, comment bypass, secret cols, `LIMIT 5000`, `users`) | Blocked by `validate_ai_sql` (`valid == False`) | **PASS** | Verified by `test_ai_guardrails.py` |
| EV-09 | Schema / RLS | All 24 tables compile under PostgreSQL dialect with `organisation_id` on tenant tables | Clean DDL + `FORCE ROW LEVEL SECURITY` + `security_invoker` views | **PASS** | Verified by `test_schema_metadata.py` & offline Alembic SQL |

### Genuine Failures, Weaknesses & Limitations (Transparent Disclosure)

| ID | Category | Scenario / Weakness | Observed Outcome | Root Cause & Mitigation |
|---|---|---|---|---|
| **EV-10** | **Local Env / Live RLS** | Executing live `SET LOCAL` RLS & `nexus_ai_ro` tests locally | **Not Executed Locally (Blocked)** | Docker Desktop daemon is not running and native PostgreSQL/Redis are not installed on this workstation. **Mitigation:** GitHub Actions CI (`backend-test`) spins up PostgreSQL 16 + Redis service containers and runs `init-roles.sql` + `alembic upgrade head` automatically. |
| **EV-11** | **AI Flexibility** | Open-ended natural-language question outside the 5 approved templates (e.g., *"Compare Alex's bug resolution trend vs. Q1"*) | **Safe Refusal (`status: "unsupported"`)** | By design, NEXUS does not let an LLM generate unrestricted SQL. Complex ad-hoc questions require adding a new reviewed `QueryTemplate` + `ai_v_*` view or wiring the optional LLM intent planner in Phase 8+ with strict `sqlglot` validation. |
| **EV-12** | **ContextGraph Recall** | GitHub PR whose title/body omits the Jira issue key (`PROJ-102`) | **No `IMPLEMENTS` Edge Created** | Zero-fabrication policy strictly rejects fuzzy name matching. If engineers forget issue keys in PR descriptions, cross-provider links are missed. **Mitigation:** Encourage branch/PR key conventions or allow admins to link PRs explicitly via `/api/mappings`. |
