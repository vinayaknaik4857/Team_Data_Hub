# ADR 0002: Transaction-Local PostgreSQL RLS & Synchronous SQLAlchemy 2.0

- **Status:** Accepted
- **Date:** 2026-12-19

## Context
Multi-tenant isolation must prevent cross-organisation data leaks even if a client manipulates API parameters or sends raw HTTP requests, and SQLAlchemy must work identically across FastAPI and Celery workers.

## Decision
1. Enforce **defense-in-depth multi-tenancy** using both centralized FastAPI RBAC checks and **PostgreSQL Row-Level Security** (`ENABLE` + `FORCE ROW LEVEL SECURITY`) with three least-privilege database roles (`nexus_owner`, `nexus_app` with `NOBYPASSRLS`, and `nexus_ai_ro` read-only with `3000ms` statement timeout).
2. Set RLS session variables exclusively with `set_config(..., true)` (transaction-local, equivalent to `SET LOCAL`) inside each request/job transaction so pooled connections never leak tenant state.
3. Grant `UPDATE (is_latest)` only (no general `UPDATE`/`DELETE`) on `raw_records` and zero `UPDATE`/`DELETE` on `audit_logs` to enforce immutability at the database engine level.
4. Use **synchronous SQLAlchemy 2.0 with `psycopg` v3** so FastAPI and Celery workers share identical models, session helpers, and Alembic migrations without duplicate async/sync code paths.
5. Configure approved AI analytical views with `WITH (security_invoker = true)` so PostgreSQL RLS policies remain active when queried via `nexus_ai_ro`.

## Consequences
- **Positive:** Zero connection-pool tenant leakage risk; database-enforced immutability; single-developer maintainability; seamless Alembic migrations.
- **Negative:** Every test verifying RLS must run against PostgreSQL 16 (not SQLite).
