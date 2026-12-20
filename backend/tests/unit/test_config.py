"""Phase 1 unit tests for Settings production safety guardrails."""

import pytest
from app.core.config import Settings
from cryptography.fernet import Fernet
from pydantic import ValidationError


@pytest.mark.unit
def test_production_rejects_dev_auth() -> None:
    with pytest.raises(ValidationError, match="ENABLE_DEV_AUTH"):
        Settings(
            nexus_env="production",
            enable_dev_auth=True,
            session_cookie_secure=True,
            session_secret="a" * 40,
            credential_encryption_key=Fernet.generate_key().decode(),
        )


@pytest.mark.unit
def test_production_rejects_insecure_cookie_and_weak_secret() -> None:
    with pytest.raises(ValidationError, match="SESSION_COOKIE_SECURE"):
        Settings(
            _env_file=None,
            nexus_env="production",
            enable_dev_auth=False,
            session_cookie_secure=False,
            session_secret="a" * 40,
            credential_encryption_key=Fernet.generate_key().decode(),
        )

    with pytest.raises(ValidationError, match="SESSION_SECRET"):
        Settings(
            _env_file=None,
            nexus_env="staging",
            enable_dev_auth=False,
            session_cookie_secure=True,
            session_secret="short-secret",
            credential_encryption_key=Fernet.generate_key().decode(),
        )


@pytest.mark.unit
def test_production_valid_config_passes() -> None:
    s = Settings(
        _env_file=None,
        nexus_env="production",
        enable_dev_auth=False,
        session_cookie_secure=True,
        session_secret="x" * 48,
        credential_encryption_key=Fernet.generate_key().decode(),
    )
    assert s.is_production is True
