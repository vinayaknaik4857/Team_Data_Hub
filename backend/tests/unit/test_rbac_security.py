"""Security verification tests for RBAC PermissionPolicy and unauthenticated access."""

import uuid

import pytest
from app.auth.models import User, UserSession
from app.auth.permissions import allowed_team_filter, can_access_team
from app.auth.service import SecurityContext
from app.core.database import get_db
from app.main import create_app
from fastapi.testclient import TestClient


def _make_ctx(
    role: str, team_ids: list[uuid.UUID], *, platform_admin: bool = False
) -> SecurityContext:
    user = User(
        id=uuid.uuid4(),
        email="user@example.com",
        full_name="Test User",
        auth_provider="google",
        auth_subject="sub-1",
        is_platform_admin=platform_admin,
    )
    sess = UserSession(
        id=uuid.uuid4(),
        user_id=user.id,
        active_organisation_id=uuid.uuid4(),
        token_hash="a" * 64,
        csrf_token_hash="b" * 64,
    )
    return SecurityContext(
        user=user,
        session=sess,
        active_organisation_id=sess.active_organisation_id,
        active_role=role,
        team_ids=team_ids,
    )


@pytest.mark.unit
@pytest.mark.security
def test_team_access_enforcement_across_roles() -> None:
    team_a = uuid.uuid4()
    team_b = uuid.uuid4()

    member = _make_ctx("MEMBER", [team_a])
    assert can_access_team(member, team_a) is True
    assert can_access_team(member, team_b) is False
    assert allowed_team_filter(member) == [team_a]

    manager = _make_ctx("MANAGER", [team_a])
    assert can_access_team(manager, team_a) is True
    assert can_access_team(manager, team_b) is False

    admin = _make_ctx("ADMIN", [])
    assert can_access_team(admin, team_b) is True
    assert allowed_team_filter(admin) is None


@pytest.mark.unit
@pytest.mark.security
@pytest.mark.parametrize(
    "method,path",
    [
        ("GET", "/api/organisations"),
        ("GET", "/api/teams"),
        ("GET", "/api/users"),
        ("GET", "/api/integrations"),
        ("GET", "/api/sync/jobs"),
        ("GET", "/api/data/raw"),
        ("GET", "/api/analytics/overview"),
        ("GET", "/api/graph/entities"),
        ("GET", "/api/quality/overview"),
        ("GET", "/api/audit"),
        ("GET", "/api/security/runs"),
    ],
)
def test_all_protected_endpoints_reject_unauthenticated_requests(method: str, path: str) -> None:
    app = create_app()
    app.dependency_overrides[get_db] = lambda: (yield None)
    client = TestClient(app)
    resp = client.request(method, path)
    assert resp.status_code == 401
