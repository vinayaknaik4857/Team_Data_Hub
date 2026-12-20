"""SQLAlchemy 2.0 engine, declarative base, mixins, and transaction-scoped PostgreSQL RLS."""

import uuid
from collections.abc import Generator
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Engine, create_engine, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column, sessionmaker

from app.core.config import get_settings


class Base(DeclarativeBase):
    """Base declarative class shared by all NEXUS SQLAlchemy models."""


class UUIDPrimaryKeyMixin:
    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        server_default=text("gen_random_uuid()"),
    )


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )


_engine: Engine | None = None
_session_factory: sessionmaker[Session] | None = None
_ai_engine: Engine | None = None


def get_engine() -> Engine:
    """Lazily initialize pooled runtime PostgreSQL engine (uses nexus_app role)."""
    global _engine
    if _engine is None:
        settings = get_settings()
        _engine = create_engine(
            settings.database_url,
            pool_size=settings.db_pool_size,
            max_overflow=settings.db_max_overflow,
            pool_recycle=settings.db_pool_recycle_seconds,
            pool_pre_ping=True,
            future=True,
        )
    return _engine


def get_session_factory() -> sessionmaker[Session]:
    global _session_factory
    if _session_factory is None:
        _session_factory = sessionmaker(
            bind=get_engine(),
            autoflush=False,
            autocommit=False,
            expire_on_commit=False,
        )
    return _session_factory


def get_ai_engine() -> Engine:
    """Dedicated read-only engine connected as nexus_ai_ro (strict timeout + read-only)."""
    global _ai_engine
    if _ai_engine is None:
        settings = get_settings()
        _ai_engine = create_engine(
            settings.ai_readonly_database_url,
            pool_size=5,
            max_overflow=5,
            pool_pre_ping=True,
            future=True,
        )
    return _ai_engine


def set_rls_context(
    session: Session,
    *,
    organisation_id: uuid.UUID | None,
    user_id: uuid.UUID | None = None,
    is_platform_admin: bool = False,
    role: str | None = None,
    team_ids: list[uuid.UUID] | None = None,
) -> None:
    """Apply transaction-local PostgreSQL session settings consumed by RLS policies.

    CRITICAL: Uses `set_config(..., true)` (equivalent to `SET LOCAL`) so settings
    never leak across pooled connections after the transaction commits or rolls back.
    """
    params: dict[str, Any] = {
        "org_id": str(organisation_id) if organisation_id else "",
        "user_id": str(user_id) if user_id else "",
        "is_admin": "true" if is_platform_admin else "false",
        "role": role or "",
        "team_ids": ",".join(str(t) for t in (team_ids or [])),
    }
    session.execute(
        text(
            """
            SELECT
                set_config('app.current_org_id', :org_id, true),
                set_config('app.current_user_id', :user_id, true),
                set_config('app.is_platform_admin', :is_admin, true),
                set_config('app.current_role', :role, true),
                set_config('app.current_team_ids', :team_ids, true)
            """
        ),
        params,
    )


def get_db() -> Generator[Session, None, None]:
    """Yield a transactional SQLAlchemy session with RLS context initially blank (fail-closed)."""
    session = get_session_factory()()
    try:
        set_rls_context(session, organisation_id=None, is_platform_admin=False)
        yield session
        session.commit()
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


def check_database_ready() -> tuple[bool, str | None]:
    """Execute lightweight connectivity probe for /api/ready."""
    try:
        with get_engine().connect() as conn:
            conn.execute(text("SELECT 1"))
        return True, None
    except Exception as exc:  # pragma: no cover - requires live DB failure
        return False, str(exc)
