"""Authentication REST API router (OAuth 2.0, session cookies, CSRF, org switching)."""

from fastapi import APIRouter, Depends, Query, Request, Response
from fastapi.responses import RedirectResponse
from sqlalchemy.orm import Session

from app.auth.dependencies import get_current_context, verify_csrf
from app.auth.oauth import (
    OAuthIdentity,
    build_authorization_url,
    exchange_code_for_identity,
    parse_and_verify_state,
)
from app.auth.schemas import (
    AuthUserResponse,
    DevLoginRequest,
    LogoutResponse,
    MembershipSummary,
    SwitchOrgRequest,
    TeamSummary,
)
from app.auth.service import (
    SecurityContext,
    create_user_session,
    load_user_profile_memberships,
    revoke_session,
    switch_active_organisation,
    upsert_user_from_identity,
)
from app.core.config import Settings, get_settings
from app.core.database import get_db
from app.core.errors import PermissionDeniedError, ValidationFailedError

router = APIRouter(prefix="/api/auth", tags=["auth"])


def _set_auth_cookies(
    response: Response,
    *,
    raw_session_token: str,
    raw_csrf_token: str,
    settings: Settings,
) -> None:
    max_age = settings.session_ttl_hours * 3600
    response.set_cookie(
        key=settings.session_cookie_name,
        value=raw_session_token,
        max_age=max_age,
        httponly=True,
        secure=settings.session_cookie_secure,
        samesite="lax",
        path="/",
    )
    # CSRF cookie is intentionally readable by JS so the SPA mirrors it in X-CSRF-Token header
    response.set_cookie(
        key=settings.csrf_cookie_name,
        value=raw_csrf_token,
        max_age=max_age,
        httponly=False,
        secure=settings.session_cookie_secure,
        samesite="lax",
        path="/",
    )


def _clear_auth_cookies(response: Response, settings: Settings) -> None:
    response.delete_cookie(key=settings.session_cookie_name, path="/")
    response.delete_cookie(key=settings.csrf_cookie_name, path="/")


@router.get("/config")
def get_auth_config(settings: Settings = Depends(get_settings)) -> dict[str, bool]:
    """Expose non-sensitive auth provider availability flags for the login screen."""
    return {
        "google_enabled": bool(settings.google_client_id and settings.google_client_secret),
        "entra_enabled": bool(
            settings.entra_tenant_id
            and settings.entra_client_id
            and settings.entra_client_secret
        ),
        "dev_auth_enabled": bool(
            settings.enable_dev_auth and settings.nexus_env in {"development", "test"}
        ),
    }


@router.get("/login/{provider}")
def initiate_oauth_login(
    provider: str,
    return_to: str = Query(default="/"),
    settings: Settings = Depends(get_settings),
) -> RedirectResponse:
    """Redirect browser to Google OAuth or Microsoft Entra ID authorization endpoint."""
    auth_url, _nonce = build_authorization_url(provider, settings, return_to=return_to)
    return RedirectResponse(url=auth_url, status_code=302)


@router.get("/callback")
def oauth_callback(
    request: Request,
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    error: str | None = Query(default=None),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> RedirectResponse:
    """Validate OAuth callback, upsert user, create server-side session, redirect to SPA."""
    if error:
        raise ValidationFailedError(f"OAuth sign-in was cancelled or failed: {error}")
    if not code or not state:
        raise ValidationFailedError("Missing required OAuth callback parameters (code/state).")

    state_payload = parse_and_verify_state(state, settings)
    identity = exchange_code_for_identity(
        provider=state_payload["p"],
        code=code,
        code_verifier=state_payload["v"],
        settings=settings,
    )
    user = upsert_user_from_identity(db, identity)
    created = create_user_session(
        db,
        user=user,
        settings=settings,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("User-Agent"),
    )

    redirect_target = f"{settings.app_base_url.rstrip('/')}{state_payload.get('r', '/')}"
    response = RedirectResponse(url=redirect_target, status_code=302)
    _set_auth_cookies(
        response,
        raw_session_token=created.raw_session_token,
        raw_csrf_token=created.raw_csrf_token,
        settings=settings,
    )
    return response


@router.get("/me", response_model=AuthUserResponse)
def get_me(
    ctx: SecurityContext = Depends(get_current_context),
    db: Session = Depends(get_db),
) -> AuthUserResponse:
    """Return authenticated user profile, memberships, active org/role, and teams."""
    memberships, teams = load_user_profile_memberships(db, ctx.user, ctx.active_organisation_id)
    return AuthUserResponse(
        id=ctx.user.id,
        email=ctx.user.email,
        full_name=ctx.user.full_name,
        avatar_url=ctx.user.avatar_url,
        auth_provider=ctx.user.auth_provider,
        is_platform_admin=ctx.user.is_platform_admin,
        active_organisation_id=ctx.active_organisation_id,
        active_role=ctx.active_role,
        memberships=[MembershipSummary(**m) for m in memberships],
        teams=[TeamSummary(**t) for t in teams],
        last_login_at=ctx.user.last_login_at,
    )


@router.post("/logout", response_model=LogoutResponse)
def logout(
    request: Request,
    response: Response,
    _ctx: SecurityContext = Depends(verify_csrf),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> LogoutResponse:
    """Revoke server-side session record and clear session/CSRF cookies."""
    revoke_session(db, request.cookies.get(settings.session_cookie_name))
    _clear_auth_cookies(response, settings)
    return LogoutResponse()


@router.post("/switch-org", response_model=AuthUserResponse)
def switch_org(
    payload: SwitchOrgRequest,
    ctx: SecurityContext = Depends(verify_csrf),
    db: Session = Depends(get_db),
) -> AuthUserResponse:
    """Switch active organisation context after strict server-side membership check."""
    switch_active_organisation(db, ctx=ctx, target_org_id=payload.organisation_id)
    memberships, teams = load_user_profile_memberships(db, ctx.user, payload.organisation_id)
    active_role = "ADMIN" if ctx.is_platform_admin else next(
        (m["role"] for m in memberships if m["organisation_id"] == payload.organisation_id),
        None,
    )
    return AuthUserResponse(
        id=ctx.user.id,
        email=ctx.user.email,
        full_name=ctx.user.full_name,
        avatar_url=ctx.user.avatar_url,
        auth_provider=ctx.user.auth_provider,
        is_platform_admin=ctx.user.is_platform_admin,
        active_organisation_id=payload.organisation_id,
        active_role=active_role,
        memberships=[MembershipSummary(**m) for m in memberships],
        teams=[TeamSummary(**t) for t in teams],
        last_login_at=ctx.user.last_login_at,
    )


@router.post("/dev-login", response_model=AuthUserResponse)
def dev_login(
    payload: DevLoginRequest,
    request: Request,
    response: Response,
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> AuthUserResponse:
    """Strictly gated local-development-only sign-in endpoint (disabled in staging/prod)."""
    if not settings.enable_dev_auth or settings.nexus_env not in {"development", "test"}:
        raise PermissionDeniedError("Development login is disabled in this environment.")

    identity = OAuthIdentity(
        provider="google",
        subject=f"dev-{payload.email.lower()}",
        email=payload.email.lower(),
        full_name=payload.full_name,
        avatar_url=None,
    )
    user = upsert_user_from_identity(db, identity)
    created = create_user_session(
        db,
        user=user,
        settings=settings,
        ip_address=request.client.host if request.client else None,
        user_agent=request.headers.get("User-Agent"),
    )
    _set_auth_cookies(
        response,
        raw_session_token=created.raw_session_token,
        raw_csrf_token=created.raw_csrf_token,
        settings=settings,
    )
    memberships, _ = load_user_profile_memberships(db, user, None)
    active_org_id = memberships[0]["organisation_id"] if memberships else None
    memberships, teams = load_user_profile_memberships(db, user, active_org_id)
    return AuthUserResponse(
        id=user.id,
        email=user.email,
        full_name=user.full_name,
        avatar_url=user.avatar_url,
        auth_provider=user.auth_provider,
        is_platform_admin=user.is_platform_admin,
        active_organisation_id=active_org_id,
        active_role=memberships[0]["role"] if memberships else None,
        memberships=[MembershipSummary(**m) for m in memberships],
        teams=[TeamSummary(**t) for t in teams],
        last_login_at=user.last_login_at,
    )
