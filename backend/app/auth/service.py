"""Backend-managed session lifecycle and user upsert services."""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.models import User, UserSession
from app.auth.oauth import OAuthIdentity
from app.core.config import Settings
from app.core.crypto import generate_opaque_token, hash_token
from app.core.database import set_rls_context
from app.core.errors import AuthenticationError, PermissionDeniedError
from app.organisations.models import (
    Organisation,
    OrganisationMembership,
    Team,
    TeamMembership,
)


@dataclass(frozen=True)
class CreatedSession:
    session_id: uuid.UUID
    raw_session_token: str
    raw_csrf_token: str
    expires_at: datetime


@dataclass(frozen=True)
class SecurityContext:
    user: User
    session: UserSession
    active_organisation_id: uuid.UUID | None
    active_role: str | None
    team_ids: list[uuid.UUID]

    @property
    def is_platform_admin(self) -> bool:
        return bool(self.user.is_platform_admin)


def upsert_user_from_identity(db: Session, identity: OAuthIdentity) -> User:
    """Find existing user by (provider, subject) or email, otherwise create."""
    user = db.execute(
        select(User).where(
            User.auth_provider == identity.provider,
            User.auth_subject == identity.subject,
        )
    ).scalar_one_or_none()

    if user is None:
        user = db.execute(select(User).where(User.email == identity.email)).scalar_one_or_none()
        if user is not None:
            user.auth_provider = identity.provider
            user.auth_subject = identity.subject

    now = datetime.now(UTC)
    if user is None:
        user = User(
            email=identity.email,
            full_name=identity.full_name,
            avatar_url=identity.avatar_url,
            auth_provider=identity.provider,
            auth_subject=identity.subject,
            last_login_at=now,
        )
        db.add(user)
        db.flush()
    else:
        user.full_name = identity.full_name
        if identity.avatar_url:
            user.avatar_url = identity.avatar_url
        user.last_login_at = now
        db.flush()

    return user


def _resolve_initial_org(db: Session, user: User) -> uuid.UUID | None:
    """Pick the user's first active organisation membership as default active org."""
    set_rls_context(db, organisation_id=None, user_id=user.id, is_platform_admin=True)
    try:
        membership = db.execute(
            select(OrganisationMembership)
            .where(
                OrganisationMembership.user_id == user.id,
                OrganisationMembership.status == "ACTIVE",
            )
            .order_by(OrganisationMembership.created_at.asc())
            .limit(1)
        ).scalar_one_or_none()
        if membership:
            return membership.organisation_id
        if user.is_platform_admin:
            org = db.execute(
                select(Organisation).order_by(Organisation.created_at.asc()).limit(1)
            ).scalar_one_or_none()
            return org.id if org else None
        return None
    finally:
        set_rls_context(
            db,
            organisation_id=None,
            user_id=user.id,
            is_platform_admin=user.is_platform_admin,
        )


def create_user_session(
    db: Session,
    *,
    user: User,
    settings: Settings,
    ip_address: str | None = None,
    user_agent: str | None = None,
) -> CreatedSession:
    """Persist hashed opaque session + CSRF tokens and return raw tokens once for cookies."""
    raw_session = generate_opaque_token(32)
    raw_csrf = generate_opaque_token(24)
    expires_at = datetime.now(UTC) + timedelta(hours=settings.session_ttl_hours)
    active_org_id = _resolve_initial_org(db, user)

    sess = UserSession(
        user_id=user.id,
        active_organisation_id=active_org_id,
        token_hash=hash_token(raw_session),
        csrf_token_hash=hash_token(raw_csrf),
        ip_address=ip_address,
        user_agent=(user_agent or "")[:512] or None,
        expires_at=expires_at,
    )
    db.add(sess)
    db.flush()
    return CreatedSession(
        session_id=sess.id,
        raw_session_token=raw_session,
        raw_csrf_token=raw_csrf,
        expires_at=expires_at,
    )


def resolve_security_context(db: Session, raw_session_token: str | None) -> SecurityContext:
    """Validate opaque session cookie and bind transaction-local PostgreSQL RLS context."""
    if not raw_session_token:
        raise AuthenticationError("Missing authentication session.")

    token_digest = hash_token(raw_session_token)
    now = datetime.now(UTC)
    sess = db.execute(
        select(UserSession).where(
            UserSession.token_hash == token_digest,
            UserSession.revoked_at.is_(None),
            UserSession.expires_at > now,
        )
    ).scalar_one_or_none()
    if sess is None:
        raise AuthenticationError("Session is invalid, revoked, or expired.")

    user = db.execute(
        select(User).where(User.id == sess.user_id, User.is_active.is_(True))
    ).scalar_one_or_none()
    if user is None:
        raise AuthenticationError("Account is disabled or does not exist.")

    active_org_id = sess.active_organisation_id
    active_role: str | None = None
    team_ids: list[uuid.UUID] = []

    if active_org_id is not None:
        # Temporarily evaluate membership under active org scope
        set_rls_context(
            db,
            organisation_id=active_org_id,
            user_id=user.id,
            is_platform_admin=user.is_platform_admin,
        )
        membership = db.execute(
            select(OrganisationMembership).where(
                OrganisationMembership.organisation_id == active_org_id,
                OrganisationMembership.user_id == user.id,
                OrganisationMembership.status == "ACTIVE",
            )
        ).scalar_one_or_none()
        if membership is not None:
            active_role = membership.role
        elif user.is_platform_admin:
            active_role = "ADMIN"
        else:
            # Membership revoked since session creation — fail closed!
            active_org_id = None

        if active_org_id is not None:
            rows = db.execute(
                select(TeamMembership.team_id).where(
                    TeamMembership.organisation_id == active_org_id,
                    TeamMembership.user_id == user.id,
                )
            ).scalars()
            team_ids = list(rows)

    # Bind final strict RLS context for the remainder of the request transaction
    set_rls_context(
        db,
        organisation_id=active_org_id,
        user_id=user.id,
        is_platform_admin=user.is_platform_admin,
        role=active_role,
        team_ids=team_ids,
    )
    return SecurityContext(
        user=user,
        session=sess,
        active_organisation_id=active_org_id,
        active_role=active_role,
        team_ids=team_ids,
    )


def revoke_session(db: Session, raw_session_token: str | None) -> None:
    if not raw_session_token:
        return
    token_digest = hash_token(raw_session_token)
    sess = db.execute(
        select(UserSession).where(
            UserSession.token_hash == token_digest,
            UserSession.revoked_at.is_(None),
        )
    ).scalar_one_or_none()
    if sess is not None:
        sess.revoked_at = datetime.now(UTC)
        db.flush()


def switch_active_organisation(
    db: Session,
    *,
    ctx: SecurityContext,
    target_org_id: uuid.UUID,
) -> None:
    """Switch active org on the current session after verifying membership or platform admin."""
    if not ctx.is_platform_admin:
        set_rls_context(db, organisation_id=target_org_id, user_id=ctx.user.id)
        membership = db.execute(
            select(OrganisationMembership).where(
                OrganisationMembership.organisation_id == target_org_id,
                OrganisationMembership.user_id == ctx.user.id,
                OrganisationMembership.status == "ACTIVE",
            )
        ).scalar_one_or_none()
        if membership is None:
            raise PermissionDeniedError("You do not belong to the requested organisation.")
    else:
        org = db.execute(
            select(Organisation).where(Organisation.id == target_org_id)
        ).scalar_one_or_none()
        if org is None:
            raise PermissionDeniedError("Requested organisation does not exist.")

    ctx.session.active_organisation_id = target_org_id
    db.flush()


def load_user_profile_memberships(
    db: Session,
    user: User,
    active_org_id: uuid.UUID | None,
) -> tuple[list[dict], list[dict]]:
    """Fetch user's org memberships & active-org team memberships for /api/auth/me."""
    set_rls_context(db, organisation_id=None, user_id=user.id, is_platform_admin=True)
    try:
        mem_rows = db.execute(
            select(
                OrganisationMembership.organisation_id,
                Organisation.name.label("organisation_name"),
                Organisation.slug.label("organisation_slug"),
                OrganisationMembership.role,
                OrganisationMembership.status,
            )
            .join(Organisation, Organisation.id == OrganisationMembership.organisation_id)
            .where(
                OrganisationMembership.user_id == user.id,
                OrganisationMembership.status == "ACTIVE",
            )
            .order_by(Organisation.name.asc())
        ).mappings()
        memberships = [dict(r) for r in mem_rows]

        teams: list[dict] = []
        if active_org_id is not None:
            team_rows = db.execute(
                select(
                    Team.id.label("team_id"),
                    Team.name.label("team_name"),
                    Team.slug.label("team_slug"),
                    TeamMembership.team_role,
                )
                .join(Team, Team.id == TeamMembership.team_id)
                .where(
                    TeamMembership.organisation_id == active_org_id,
                    TeamMembership.user_id == user.id,
                )
                .order_by(Team.name.asc())
            ).mappings()
            teams = [dict(r) for r in team_rows]

        return memberships, teams
    finally:
        set_rls_context(
            db,
            organisation_id=active_org_id,
            user_id=user.id,
            is_platform_admin=user.is_platform_admin,
        )


def restore_rls_context(
    db: Session,
    *,
    organisation_id: uuid.UUID | None,
    user: User,
    role: str | None = None,
    team_ids: list[uuid.UUID] | None = None,
) -> None:
    set_rls_context(
        db,
        organisation_id=organisation_id,
        user_id=user.id,
        is_platform_admin=user.is_platform_admin,
        role=role,
        team_ids=team_ids,
    )
