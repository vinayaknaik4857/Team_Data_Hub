# AI Working Log & Engineering Reflection

## Three Useful AI Contributions
1. **End-to-End RLS & Least-Privilege Schema Design:** Designing `init-roles.sql` and `0001_initial_schema.py` with three distinct PostgreSQL roles (`nexus_owner`, `nexus_app`, `nexus_ai_ro`), column-level `GRANT UPDATE (is_latest)` on `raw_records`, and `WITH (security_invoker = true)` on all four AI analytical views so RLS remains active even through views.
2. **Modular Connector & Test Harness Scaffolding:** Generating the `BaseConnector` contract alongside independent `GitHubConnector`, `JiraConnector`, and `SlackConnector` implementations with `httpx.MockTransport` unit tests covering pagination, `429 Retry-After` rate limiting, validation, and Slack privacy minimization.
3. **Zero-Trust AI SQL Guardrail Suite:** Implementing deterministic allow-listed query templates plus automated `pytest -m security` tests verifying that DDL, DML, comment bypasses, credential columns, and unbounded `LIMIT` queries are blocked before database execution.

## Two Real AI Mistakes Caught & Fixed
1. **Privileged RLS Context Leak Risk in Auth Helpers:** In the initial Phase 1 draft of `backend/app/auth/service.py`, `_resolve_initial_org` and `load_user_profile_memberships` temporarily set `app.is_platform_admin = 'true'` to read cross-org memberships, without restoring the caller's real flag if an exception occurred or afterward. **Fix:** Wrapped both functions in `try/finally` blocks restoring exact `organisation_id`, `user_id`, and `user.is_platform_admin`.
2. **Double Semicolons in Offline Alembic SQL & Unnecessary Test Dependencies:** Offline `alembic upgrade head --sql` initially emitted double semicolons (`;;`) because `op.execute()` appends `;` automatically, and `tests/unit/test_oauth.py` initially imported `respx` + `email-validator` which weren't installed locally. **Fix:** Stripped trailing semicolons from `op.execute()` calls (verified `0` occurrences of `;;`), switched tests to standard `httpx.MockTransport`, and used Pydantic regex validation for `DevLoginRequest.email`.

## One Newly Learned Technology
**PostgreSQL 15+ `WITH (security_invoker = true)` views combined with `set_config(..., true)` transaction-local RLS** — ensuring read-only analytical views execute under the querying role's security context instead of bypassing RLS as the view owner.

## Three Stakeholder Questions
1. **Slack Privacy Policy:** Should NEXUS continue storing only Slack message metadata and issue-key references, or do legal/compliance policies allow opting specific public channels into full message indexing?
2. **Role Granularity:** Should `MANAGER` users be allowed to trigger manual syncs for their team's integrations, or remain strictly read-only on integration operations?
3. **Data Retention & Archival:** After the 180-day hot window for `raw_records`, should historical JSONB payloads be exported to cold object storage (GCS/S3) or permanently purged per org policy?

## What Would Be Improved With One More Week
- Execute live end-to-end integration tests against running PostgreSQL 16 + Redis containers and real GitHub/Jira/Slack sandbox OAuth workspaces.
- Add full cursor-based pagination + live Data Lineage drill-down drawer in the React Data Explorer & ContextGraph UI.
- Wire automated `security-results.xml` upload from GitHub Actions into `POST /api/security/runs/ingest` so the Security Centre UI displays fresh CI badges on every commit.
- Run Locust load tests targeting 150 concurrent users and record measured p95 latencies in the evaluation report.
