"""Phase 1 unit tests for Google & Entra OAuth 2.0 + PKCE helpers."""

from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from app.auth.oauth import (
    build_authorization_url,
    exchange_code_for_identity,
    parse_and_verify_state,
)
from app.core.config import Settings
from app.core.errors import ConfigurationError, ValidationFailedError


def _oauth_settings() -> Settings:
    return Settings(
        nexus_env="test",
        google_client_id="google-cid",
        google_client_secret="google-secret",
        entra_tenant_id="tenant-123",
        entra_client_id="entra-cid",
        entra_client_secret="entra-secret",
        session_secret="s" * 40,
    )


@pytest.mark.unit
def test_google_authorize_url_includes_pkce_and_open_redirect_guard() -> None:
    settings = _oauth_settings()
    url, _ = build_authorization_url("google", settings, return_to="//evil.example.com")
    parsed = urlparse(url)
    qs = parse_qs(parsed.query)
    assert parsed.netloc == "accounts.google.com"
    assert qs["code_challenge_method"] == ["S256"]
    assert len(qs["code_challenge"][0]) >= 43
    state_payload = parse_and_verify_state(qs["state"][0], settings)
    assert state_payload["r"] == "/"  # Open redirect stripped to safe root path


@pytest.mark.unit
def test_entra_authorize_url_uses_tenant_endpoint() -> None:
    settings = _oauth_settings()
    url, _ = build_authorization_url("entra", settings, return_to="/graph")
    parsed = urlparse(url)
    assert "tenant-123" in parsed.path
    assert "access_type" not in parse_qs(parsed.query)


@pytest.mark.unit
def test_unconfigured_provider_fails_cleanly() -> None:
    settings = Settings(nexus_env="test", google_client_id="", google_client_secret="")
    with pytest.raises(ConfigurationError):
        build_authorization_url("google", settings)


@pytest.mark.unit
def test_exchange_code_for_identity_google_success_and_unverified_rejected() -> None:
    settings = _oauth_settings()

    def ok_handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "tok_abc"})
        return httpx.Response(
            200,
            json={
                "sub": "10987654321",
                "email": "Alice@Example.com",
                "email_verified": True,
                "name": "Alice Engineer",
                "picture": "https://example.com/a.png",
            },
        )

    with httpx.Client(transport=httpx.MockTransport(ok_handler)) as client:
        identity = exchange_code_for_identity(
            provider="google",
            code="auth-code",
            code_verifier="v" * 50,
            settings=settings,
            http_client=client,
        )
    assert identity.email == "alice@example.com"
    assert identity.subject == "10987654321"

    def unverified_handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "oauth2.googleapis.com":
            return httpx.Response(200, json={"access_token": "tok_abc"})
        return httpx.Response(
            200,
            json={"sub": "109", "email": "bob@example.com", "email_verified": False},
        )

    with httpx.Client(transport=httpx.MockTransport(unverified_handler)) as client:
        with pytest.raises(ValidationFailedError, match="not verified"):
            exchange_code_for_identity(
                provider="google",
                code="auth-code",
                code_verifier="v" * 50,
                settings=settings,
                http_client=client,
            )


@pytest.mark.unit
def test_exchange_code_for_identity_entra_falls_back_to_id_token_email() -> None:
    import base64
    import json

    settings = _oauth_settings()
    claims = {
        "sub": "entra-sub-1",
        "preferred_username": "User@Tenant.onmicrosoft.com",
        "name": "Entra User",
    }
    encoded_claims = base64.urlsafe_b64encode(json.dumps(claims).encode()).decode().rstrip("=")
    fake_id_token = f"hdr.{encoded_claims}.sig"

    def entra_handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "login.microsoftonline.com":
            return httpx.Response(
                200,
                json={"access_token": "tok_entra", "id_token": fake_id_token},
            )
        # Graph /oidc/userinfo omits `email` for accounts without a mail attribute
        return httpx.Response(200, json={"sub": "entra-sub-1", "name": "Entra User"})

    with httpx.Client(transport=httpx.MockTransport(entra_handler)) as client:
        identity = exchange_code_for_identity(
            provider="entra",
            code="auth-code",
            code_verifier="v" * 50,
            settings=settings,
            http_client=client,
        )
    assert identity.email == "user@tenant.onmicrosoft.com"
    assert identity.subject == "entra-sub-1"
    assert identity.full_name == "Entra User"
