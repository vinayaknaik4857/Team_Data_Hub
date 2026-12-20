# NEXUS — Unified Team Data & Intelligence Platform

[![CI/CD](https://img.shields.io/badge/CI%2FCD-GitHub%20Actions-221F1A?style=flat-square&logo=githubactions)](.github/workflows/ci-cd.yml)
[![Backend](https://img.shields.io/badge/Backend-FastAPI%20%2B%20SQLAlchemy%202.0-C26A4A?style=flat-square&logo=fastapi)](backend/)
[![Frontend](https://img.shields.io/badge/Frontend-React%2018%20%2B%20TypeScript-4D7C6B?style=flat-square&logo=react)](frontend/)
[![Database](https://img.shields.io/badge/Database-PostgreSQL%2016%20(RLS%20%2B%20JSONB)-596094?style=flat-square&logo=postgresql)](infrastructure/db/init-roles.sql)

**NEXUS** is a multi-tenant enterprise data integration and intelligence platform that unifies fragmented team information from **GitHub**, **Jira Cloud**, and **Slack** into one secure, observable workspace.

It separates **immutable raw provider payloads (`JSONB`)** from **normalised processed records**, enforces **defense-in-depth multi-tenancy (RBAC + forced PostgreSQL Row-Level Security)**, builds evidence-backed **ContextGraph** cross-provider relationships, monitors quality via a **Data Trust Engine**, and provides **zero-trust read-only AI analytics**.

---

## Table of Contents

1. [What's Included](#whats-included)
2. [Architecture Overview](#architecture-overview)
3. [Prerequisites](#prerequisites)
4. [Quickstart (Step-by-Step After Cloning)](#quickstart-step-by-step-after-cloning)
5. [Seeded Development Accounts](#seeded-development-accounts)
6. [Configuring Real OAuth (Google & Microsoft Entra ID)](#configuring-real-oauth-google--microsoft-entra-id)
7. [Configuring External Providers (GitHub, Jira, Slack)](#configuring-external-providers-github-jira-slack)
8. [Running Background Workers (Optional)](#running-background-workers-optional)
9. [Running Tests, Lint & Builds](#running-tests-lint--builds)
10. [Environment Variables Reference](#environment-variables-reference)
11. [Database Schema & Role Separation](#database-schema--role-separation)
12. [API Overview](#api-overview)
13. [Project Structure](#project-structure)
14. [Cloud Deployment (GCP)](#cloud-deployment-gcp)
15. [Troubleshooting](#troubleshooting)
16. [Documentation & Reports](#documentation--reports)

---

## What's Included

- **Multi-Tenant Identity & RBAC:** Organisations, multi-team memberships, `ADMIN` / `MANAGER` / `MEMBER` roles, Platform Admin scope, centralised permission guards, and transaction-local PostgreSQL RLS.
- **Reusable Connector Framework:** Abstract `BaseConnector` (`authenticate`, `fetch_data`, `validate_response`, `normalise`, `health_check`) with independent **GitHub**, **Jira Cloud**, and **Slack** connectors.
- **Automated Ingestion & Processing:** Idempotent append-only `raw_records` (`payload_hash` + `version` + column-level `UPDATE (is_latest)`), retries with exponential backoff, failed-job replay, unified `projects`/`tasks`/`activities`, and `data_lineage` tracking.
- **ContextGraph:** Evidence-based relational graph in PostgreSQL (`graph_entities`, `graph_relationships`) with zero fuzzy name matching, rendered interactively with React Flow.
- **Data Trust Engine:** Measurable scoring (`Trust Score = 0.30F + 0.25C + 0.25V + 0.20U`), radial SVG gauges, drop explanations, and alert notifications.
- **Zero-Trust AI Intelligence Centre:** Allow-listed parameterized templates over `WITH (security_invoker = true)` views, SQL guardrail validator, dedicated `nexus_ai_ro` role (`read_only`, `3000ms` timeout, `LIMIT <= 100`), and immutable `ai_query_logs`.
- **14-Page Soft Warm Enterprise UI:** Login (with interactive 3D Orbital Hub), Dashboard, Teams, Members & Roles, Integrations Centre, Data Explorer (raw vs. processed), ContextGraph Explorer, AI Intelligence Centre, Analytics, Pipeline Monitor, Data Trust & Lineage, Audit Logs, Organisation Settings, and Admin & Security Centre.

---

## Architecture Overview

```text
Browser (React 18 + TypeScript + Tailwind + Recharts + React Flow)
   │ HTTPS + HttpOnly Session Cookie + X-CSRF-Token
   ▼
FastAPI Modular Monolith (OAuth 2.0 + PKCE, RBAC, RFC 7807, Structured JSON Logs)
   ├── PostgreSQL 16 (24 tables, JSONB raw store, FORCE RLS, security_invoker views)
   │     Roles: nexus_owner (migrations) | nexus_app (NOBYPASSRLS) | nexus_ai_ro (RO 3s)
   └── Redis 7 ── Celery Workers & Beat (GitHub 15m, Jira 15m, Slack 30m)
                     ├── GitHubConnector  (REST v3, Link pagination, rate limits)
                     ├── JiraConnector    (Cloud REST v3, JQL incremental sync)
                     └── SlackConnector   (Public channel metadata + issue refs)
```

---

## Prerequisites

Install these before running locally:

- **Git** 2.40+
- **Docker Desktop** (for PostgreSQL 16 & Redis 7)
- **Python** 3.11+
- **Node.js** 20+ & **npm** 10+

---

## Quickstart (Step-by-Step After Cloning)

### 1. Clone the Repository
```bash
git clone https://github.com/Venkat-023/Nexus-Data-Integration-platform.git
cd Nexus-Data-Integration-platform
```

### 2. Create Your Local `.env`
**Windows (PowerShell):**
```powershell
Copy-Item .env.example .env
```
**macOS / Linux:**
```bash
cp .env.example .env
```

Generate a strong `SESSION_SECRET` and Fernet `CREDENTIAL_ENCRYPTION_KEY`, and paste them into `.env`:
```bash
python -c "import secrets; print('SESSION_SECRET=' + secrets.token_urlsafe(48))"
python -c "from cryptography.fernet import Fernet; print('CREDENTIAL_ENCRYPTION_KEY=' + Fernet.generate_key().decode())"
```

For quick local exploration without OAuth apps yet, set in `.env`:
```env
ENABLE_DEV_AUTH=true
```
> **Security note:** `backend/app/core/config.py` refuses to start in `staging` or `production` if `ENABLE_DEV_AUTH=true`, `SESSION_COOKIE_SECURE=false`, `SESSION_SECRET` is weak, or `CREDENTIAL_ENCRYPTION_KEY` is missing. Never commit `.env` to Git.

### 3. Start PostgreSQL 16 & Redis 7
Make sure Docker Desktop is running, then:
```bash
docker compose -f infrastructure/docker-compose.yml up -d postgres redis
```
This automatically executes `infrastructure/db/init-roles.sql` on first boot to provision the three least-privilege PostgreSQL roles (`nexus_owner`, `nexus_app`, `nexus_ai_ro`).

### 4. Set Up & Start the Backend (Terminal 1)
**Windows (PowerShell):**
```powershell
cd backend
python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
alembic upgrade head
python -m scripts.seed_dev
uvicorn app.main:app --reload --port 8000
```
**macOS / Linux:**
```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -e ".[dev]"
alembic upgrade head
python -m scripts.seed_dev
uvicorn app.main:app --reload --port 8000
```

Verify backend health:
- Liveness: http://localhost:8000/api/health
- Readiness (Postgres + Redis): http://localhost:8000/api/ready
- Interactive OpenAPI Docs: http://localhost:8000/api/docs

### 5. Set Up & Start the Frontend (Terminal 2)
```bash
cd frontend
npm install
npm run dev
```

Open **http://localhost:5173** in your browser!

---

## Seeded Development Accounts

With `ENABLE_DEV_AUTH=true`, the **Login** page displays one-click **Local Dev Quick Sign-In** buttons for two completely isolated tenants created by `python -m scripts.seed_dev`:

| Role | Email | Organisation | What to Test |
|---|---|---|---|
| **Platform Admin** | `platform.admin@nexus.local` | Org A + cross-org | Manage organisations, audit logs, security runs |
| **Org A Admin** | `alex@acme.local` | Acme Platform (Org A) | Full Org A dashboard, ContextGraph (`PR #42 → PROJ-102 → #engineering`), Data Trust, AI Centre, replay jobs |
| **Org A Manager** | `maya@acme.local` | Acme Platform (Org A) | Team-scoped visibility, integration status (no scopes/tokens/replay) |
| **Org A Member** | `sam@acme.local` | Acme Platform (Org A) | Multi-team member (Engineering + Operations), restricted nav & API access |
| **Org B Admin** | `admin@nova.local` | Nova Labs (Org B) | Isolated tenant — confirms zero Org A data leaks |

---

## Configuring Real OAuth (Google & Microsoft Entra ID)

When you're ready to replace dev quick sign-in with real OAuth:

1. **Google Cloud Console:**
   - Create an OAuth 2.0 Client ID (Web application).
   - Authorized redirect URI: `http://localhost:8000/api/auth/callback`
   - Add `GOOGLE_CLIENT_ID` and `GOOGLE_CLIENT_SECRET` to `.env`.
2. **Microsoft Entra ID (Optional):**
   - Register an App in Entra ID with redirect URI `http://localhost:8000/api/auth/callback`.
   - Add `ENTRA_TENANT_ID`, `ENTRA_CLIENT_ID`, and `ENTRA_CLIENT_SECRET` to `.env`.
3. Set `ENABLE_DEV_AUTH=false` in `.env` and restart Uvicorn.

---

## Configuring External Providers (GitHub, Jira, Slack)

Add provider OAuth app credentials to `.env` (see `.env.example`):

| Provider | Redirect URI | Minimal Scopes Requested |
|---|---|---|
| **GitHub** | `http://localhost:8000/api/integrations/github/callback` | `read:user user:email repo` |
| **Jira Cloud** | `http://localhost:8000/api/integrations/jira/callback` | `read:jira-user read:jira-work offline_access` |
| **Slack** | `http://localhost:8000/api/integrations/slack/callback` | `users:read users:read.email channels:read channels:history` *(public channels only; DMs excluded)* |

---

## Running Background Workers (Optional)

Manual syncs from the UI enqueue Celery jobs. To execute them automatically and run scheduled syncs (`GitHub: 15m`, `Jira: 15m`, `Slack: 30m`):

**Terminal 3 — Celery Worker:**
```bash
cd backend
# Windows: add --pool=solo
celery -A app.workers.celery_app worker --loglevel=info --pool=solo
```

**Terminal 4 — Celery Beat Scheduler:**
```bash
cd backend
celery -A app.workers.celery_app beat --loglevel=info
```

---

## Running Tests, Lint & Builds

```bash
# Backend unit & security tests (47 tests)
cd backend
pytest -m unit -v

# Backend lint
ruff check app tests migrations scripts

# Offline PostgreSQL DDL emission check
alembic upgrade head --sql

# Frontend typecheck, unit tests & production build
cd frontend
npm run typecheck
npm test
npm run build
```

---

## Environment Variables Reference

Copy `.env.example` to `.env`. Key variables:

| Variable | Purpose | Default (Dev) |
|---|---|---|
| `NEXUS_ENV` | `development` / `test` / `staging` / `production` | `development` |
| `DATABASE_URL` | Runtime pooled connection (`nexus_app`, `NOBYPASSRLS`) | `postgresql+psycopg://nexus_app:...@localhost:5432/nexus` |
| `MIGRATION_DATABASE_URL` | Schema owner connection for Alembic (`nexus_owner`) | `postgresql+psycopg://nexus_owner:...@localhost:5432/nexus` |
| `AI_READONLY_DATABASE_URL` | Read-only AI analytics role (`nexus_ai_ro`) | `postgresql+psycopg://nexus_ai_ro:...@localhost:5432/nexus` |
| `REDIS_URL` / `CELERY_BROKER_URL` | Redis broker & cache | `redis://localhost:6379/0` |
| `SESSION_SECRET` | HMAC key for OAuth state & signing (min 32 chars in prod) | *(generate!)* |
| `CREDENTIAL_ENCRYPTION_KEY` | Fernet key encrypting provider tokens at rest | *(generate!)* |
| `ENABLE_DEV_AUTH` | Enables local quick sign-in panel (forbidden in prod) | `false` |
| `LLM_PROVIDER` | Optional AI adapter (`none` / `gemini` / `openai` / `anthropic`) | `none` |

---

## Database Schema & Role Separation

`backend/migrations/versions/0001_initial_schema.py` creates **24 tables** across 5 domains with `ENABLE` + `FORCE ROW LEVEL SECURITY` on tenant tables and 4 `WITH (security_invoker = true)` analytical views:

- **Identity:** `organisations`, `users`, `organisation_memberships`, `teams`, `team_memberships`, `user_sessions`
- **Integrations:** `provider_connections`, `sync_jobs`, `sync_job_events`
- **Data:** `raw_records` (append-only versioned JSONB), `processed_records`, `projects`, `tasks`, `activities`
- **ContextGraph:** `graph_entities`, `graph_relationships`, `provider_user_mappings`, `project_repo_mappings`
- **Monitoring & Security:** `data_quality_metrics`, `data_lineage`, `audit_logs`, `notification_events`, `ai_query_logs`, `security_test_runs`

**PostgreSQL Roles (`infrastructure/db/init-roles.sql`):**
- `nexus_owner` — Owns schema; runs Alembic migrations only.
- `nexus_app` — Runtime API & worker role (`NOBYPASSRLS`, column-level `UPDATE (is_latest)` only on `raw_records`, zero `UPDATE`/`DELETE` on `audit_logs`).
- `nexus_ai_ro` — Read-only AI role (`default_transaction_read_only = on`, `statement_timeout = '3000ms'`, `SELECT` strictly on `ai_v_*` views).

---

## API Overview

Base path: `/api` (full interactive schema at `/api/docs`). Errors use **RFC 7807** `application/problem+json`.

- **System:** `GET /api/health`, `GET /api/ready`
- **Auth:** `GET /api/auth/config`, `GET /api/auth/login/{provider}`, `GET /api/auth/callback`, `GET /api/auth/me`, `POST /api/auth/logout`, `POST /api/auth/switch-org`
- **Tenancy:** `GET/POST /api/organisations`, `GET/POST /api/teams`, `POST/DELETE /api/teams/{id}/members`, `GET /api/users`, `PATCH /api/users/{id}/role`, `GET/PATCH /api/settings`
- **Integrations & Sync:** `GET /api/integrations`, `GET /api/integrations/{provider}/connect`, `PATCH /api/integrations/{id}`, `POST /api/integrations/{id}/sync`, `DELETE /api/integrations/{id}/disconnect`, `GET /api/sync/jobs`, `GET /api/sync/jobs/{id}`, `POST /api/sync/jobs/{id}/replay`
- **Data & Analytics:** `GET /api/data/raw`, `GET /api/data/processed`, `GET /api/data/tasks`, `GET /api/data/activities`, `GET /api/analytics/overview`, `GET /api/analytics/projects`, `GET /api/analytics/teams`
- **ContextGraph & Quality:** `GET /api/graph/entities`, `GET /api/graph/relationships`, `GET/POST /api/mappings/*`, `GET /api/quality/overview`, `GET /api/quality/lineage/{id}`
- **AI, Audit & Security:** `GET /api/ai/templates`, `POST /api/ai/query`, `GET /api/audit`, `GET /api/notifications`, `POST /api/notifications/{id}/ack`, `GET /api/security/runs`, `POST /api/security/runs/ingest`

---

## Project Structure

```text
nexus/
├── frontend/                   # React 18 + Vite + TS + Tailwind + Recharts + React Flow (14 pages)
│   └── src/
│       ├── api/                # CSRF-aware typed fetch client
│       ├── auth/               # Session context & org switcher
│       ├── components/         # AppLayout, ui primitives, motion.tsx, Tilt3DCard, OrbitalHub3D
│       ├── pages/              # 14 route pages
│       └── test/               # Vitest + React Testing Library
├── backend/
│   ├── app/
│   │   ├── core/               # Config, DB/RLS, crypto, JSON logging, RFC 7807 errors
│   │   ├── auth/               # OAuth2/PKCE, sessions, CSRF, RBAC PermissionPolicy
│   │   ├── organisations/      # Organisations & settings API
│   │   ├── teams/              # Multi-team management API
│   │   ├── users/              # User list & role updates API
│   │   ├── integrations/       # BaseConnector, GitHub, Jira, Slack, registry, API
│   │   ├── ingestion/          # Idempotent raw JSONB ingestion, retries & replay
│   │   ├── processing/         # Normalisation engine, unified entities & Data Explorer API
│   │   ├── graph/              # Evidence-based ContextGraph builder & traversal API
│   │   ├── analytics/          # SQL-joined analytics API
│   │   ├── quality/            # Data Trust Engine (F/C/V/U) & lineage API
│   │   ├── ai/                 # Allow-listed templates, SQL guardrail validator & RO runner
│   │   ├── audit/              # Immutable audit logs & notifications
│   │   ├── security/           # Verifiable CI security test runs API
│   │   └── workers/            # Celery app, Beat schedule & RLS-scoped tasks
│   ├── migrations/             # Alembic scripts (24 tables, RLS policies, AI views)
│   ├── scripts/seed_dev.py     # Idempotent dev seed script (Org A & Org B)
│   └── tests/unit/             # Pytest unit & security tests (47 passing)
├── infrastructure/
│   ├── docker-compose.yml      # Local PostgreSQL 16 + Redis 7 + FastAPI
│   ├── db/init-roles.sql       # Least-privilege DB role initialization
│   └── gcp/deploy.sh           # Cloud Run + Cloud SQL + Secret Manager + Budget Alerts
├── docs/
│   ├── adr/                    # Architecture Decision Records
│   ├── security-note.md        # Defense-in-depth security architecture
│   ├── ai-working-log.md       # AI contributions, mistakes caught & reflection
│   └── evaluation-report.md    # 12 documented evaluation cases (incl. 3 limitations)
├── .github/workflows/ci-cd.yml # Secret scan, audit, PG16/Redis tests, build & deploy gate
└── .env.example                # Safe environment variable template
```

---

## Cloud Deployment (GCP)

Estimated cost for 3,000 registered users (25 orgs, ~150 peak concurrent):
- **14-day evaluator window:** ~\$35–\$70/mo (~\$17–\$35 for 14 days) — Cloud Run + Cloud SQL `db-f1-micro` + Secret Manager + Cloud Logging.
- **Steady-state production:** ~\$256–\$418/mo — Cloud SQL HA (`db-custom-2-7680`) + Redis + always-on worker + autoscaled Cloud Run.

Deploy using [infrastructure/gcp/deploy.sh](infrastructure/gcp/deploy.sh):
```bash
export GCP_PROJECT_ID="your-project-id"
export GCP_REGION="us-central1"
export GCP_BILLING_ACCOUNT="012345-6789AB-CDEF01"
bash infrastructure/gcp/deploy.sh
```

---

## Troubleshooting

- **Vite shows `http proxy error: /api/auth/me ECONNREFUSED`:** Start the FastAPI backend on port `8000` (Step 4 above).
- **`503 Google OAuth is not configured` on login:** Set `ENABLE_DEV_AUTH=true` in `.env` and restart Uvicorn for local testing, or configure `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET`.
- **Docker `permission denied` / `cannot connect to pipe/docker_engine`:** Open Docker Desktop and wait until it shows *Engine running*, then re-run `docker compose -f infrastructure/docker-compose.yml up -d postgres redis`.
- **Reset local database from scratch:**
  ```bash
  docker compose -f infrastructure/docker-compose.yml down -v
  docker compose -f infrastructure/docker-compose.yml up -d postgres redis
  cd backend && alembic upgrade head && python -m scripts.seed_dev
  ```

---

## Documentation & Reports

- [ADR 0001 — Modular Monolith Over Microservices](docs/adr/0001-modular-monolith.md)
- [ADR 0002 — Transaction-Local PostgreSQL RLS & Synchronous SQLAlchemy 2.0](docs/adr/0002-rls-and-sync-sqlalchemy.md)
- [Safety & Security Note](docs/security-note.md)
- [AI Working Log & Engineering Reflection](docs/ai-working-log.md)
- [Evaluation Test Report (12 Cases)](docs/evaluation-report.md)
- [GitHub Actions CI/CD Pipeline](.github/workflows/ci-cd.yml)
