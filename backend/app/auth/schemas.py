"""Pydantic response and request schemas for authentication endpoints."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict, Field


class MembershipSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    organisation_id: uuid.UUID
    organisation_name: str
    organisation_slug: str
    role: str
    status: str


class TeamSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    team_id: uuid.UUID
    team_name: str
    team_slug: str
    team_role: str


class AuthUserResponse(BaseModel):
    id: uuid.UUID
    email: str = Field(..., max_length=320)
    full_name: str
    avatar_url: str | None = None
    auth_provider: str
    is_platform_admin: bool
    active_organisation_id: uuid.UUID | None = None
    active_role: str | None = None
    memberships: list[MembershipSummary]
    teams: list[TeamSummary]
    last_login_at: datetime | None = None


class SwitchOrgRequest(BaseModel):
    organisation_id: uuid.UUID


class DevLoginRequest(BaseModel):
    email: str = Field(..., min_length=3, max_length=320, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    full_name: str = "Developer User"


class LogoutResponse(BaseModel):
    status: str = "logged_out"
