from __future__ import annotations

from datetime import datetime, timezone

from app.models.message import MessageRole
from app.repositories import llm_calls_repo, message_repo, reminder_repo
from app.services.context.builder import BuildContext, ContextBuilder
from app.services.context.sources.goals import GoalsSource
from app.services.context.sources.memories import MemoriesSource
from app.services.context.sources.rhythms import RhythmsSource
from app.services.context.sources.tasks import TasksSource
from app.services.llm.base import LLMMessage


def _now() -> datetime:
    return datetime.now(timezone.utc)


class DeliveryService:
    def __init__(self, db, llm=None):
        self.db = db
        self.llm = llm
        self.context_builder = ContextBuilder(
            sources=[
                RhythmsSource(),
                TasksSource(),
                GoalsSource(),
                MemoriesSource(),
            ]
        )

    async def run(self) -> int:
        now = _now()
        delivered = 0
        pending = await reminder_repo.get_pending(self.db, before=now)
        for reminder in pending:
            try:
                did_deliver = await self._deliver(reminder, now)
            except Exception:
                continue
            if did_deliver:
                delivered += 1
        return delivered

    async def _deliver(self, reminder, now: datetime) -> bool:
        if reminder.priority == "hard" and reminder.message:
            await self._push_message(reminder.message, source="reminder")
            await reminder_repo.mark_delivered(self.db, reminder.id)
            return True

        if not self.llm:
            return False

        built = await self.context_builder.build(
            BuildContext(
                user_message="",
                current_time=now,
                db=self.db,
                trigger="wakeup",
            )
        )
        if not built.active_sources:
            await reminder_repo.mark_delivered(self.db, reminder.id)
            return False

        prompt = f"""Текущее время: {now.strftime('%d.%m.%Y, %H:%M')}

{built.text}

Ты ассистент который сам инициирует разговор с пользователем.
Напиши короткое, естественное сообщение - одно или два предложения.
Не спрашивай как дела. Конкретно и по делу исходя из контекста.
Если нечего сказать - верни пустую строку."""

        response = await self.llm.chat(
            messages=[LLMMessage(role="user", content=prompt)],
            system=None,
        )
        await llm_calls_repo.log_call(
            self.db,
            source="delivery",
            prompt_chars=response.prompt_chars,
            response_chars=response.response_chars,
            duration_ms=response.duration_ms,
        )
        message_text = response.content.strip()
        if not message_text:
            await reminder_repo.mark_delivered(self.db, reminder.id)
            return False

        await self._push_message(message_text, source="wakeup")
        await reminder_repo.mark_delivered(self.db, reminder.id)
        return True

    async def _push_message(self, text: str, source: str) -> None:
        await message_repo.save_message(self.db, role=MessageRole.ASSISTANT, content=text, source=source)
        from app.api.events import push_event

        await push_event({"type": "message", "content": text, "source": source})
