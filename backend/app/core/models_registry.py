"""Central import registry so Alembic and SQLAlchemy metadata include every domain model."""

from app.audit.models import AiQueryLog, AuditLog, NotificationEvent, SecurityTestRun
from app.auth.models import User, UserSession
from app.core.database import Base
from app.graph.models import (
    GraphEntity,
    GraphRelationship,
    ProjectRepoMapping,
    ProviderUserMapping,
)
from app.ingestion.models import RawRecord
from app.integrations.models import ProviderConnection, SyncJob, SyncJobEvent
from app.organisations.models import Organisation, OrganisationMembership, Team, TeamMembership
from app.processing.models import Activity, ProcessedRecord, Project, Task
from app.quality.models import DataLineage, DataQualityMetric

__all__ = [
    "Base",
    "User",
    "UserSession",
    "Organisation",
    "OrganisationMembership",
    "Team",
    "TeamMembership",
    "ProviderConnection",
    "SyncJob",
    "SyncJobEvent",
    "RawRecord",
    "ProcessedRecord",
    "Project",
    "Task",
    "Activity",
    "GraphEntity",
    "GraphRelationship",
    "ProviderUserMapping",
    "ProjectRepoMapping",
    "DataQualityMetric",
    "DataLineage",
    "AuditLog",
    "NotificationEvent",
    "AiQueryLog",
    "SecurityTestRun",
]
