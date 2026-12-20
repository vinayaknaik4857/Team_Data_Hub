"""Connector registry mapping provider names to BaseConnector implementations."""

from app.core.errors import ValidationFailedError
from app.integrations.base import BaseConnector
from app.integrations.github import GitHubConnector
from app.integrations.jira import JiraConnector
from app.integrations.slack import SlackConnector

CONNECTOR_REGISTRY: dict[str, type[BaseConnector]] = {
    "github": GitHubConnector,
    "jira": JiraConnector,
    "slack": SlackConnector,
}


def get_connector(provider: str) -> BaseConnector:
    cls = CONNECTOR_REGISTRY.get(provider.lower())
    if cls is None:
        raise ValidationFailedError(f"Unsupported provider connector: '{provider}'.")
    return cls()
