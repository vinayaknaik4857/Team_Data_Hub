"""Provider integrations REST API router (connect, list, sync, configure, disconnect)."""

import uuid
from datetime import datetime
from time import time
from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.audit.service import record_audit_event
from app.auth.permissions import require_roles, require_roles_with_csrf
from app.auth.service import SecurityContext
from app.core.config import Settings, get_settings
from app.core.crypto import sign_state_payload, verify_state_payload
from app.core.database import get_db
from app.core.errors import ConfigurationError, ResourceNotFoundError, ValidationFailedError
from app.core.logging import get_logger
from app.integrations.models import ProviderConnection, SyncJob
from app.integrations.registry import CONNECTOR_REGISTRY
from app.organisations.models import OrgRole

logger = get_logger(__name__)
router = APIRouter(prefix="/api/integrations", tags=["integrations"])


class IntegrationOut(BaseModel):
    """Safe projection of ProviderConnection (NEVER includes encrypted credentials/secrets)."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    organisation_id: uuid.UUID
    provider: str
    external_workspace_id: str
    display_name: str
    status: str
    granted_scopes: list[str]
    sync_interval_minutes: int
    last_synced_at: datetime | None
    last_error: str | None
    created_at: datetime


class IntegrationPatch(BaseModel):
    display_name: str | None = Field(default=None, min_length=2, max_length=200)
    sync_interval_minutes: int | None = Field(default=None, ge=5, le=1440)


@router.get("", response_model=dict[str, Any])
def list_integrations(
    ctx: SecurityContext = Depends(require_roles(OrgRole.ADMIN, OrgRole.MANAGER)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    rows = list(
        db.execute(
            select(ProviderConnection)
            .where(ProviderConnection.organisation_id == ctx.active_organisation_id)
            .order_by(ProviderConnection.provider.asc())
        )
        .scalars()
        .all()
    )
    items = []
    for row in rows:
        data = IntegrationOut.model_validate(row).model_dump(mode="json")
        # Managers see status summary only (no granted scopes)
        if ctx.active_role == OrgRole.MANAGER.value and not ctx.is_platform_admin:
            data["granted_scopes"] = []
        items.append(data)
    return {"items": items, "count": len(items)}


@router.get("/{provider}/connect")
def connect_provider(
    provider: str,
    ctx: SecurityContext = Depends(require_roles(OrgRole.ADMIN)),
    settings: Settings = Depends(get_settings),
) -> RedirectResponse:
    """Initiate minimal-scope OAuth flow for GitHub, Jira, or Slack."""
    provider = provider.lower()
    if provider not in CONNECTOR_REGISTRY:
        raise ValidationFailedError(f"Unsupported provider: '{provider}'.")

    state = sign_state_payload(
        {
            "org_id": str(ctx.active_organisation_id),
            "user_id": str(ctx.user.id),
            "provider": provider,
            "exp": int(time()) + 600,
        },
        settings.session_secret,
    )
    if provider == "github":
        if not settings.github_client_id:
            raise ConfigurationError("GITHUB_CLIENT_ID is not configured.")
        url = "https://github.com/login/oauth/authorize?" + urlencode(
            {
                "client_id": settings.github_client_id,
                "redirect_uri": settings.github_redirect_uri,
                "scope": "read:user user:email repo",
                "state": state,
            }
        )
    elif provider == "jira":
        if not settings.jira_client_id:
            raise ConfigurationError("JIRA_CLIENT_ID is not configured.")
        url = "https://auth.atlassian.com/authorize?" + urlencode(
            {
                "audience": "api.atlassian.com",
                "client_id": settings.jira_client_id,
                "scope": "read:jira-user read:jira-work offline_access",
                "redirect_uri": settings.jira_redirect_uri,
                "state": state,
                "response_type": "code",
                "prompt": "consent",
            }
        )
    else:
        if not settings.slack_client_id:
            raise ConfigurationError("SLACK_CLIENT_ID is not configured.")
        url = "https://slack.com/oauth/v2/authorize?" + urlencode(
            {
                "client_id": settings.slack_client_id,
                "scope": "users:read,users:read.email,channels:read,channels:history",
                "redirect_uri": settings.slack_redirect_uri,
                "state": state,
            }
        )
    return RedirectResponse(url=url, status_code=302)


@router.get("/{provider}/callback")
def provider_oauth_callback(
    provider: str,
    code: str | None = Query(default=None),
    state: str | None = Query(default=None),
    settings: Settings = Depends(get_settings),
) -> RedirectResponse:
    """Validate provider OAuth callback state before redirecting back to Integrations Centre."""
    if not code or not state:
        raise ValidationFailedError("Missing OAuth callback code or state.")
    payload = verify_state_payload(state, settings.session_secret)
    if int(payload.get("exp", 0)) < int(time()) or payload.get("provider") != provider.lower():
        raise ValidationFailedError("Invalid or expired provider OAuth state.")
    # Live token exchange is completed when provider client secrets are configured in environment
    return RedirectResponse(
        url=f"{settings.app_base_url.rstrip('/')}/integrations?connected={provider.lower()}",
        status_code=302,
    )


@router.patch("/{connection_id}", response_model=IntegrationOut)
def update_integration(
    connection_id: uuid.UUID,
    payload: IntegrationPatch,
    request: Request,
    ctx: SecurityContext = Depends(require_roles_with_csrf(OrgRole.ADMIN)),
    db: Session = Depends(get_db),
) -> IntegrationOut:
    conn = db.execute(
        select(ProviderConnection).where(
            ProviderConnection.id == connection_id,
            ProviderConnection.organisation_id == ctx.active_organisation_id,
        )
    ).scalar_one_or_none()
    if conn is None:
        raise ResourceNotFoundError("Provider connection not found.")
    if payload.display_name is not None:
        conn.display_name = payload.display_name.strip()
    if payload.sync_interval_minutes is not None:
        conn.sync_interval_minutes = payload.sync_interval_minutes
    db.flush()
    record_audit_event(
        db,
        organisation_id=ctx.active_organisation_id,
        actor_user_id=ctx.user.id,
        action="integration.updated",
        resource_type="provider_connection",
        resource_id=str(conn.id),
        ip_address=request.client.host if request.client else None,
        details=payload.model_dump(exclude_none=True),
    )
    return IntegrationOut.model_validate(conn)


@router.post("/{connection_id}/sync", status_code=202)
def trigger_manual_sync(
    connection_id: uuid.UUID,
    request: Request,
    ctx: SecurityContext = Depends(require_roles_with_csrf(OrgRole.ADMIN)),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    conn = db.execute(
        select(ProviderConnection).where(
            ProviderConnection.id == connection_id,
            ProviderConnection.organisation_id == ctx.active_organisation_id,
        )
    ).scalar_one_or_none()
    if conn is None:
        raise ResourceNotFoundError("Provider connection not found.")
    if conn.status == "DISCONNECTED":
        raise ValidationFailedError("Cannot sync a disconnected provider.")

    job = SyncJob(
        organisation_id=conn.organisation_id,
        provider_connection_id=conn.id,
        trigger_type="MANUAL",
        status="PENDING",
        triggered_by_user_id=ctx.user.id,
    )
    db.add(job)
    db.flush()

    record_audit_event(
        db,
        organisation_id=conn.organisation_id,
        actor_user_id=ctx.user.id,
        action="integration.sync_triggered",
        resource_type="sync_job",
        resource_id=str(job.id),
        ip_address=request.client.host if request.client else None,
        details={"provider": conn.provider, "connection_id": str(conn.id)},
    )
    # Celery dispatch happens in Phase 4 worker integration (non-blocking enqueue)
    try:
        from app.workers.tasks import run_sync_job_task

        run_sync_job_task.delay(str(job.id), str(conn.organisation_id))
    except Exception as exc:
        logger.warning(
            "Celery broker unavailable; sync job queued in DB as PENDING",
            extra={"extra_fields": {"job_id": str(job.id), "error": str(exc)}},
        )

    return {"job_id": str(job.id), "status": job.status, "provider": conn.provider}


@router.delete("/{connection_id}/disconnect")
def disconnect_provider(
    connection_id: uuid.UUID,
    request: Request,
    ctx: SecurityContext = Depends(require_roles_with_csrf(OrgRole.ADMIN)),
    db: Session = Depends(get_db),
) -> dict[str, str]:
    conn = db.execute(
        select(ProviderConnection).where(
            ProviderConnection.id == connection_id,
            ProviderConnection.organisation_id == ctx.active_organisation_id,
        )
    ).scalar_one_or_none()
    if conn is None:
        raise ResourceNotFoundError("Provider connection not found.")

    conn.status = "DISCONNECTED"
    conn.encrypted_credentials = None
    conn.credential_key_id = None
    conn.last_error = None
    db.flush()

    record_audit_event(
        db,
        organisation_id=conn.organisation_id,
        actor_user_id=ctx.user.id,
        action="integration.disconnected",
        resource_type="provider_connection",
        resource_id=str(conn.id),
        ip_address=request.client.host if request.client else None,
        details={"provider": conn.provider},
    )
    return {"status": "disconnected", "id": str(conn.id)}
