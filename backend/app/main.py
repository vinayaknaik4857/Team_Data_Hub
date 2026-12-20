"""FastAPI application factory, security middleware, health probes, and module routers."""

import time
import uuid

import redis
from fastapi import FastAPI, Request, Response, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from app import __version__
from app.ai.router import router as ai_router
from app.analytics.router import router as analytics_router
from app.audit.router import router as audit_router
from app.auth.router import router as auth_router
from app.core.config import get_settings
from app.core.database import check_database_ready
from app.core.errors import register_exception_handlers
from app.core.logging import (
    actor_user_id_ctx,
    configure_logging,
    get_logger,
    organisation_id_ctx,
    request_id_ctx,
)
from app.graph.router import router as graph_router
from app.ingestion.router import router as sync_router
from app.integrations.router import router as integrations_router
from app.organisations.router import router as org_router
from app.processing.router import router as data_router
from app.quality.router import router as quality_router
from app.security.router import router as security_router
from app.teams.router import router as teams_router
from app.users.router import router as users_router

logger = get_logger(__name__)


def _check_redis_ready(redis_url: str) -> tuple[bool, str | None]:
    try:
        client = redis.from_url(redis_url, socket_connect_timeout=2, socket_timeout=2)
        client.ping()
        return True, None
    except Exception as exc:  # pragma: no cover - requires Redis outage
        return False, str(exc)


def create_app() -> FastAPI:
    settings = get_settings()
    configure_logging(settings.nexus_log_level)

    app = FastAPI(
        title="NEXUS — Unified Team Data & Intelligence Hub API",
        version=__version__,
        docs_url="/api/docs" if not settings.is_production else None,
        redoc_url="/api/redoc" if not settings.is_production else None,
        openapi_url="/api/openapi.json" if not settings.is_production else None,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Content-Type", "X-CSRF-Token", "X-Organisation-Id", "X-Request-Id"],
    )

    @app.middleware("http")
    async def request_context_and_security_headers(request: Request, call_next) -> Response:
        req_id = request.headers.get("X-Request-Id") or str(uuid.uuid4())
        request_id_ctx.set(req_id)
        organisation_id_ctx.set(None)
        actor_user_id_ctx.set(None)

        start = time.perf_counter()
        response = await call_next(request)
        duration_ms = round((time.perf_counter() - start) * 1000, 2)

        response.headers["X-Request-Id"] = req_id
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
        response.headers["Permissions-Policy"] = "geolocation=(), microphone=(), camera=()"
        if settings.is_production:
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"

        logger.info(
            "http_request",
            extra={
                "extra_fields": {
                    "method": request.method,
                    "path": request.url.path,
                    "status_code": response.status_code,
                    "duration_ms": duration_ms,
                }
            },
        )
        return response

    register_exception_handlers(app)

    @app.get("/api/health", tags=["system"])
    def health() -> dict[str, str]:
        """Liveness probe (does not hit external dependencies)."""
        return {"status": "ok", "version": __version__, "env": settings.nexus_env}

    @app.get("/api/ready", tags=["system"])
    def ready() -> JSONResponse:
        """Readiness probe verifying PostgreSQL and Redis reachability."""
        db_ok, db_err = check_database_ready()
        redis_ok, redis_err = _check_redis_ready(settings.redis_url)
        overall_ok = db_ok and redis_ok
        payload = {
            "status": "ready" if overall_ok else "degraded",
            "checks": {
                "postgres": {"ok": db_ok, "error": db_err},
                "redis": {"ok": redis_ok, "error": redis_err},
            },
        }
        return JSONResponse(
            status_code=status.HTTP_200_OK if overall_ok else status.HTTP_503_SERVICE_UNAVAILABLE,
            content=payload,
        )

    app.include_router(auth_router)
    app.include_router(org_router)
    app.include_router(teams_router)
    app.include_router(users_router)
    app.include_router(integrations_router)
    app.include_router(sync_router)
    app.include_router(data_router)
    app.include_router(analytics_router)
    app.include_router(graph_router)
    app.include_router(quality_router)
    app.include_router(ai_router)
    app.include_router(audit_router)
    app.include_router(security_router)
    return app


app = create_app()
