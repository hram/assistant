from __future__ import annotations

from app.repositories import task_repo
from app.services.context.builder import BuildContext
from app.services.context.relevance import RelevanceScore

from ._time import comparable_datetime
from .base import ContextSource


class TasksSource(ContextSource):
    @property
    def name(self) -> str:
        return "tasks"

    async def compute_relevance(self, ctx: BuildContext) -> RelevanceScore:
        score = RelevanceScore()
        now = comparable_datetime(ctx.current_time)
        tasks = await task_repo.get_tasks(ctx.db, status="todo")
        if not tasks:
            return score

        overdue = [task for task in tasks if task.due_at and comparable_datetime(task.due_at) < now]
        if overdue:
            score.add(0.5, f"просрочено задач: {len(overdue)}")

        today_end = now.replace(hour=23, minute=59, second=59, microsecond=999999)
        due_today = [
            task
            for task in tasks
            if task.due_at and now <= comparable_datetime(task.due_at) <= today_end
        ]
        if due_today:
            score.add(0.3, f"задач на сегодня: {len(due_today)}")

        message = ctx.user_message.lower()
        if any(word in message for word in ["задач", "задачу", "сделать", "todo", "дела"]):
            score.add(0.4, "упомянуто в сообщении")

        score.add(0.2, f"активных задач: {len(tasks)}")
        return score

    async def fetch(self, depth: str, ctx: BuildContext) -> str:
        tasks = await task_repo.get_tasks(ctx.db, status="todo", limit=20)
        if not tasks:
            return ""

        if depth == "brief":
            lines = [f"[Задачи] Активных: {len(tasks)}"]
            for task in tasks[:5]:
                lines.append(f"  - [{task.id}] {task.title}")
            return "\n".join(lines)

        if depth == "summary":
            lines = [f"[Задачи] Активных: {len(tasks)}"]
            for task in tasks[:5]:
                due = f" (до {task.due_at.strftime('%d.%m')})" if task.due_at else ""
                lines.append(f"  - [{task.id}] {task.title}{due}")
            return "\n".join(lines)

        now = comparable_datetime(ctx.current_time)
        lines = [f"[Задачи] Активных: {len(tasks)}"]
        for task in tasks[:10]:
            due = f" (до {task.due_at.strftime('%d.%m %H:%M')})" if task.due_at else ""
            marker = "!" if task.due_at and comparable_datetime(task.due_at) < now else "-"
            lines.append(f"  {marker} [{task.id}] {task.title}{due}")

            if task.due_at and comparable_datetime(task.due_at) < now:
                history = await task_repo.get_task_history(ctx.db, task.id)
                attempts = [event for event in history if event.event_type == "attempt"]
                if attempts:
                    lines.append(f"    Попытки ({len(attempts)}):")
                    for attempt in attempts[-3:]:
                        created = attempt.created_at.strftime("%d.%m")
                        lines.append(f"      - {attempt.comment or attempt.event_type} ({created})")
        return "\n".join(lines)
