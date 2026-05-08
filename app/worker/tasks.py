from __future__ import annotations

import asyncio

from app.db.database import get_db_context
from app.dependencies import get_llm
from app.services.delivery_service import DeliveryService
from app.services.scheduler_service import SchedulerService
from app.worker.celery_app import celery_app


@celery_app.task(name="app.worker.tasks.schedule_reminders")
def schedule_reminders() -> int:
    return asyncio.run(_schedule_reminders_async())


@celery_app.task(name="app.worker.tasks.deliver_reminders")
def deliver_reminders() -> int:
    return asyncio.run(_deliver_reminders_async())


async def _schedule_reminders_async() -> int:
    async with get_db_context() as db:
        return await SchedulerService(db).run()


async def _deliver_reminders_async() -> int:
    async with get_db_context() as db:
        return await DeliveryService(db, llm=get_llm()).run()
