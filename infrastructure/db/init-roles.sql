-- ==============================================================================
-- NEXUS PostgreSQL Role Separation (Least Privilege + RLS Enforcement)
-- ==============================================================================
-- nexus_owner : Owns schema objects; runs Alembic migrations ONLY.
-- nexus_app   : Runtime FastAPI / Celery role; NOBYPASSRLS so RLS always applies.
-- nexus_ai_ro : Read-only role for AI Intelligence Centre views; strict timeout.
-- ==============================================================================

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nexus_owner') THEN
    CREATE ROLE nexus_owner WITH LOGIN PASSWORD 'nexus_owner_dev_password' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
  END IF;

  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nexus_app') THEN
    CREATE ROLE nexus_app WITH LOGIN PASSWORD 'nexus_app_dev_password' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
  END IF;

  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'nexus_ai_ro') THEN
    CREATE ROLE nexus_ai_ro WITH LOGIN PASSWORD 'nexus_ai_ro_dev_password' NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;
  END IF;
END
$$;

-- Hard defaults for the AI read-only role
ALTER ROLE nexus_ai_ro SET default_transaction_read_only = on;
ALTER ROLE nexus_ai_ro SET statement_timeout = '3000ms';
ALTER ROLE nexus_ai_ro SET lock_timeout = '1000ms';
ALTER ROLE nexus_ai_ro SET idle_in_transaction_session_timeout = '5000ms';

-- Extensions required by NEXUS schema
CREATE EXTENSION IF NOT EXISTS pgcrypto;

-- Schema ownership and privileges
GRANT ALL ON DATABASE nexus TO nexus_owner;
ALTER SCHEMA public OWNER TO nexus_owner;
GRANT USAGE ON SCHEMA public TO nexus_app, nexus_ai_ro;

-- Default privileges for tables created by nexus_owner
ALTER DEFAULT PRIVILEGES FOR ROLE nexus_owner IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO nexus_app;

ALTER DEFAULT PRIVILEGES FOR ROLE nexus_owner IN SCHEMA public
  GRANT USAGE, SELECT ON SEQUENCES TO nexus_app;

-- Note: nexus_ai_ro gets explicit SELECT ONLY on approved ai_v_* views
-- via Alembic migration (never blanket table access!).
