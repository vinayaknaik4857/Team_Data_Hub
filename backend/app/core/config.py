"""Application configuration validated via Pydantic Settings."""

from functools import lru_cache
from typing import Literal

from pydantic import Field, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Strongly-typed runtime settings sourced from environment variables."""

    model_config = SettingsConfigDict(
        env_file=(".env", "../.env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Runtime
    nexus_env: Literal["development", "test", "staging", "production"] = "development"
    nexus_log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "INFO"
    app_base_url: str = "http://localhost:5173"
    api_base_url: str = "http://localhost:8000"
    cors_origins: list[str] = Field(default_factory=lambda: ["http://localhost:5173"])

    # Database (PostgreSQL 16)
    database_url: str = (
        "postgresql+psycopg://nexus_app:nexus_app_dev_password@localhost:5432/nexus"
    )
    migration_database_url: str = (
        "postgresql+psycopg://nexus_owner:nexus_owner_dev_password@localhost:5432/nexus"
    )
    ai_readonly_database_url: str = (
        "postgresql+psycopg://nexus_ai_ro:nexus_ai_ro_dev_password@localhost:5432/nexus"
    )
    db_pool_size: int = Field(default=15, ge=1, le=100)
    db_max_overflow: int = Field(default=15, ge=0, le=100)
    db_pool_recycle_seconds: int = 1800

    # Redis & Celery
    redis_url: str = "redis://localhost:6379/0"
    celery_broker_url: str = "redis://localhost:6379/0"
    celery_result_backend: str = "redis://localhost:6379/1"

    # Security & sessions
    session_secret: str = "dev-insecure-session-secret-change-in-production-000"  # noqa: S105
    session_cookie_name: str = "nexus_session"
    session_cookie_secure: bool = False
    session_ttl_hours: int = Field(default=24, ge=1, le=720)
    csrf_cookie_name: str = "nexus_csrf"
    credential_encryption_key: str = ""
    credential_key_id: str = "v1"
    enable_dev_auth: bool = False

    # OAuth Identity Providers
    google_client_id: str = ""
    google_client_secret: str = ""
    google_redirect_uri: str = "http://localhost:8000/api/auth/callback"

    entra_tenant_id: str = ""
    entra_client_id: str = ""
    entra_client_secret: str = ""
    entra_redirect_uri: str = "http://localhost:8000/api/auth/callback"

    # External Data Provider OAuth (Phase 3)
    github_client_id: str = ""
    github_client_secret: str = ""
    github_redirect_uri: str = "http://localhost:8000/api/integrations/github/callback"

    jira_client_id: str = ""
    jira_client_secret: str = ""
    jira_redirect_uri: str = "http://localhost:8000/api/integrations/jira/callback"

    slack_client_id: str = ""
    slack_client_secret: str = ""
    slack_redirect_uri: str = "http://localhost:8000/api/integrations/slack/callback"

    # Optional LLM API (Phase 8)
    llm_provider: Literal["none", "gemini", "openai", "anthropic"] = "none"
    gemini_api_key: str = ""
    openai_api_key: str = ""
    anthropic_api_key: str = ""
    llm_model: str = ""

    # CI Security Test Ingestion (Phase 9)
    security_ingest_token: str = ""

    @model_validator(mode="after")
    def enforce_production_safety(self) -> "Settings":
        """Fail fast on insecure configurations outside development/test."""
        if self.nexus_env in {"staging", "production"}:
            if self.enable_dev_auth:
                raise ValueError("ENABLE_DEV_AUTH must be false in staging/production.")
            if not self.session_cookie_secure:
                raise ValueError("SESSION_COOKIE_SECURE must be true in staging/production.")
            if (
                len(self.session_secret) < 32
                or self.session_secret.startswith("dev-insecure")
                or self.session_secret.startswith("change-me")
            ):
                raise ValueError("SESSION_SECRET must be a strong >=32-char secret in production.")
            if not self.credential_encryption_key:
                raise ValueError("CREDENTIAL_ENCRYPTION_KEY is required in staging/production.")
        return self

    @property
    def is_production(self) -> bool:
        return self.nexus_env == "production"


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached singleton Settings instance."""
    return Settings()
