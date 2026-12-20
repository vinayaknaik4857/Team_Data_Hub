"""Centralised backend RBAC PermissionPolicy and FastAPI authorization dependencies."""

import uuid
from collections.abc import Callable

from fastapi import Depends

from app.auth.dependencies import require_active_org, verify_csrf
from app.auth.service import SecurityContext
from app.core.errors import PermissionDeniedError
from app.organisations.models import OrgRole


def require_platform_admin(
    ctx: SecurityContext = Depends(verify_csrf),
) -> SecurityContext:
    """Restrict endpoint strictly to platform administrators."""
    if not ctx.is_platform_admin:
        raise PermissionDeniedError("Platform administrator privileges are required.")
    return ctx


def require_roles(*allowed_roles: OrgRole) -> Callable[..., SecurityContext]:
    """Return a FastAPI dependency enforcing role membership in the active organisation."""
    allowed_values = {r.value for r in allowed_roles}

    def _checker(
        ctx: SecurityContext = Depends(require_active_org),
    ) -> SecurityContext:
        if ctx.is_platform_admin:
            return ctx
        if ctx.active_role not in allowed_values:
            raise PermissionDeniedError(
                f"Role '{ctx.active_role}' is not authorised to perform this action."
            )
        return ctx

    return _checker


def require_roles_with_csrf(*allowed_roles: OrgRole) -> Callable[..., SecurityContext]:
    """Combine CSRF verification + active org context + role check for mutating routes."""
    allowed_values = {r.value for r in allowed_roles}

    def _checker(
        ctx: SecurityContext = Depends(verify_csrf),
    ) -> SecurityContext:
        if ctx.active_organisation_id is None and not ctx.is_platform_admin:
            raise PermissionDeniedError("No active organisation membership found.")
        if ctx.is_platform_admin:
            return ctx
        if ctx.active_role not in allowed_values:
            raise PermissionDeniedError(
                f"Role '{ctx.active_role}' is not authorised to perform this action."
            )
        return ctx

    return _checker


def can_access_team(ctx: SecurityContext, team_id: uuid.UUID | None) -> bool:
    """Check whether the user may view/operate on resources belonging to `team_id`."""
    if ctx.is_platform_admin or ctx.active_role == OrgRole.ADMIN.value:
        return True
    if team_id is None:
        return False
    return team_id in set(ctx.team_ids)


def assert_team_access(ctx: SecurityContext, team_id: uuid.UUID | None) -> None:
    """Raise 403 if the current user cannot access the specified team."""
    if not can_access_team(ctx, team_id):
        raise PermissionDeniedError("You do not have access to this team's resources.")


def allowed_team_filter(ctx: SecurityContext) -> list[uuid.UUID] | None:
    """Return list of allowed team UUIDs, or None when user has org-wide visibility (ADMIN)."""
    if ctx.is_platform_admin or ctx.active_role == OrgRole.ADMIN.value:
        return None
    return list(ctx.team_ids)
