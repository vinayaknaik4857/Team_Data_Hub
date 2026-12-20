"""FastAPI authentication and CSRF verification dependencies."""

from fastapi import Depends, Request
from sqlalchemy.orm import Session

from app.auth.service import SecurityContext, resolve_security_context
from app.core.config import Settings, get_settings
from app.core.crypto import constant_time_equals, hash_token
from app.core.database import get_db
from app.core.errors import AuthenticationError, PermissionDeniedError
from app.core.logging import actor_user_id_ctx, organisation_id_ctx


def require_session_cookie(
    request: Request,
    settings: Settings = Depends(get_settings),
) -> str:
    """Reject missing session cookies before acquiring a database connection."""
    raw_token = request.cookies.get(settings.session_cookie_name)
    if not raw_token:
        raise AuthenticationError("Missing authentication session.")
    return raw_token


def get_current_context(
    raw_token: str = Depends(require_session_cookie),
    db: Session = Depends(get_db),
) -> SecurityContext:
    """Resolve authenticated user session and bind transaction-local PostgreSQL RLS context."""
    ctx = resolve_security_context(db, raw_token)
    actor_user_id_ctx.set(str(ctx.user.id))
    organisation_id_ctx.set(str(ctx.active_organisation_id) if ctx.active_organisation_id else None)
    return ctx


def verify_csrf(
    request: Request,
    ctx: SecurityContext = Depends(get_current_context),
) -> SecurityContext:
    """Enforce CSRF token verification on state-changing authenticated requests."""
    if request.method in {"GET", "HEAD", "OPTIONS"}:
        return ctx
    provided = request.headers.get("X-CSRF-Token", "")
    if not provided or not constant_time_equals(hash_token(provided), ctx.session.csrf_token_hash):
        raise PermissionDeniedError("Invalid or missing CSRF token.")
    return ctx


def require_active_org(ctx: SecurityContext = Depends(get_current_context)) -> SecurityContext:
    """Ensure the authenticated user has an active authorised organisation context."""
    if ctx.active_organisation_id is None:
        raise PermissionDeniedError("No active organisation membership found for this account.")
    return ctx
