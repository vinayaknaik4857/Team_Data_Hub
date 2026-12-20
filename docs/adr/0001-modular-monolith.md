# ADR 0001: Modular Monolith Over Microservices

- **Status:** Accepted
- **Date:** 2026-12-19

## Context
NEXUS must be built and maintained by a single developer while supporting an expected base of 3,000 registered users (~150 peak concurrent), three external data provider integrations, automated ingestion, cross-provider relationship analysis, Data Trust monitoring, and AI-assisted analytics.

## Decision
Use a **modular monolithic architecture** (`backend/app/<domain>/`) deployed as a FastAPI API service and a Celery worker process sharing one PostgreSQL 16 database and Redis broker.

## Consequences
- **Positive:** ACID transactions across Identity, Ingestion, Processing, Graph, and Audit; one repository/CI pipeline; simple local development; strict internal module boundaries allow extracting `ingestion` or `ai` later if real load justifies it.
- **Negative:** API and worker share the same Python runtime dependency tree; horizontal scaling scales the entire API module together.
