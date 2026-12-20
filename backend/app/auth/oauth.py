"""OAuth 2.0 + OIDC providers (Google & Microsoft Entra ID) with PKCE S256."""

import base64
import json
from dataclasses import dataclass
from time import time
from urllib.parse import urlencode

import httpx

from app.core.config import Settings
from app.core.crypto import (
    generate_opaque_token,
    generate_pkce_pair,
    sign_state_payload,
    verify_state_payload,
)
from app.core.errors import ConfigurationError, ValidationFailedError

SUPPORTED_IDP_PROVIDERS = frozenset({"google", "entra"})
STATE_TTL_SECONDS = 600


@dataclass(frozen=True)
class OAuthIdentity:
    provider: str
    subject: str
    email: str
    full_name: str
    avatar_url: str | None


@dataclass(frozen=True)
class OAuthProviderConfig:
    provider: str
    client_id: str
    client_secret: str
    redirect_uri: str
    authorize_url: str
    token_url: str
    userinfo_url: str
    scope: str


def get_provider_config(provider: str, settings: Settings) -> OAuthProviderConfig:
    if provider == "google":
        if not settings.google_client_id or not settings.google_client_secret:
            raise ConfigurationError("Google OAuth is not configured on this server.")
        return OAuthProviderConfig(
            provider="google",
            client_id=settings.google_client_id,
            client_secret=settings.google_client_secret,
            redirect_uri=settings.google_redirect_uri,
            authorize_url="https://accounts.google.com/o/oauth2/v2/auth",
            token_url="https://oauth2.googleapis.com/token",  # noqa: S106
            userinfo_url="https://openidconnect.googleapis.com/v1/userinfo",
            scope="openid email profile",
        )
    if provider == "entra":
        if (
            not settings.entra_tenant_id
            or not settings.entra_client_id
            or not settings.entra_client_secret
        ):
            raise ConfigurationError("Microsoft Entra ID OAuth is not configured on this server.")
        base = f"https://login.microsoftonline.com/{settings.entra_tenant_id}/oauth2/v2.0"
        return OAuthProviderConfig(
            provider="entra",
            client_id=settings.entra_client_id,
            client_secret=settings.entra_client_secret,
            redirect_uri=settings.entra_redirect_uri,
            authorize_url=f"{base}/authorize",
            token_url=f"{base}/token",
            userinfo_url="https://graph.microsoft.com/oidc/userinfo",
            scope="openid email profile",
        )
    raise ValidationFailedError(f"Unsupported identity provider: '{provider}'.")


def build_authorization_url(
    provider: str,
    settings: Settings,
    *,
    return_to: str = "/",
) -> tuple[str, str]:
    """Return (authorize_url, state_nonce) with PKCE S256 and signed state."""
    cfg = get_provider_config(provider, settings)
    code_verifier, code_challenge = generate_pkce_pair()
    nonce = generate_opaque_token(16)
    safe_return = return_to if return_to.startswith("/") and not return_to.startswith("//") else "/"

    state_payload = {
        "p": provider,
        "v": code_verifier,
        "n": nonce,
        "r": safe_return,
        "exp": int(time()) + STATE_TTL_SECONDS,
    }
    signed_state = sign_state_payload(state_payload, settings.session_secret)
    params = {
        "client_id": cfg.client_id,
        "redirect_uri": cfg.redirect_uri,
        "response_type": "code",
        "scope": cfg.scope,
        "state": signed_state,
        "code_challenge": code_challenge,
        "code_challenge_method": "S256",
        "access_type": "offline",
        "prompt": "select_account",
    }
    if provider == "entra":
        params.pop("access_type", None)
    return f"{cfg.authorize_url}?{urlencode(params)}", nonce


def parse_and_verify_state(state: str, settings: Settings) -> dict:
    """Validate signature, expiration, and provider inside OAuth state."""
    payload = verify_state_payload(state, settings.session_secret)
    if int(payload.get("exp", 0)) < int(time()):
        raise ValidationFailedError("OAuth login state has expired. Please try again.")
    if payload.get("p") not in SUPPORTED_IDP_PROVIDERS:
        raise ValidationFailedError("Invalid OAuth provider inside state token.")
    if not payload.get("v"):
        raise ValidationFailedError("Missing PKCE verifier inside state token.")
    return payload


def exchange_code_for_identity(
    *,
    provider: str,
    code: str,
    code_verifier: str,
    settings: Settings,
    http_client: httpx.Client | None = None,
) -> OAuthIdentity:
    """Exchange authorization code for tokens and fetch verified OIDC user profile."""
    cfg = get_provider_config(provider, settings)
    token_data = {
        "grant_type": "authorization_code",
        "code": code,
        "redirect_uri": cfg.redirect_uri,
        "client_id": cfg.client_id,
        "client_secret": cfg.client_secret,
        "code_verifier": code_verifier,
    }

    owns_client = http_client is None
    client = http_client or httpx.Client(timeout=15.0)
    try:
        tok_resp = client.post(cfg.token_url, data=token_data)
        if tok_resp.status_code != 200:
            raise ValidationFailedError("OAuth token exchange failed with identity provider.")
        token_payload = tok_resp.json()
        access_token = token_payload.get("access_token")
        if not access_token:
            raise ValidationFailedError("Identity provider did not return an access token.")

        ui_resp = client.get(
            cfg.userinfo_url,
            headers={"Authorization": f"Bearer {access_token}"},
        )
        if ui_resp.status_code != 200:
            raise ValidationFailedError("Failed to fetch user profile from identity provider.")
        profile = ui_resp.json()
    finally:
        if owns_client:
            client.close()

    id_claims: dict = {}
    if provider == "entra":
        raw_id_token = token_payload.get("id_token")
        if isinstance(raw_id_token, str) and raw_id_token.count(".") == 2:
            try:
                seg = raw_id_token.split(".")[1]
                seg += "=" * (-len(seg) % 4)
                decoded = json.loads(base64.urlsafe_b64decode(seg).decode("utf-8"))
                if isinstance(decoded, dict):
                    id_claims = decoded
            except Exception:
                id_claims = {}

    subject = str(profile.get("sub") or id_claims.get("sub") or "").strip()
    email = str(profile.get("email") or "").strip().lower()
    if provider == "entra" and not email:
        # Graph /oidc/userinfo omits `email` when the Entra user has no mail attribute set;
        # fall back to OIDC id_token claims from the direct TLS token response.
        email = str(
            id_claims.get("email")
            or id_claims.get("preferred_username")
            or id_claims.get("upn")
            or profile.get("preferred_username")
            or ""
        ).strip().lower()
    if not subject or not email:
        raise ValidationFailedError("Identity provider profile missing required subject or email.")
    if provider == "google" and profile.get("email_verified") is False:
        raise ValidationFailedError("Google account email address is not verified.")

    full_name = str(
        profile.get("name") or id_claims.get("name") or email.split("@")[0]
    ).strip()[:200]
    avatar_url = profile.get("picture")
    return OAuthIdentity(
        provider=provider,
        subject=subject,
        email=email,
        full_name=full_name,
        avatar_url=str(avatar_url) if avatar_url else None,
    )
