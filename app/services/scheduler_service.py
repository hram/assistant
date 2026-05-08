from __future__ import annotations

from datetime import datetime, timedelta, timezone

from app.repositories import reminder_repo, rhythm_repo, task_repo


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _priority_value(value) -> str:
    return getattr(value, "value", value)


class SchedulerService:
    def __init__(self, db):
        self.db = db

    async def run(self) -> int:
        now = _now()
        created = 0
        created += await self._schedule_rhythms(now)
        created += await self._schedule_tasks(now)
        return created

    async def _schedule_rhythms(self, now: datetime) -> int:
        created = 0
        rhythms = await rhythm_repo.get_rhythms(self.db, is_active=True)
        for rhythm in rhythms:
            if not rhythm.next_due_at:
                continue

            remind_at = rhythm.next_due_at - timedelta(minutes=rhythm.remind_before_min)

            exists = await reminder_repo.exists(
                self.db,
                source_type="rhythm",
                source_id=rhythm.id,
                scheduled_at=remind_at,
            )
            if exists:
                continue

            priority = _priority_value(rhythm.rhythm_type)
            message = f"Время: {rhythm.title}" if priority == "hard" else None
            await reminder_repo.create_reminder(
                self.db,
                source_type="rhythm",
                source_id=rhythm.id,
                priority=priority,
                scheduled_at=remind_at,
                message=message,
            )
            created += 1
        return created

    async def _schedule_tasks(self, now: datetime) -> int:
        created = 0
        tasks = await task_repo.get_tasks(self.db, status="todo", limit=100)
        for task in tasks:
            if not task.due_at or task.due_at > now + timedelta(hours=24):
                continue

            remind_at = task.due_at - timedelta(hours=1)

            exists = await reminder_repo.exists(
                self.db,
                source_type="task",
                source_id=task.id,
                scheduled_at=remind_at,
            )
            if exists:
                continue

            await reminder_repo.create_reminder(
                self.db,
                source_type="task",
                source_id=task.id,
                priority="soft",
                scheduled_at=remind_at,
                message=None,
            )
            created += 1
        return created
