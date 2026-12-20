"""Phase 1 FastAPI endpoint, security header, and fail-closed auth tests."""

import pytest
from app.core.config import get_settings
from app.core.database import get_db
from app.main import create_app
from fastapi.testclient import TestClient


def _unused_db():
    yield None


@pytest.mark.unit
def test_health_endpoint_and_security_headers() -> None:
    app = create_app()
    client = TestClient(app)
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "ok"
    assert resp.headers["X-Content-Type-Options"] == "nosniff"
    assert resp.headers["X-Frame-Options"] == "DENY"
    assert resp.headers["X-Request-Id"]


@pytest.mark.unit
def test_auth_me_fails_closed_without_session_cookie() -> None:
    app = create_app()
    app.dependency_overrides[get_db] = _unused_db
    client = TestClient(app)
    resp = client.get("/api/auth/me")
    assert resp.status_code == 401
    assert resp.headers["content-type"].startswith("application/problem+json")
    body = resp.json()
    assert body["title"] == "Authentication Required"
    assert body["status"] == 401


@pytest.mark.unit
def test_dev_login_is_blocked_when_flag_disabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ENABLE_DEV_AUTH", "false")
    get_settings.cache_clear()
    try:
        app = create_app()
        app.dependency_overrides[get_db] = _unused_db
        client = TestClient(app)
        resp = client.post(
            "/api/auth/dev-login",
            json={"email": "dev@example.com", "full_name": "Dev"},
        )
        assert resp.status_code == 403
    finally:
        get_settings.cache_clear()
