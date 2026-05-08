from __future__ import annotations

from celery import Celery
from celery.schedules import crontab

from app.config import settings


celery_app = Celery(
    "assistant",
    broker=settings.CELERY_BROKER_URL,
)
celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="UTC",
    enable_utc=True,
    broker_connection_retry_on_startup=True,
)

celery_app.conf.beat_schedule = {
    "schedule-reminders": {
        "task": "app.worker.tasks.schedule_reminders",
        "schedule": crontab(minute=0),
    },
    "deliver-reminders": {
        "task": "app.worker.tasks.deliver_reminders",
        "schedule": crontab(minute="*/15"),
    },
}

celery_app.autodiscover_tasks(["app.worker"])
