"""Celery application and Beat schedule configuration."""

from celery import Celery
from celery.schedules import crontab

from app.core.config import get_settings

settings = get_settings()

celery_app = Celery(
    "nexus",
    broker=settings.celery_broker_url,
    backend=settings.celery_result_backend,
    include=["app.workers.tasks"],
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
    task_acks_late=True,
    worker_prefetch_multiplier=1,
    beat_schedule={
        "sync-github-every-15m": {
            "task": "app.workers.tasks.dispatch_due_syncs",
            "schedule": crontab(minute="*/15"),
            "args": ("github",),
        },
        "sync-jira-every-15m": {
            "task": "app.workers.tasks.dispatch_due_syncs",
            "schedule": crontab(minute="*/15"),
            "args": ("jira",),
        },
        "sync-slack-every-30m": {
            "task": "app.workers.tasks.dispatch_due_syncs",
            "schedule": crontab(minute="*/30"),
            "args": ("slack",),
        },
    },
)
