from __future__ import annotations

from datetime import timedelta

from app.repositories import rhythm_repo
from app.services.context.builder import BuildContext
from app.services.context.relevance import RelevanceScore
from app.services.time_format import format_relative_datetime

from ._time import comparable_datetime
from .base import ContextSource


class RhythmsSource(ContextSource):
    @property
    def name(self) -> str:
        return "rhythms"

    async def compute_relevance(self, ctx: BuildContext) -> RelevanceScore:
        score = RelevanceScore()
        now = comparable_datetime(ctx.current_time)
        rhythms = await rhythm_repo.get_rhythms(ctx.db, is_active=True)
        if not rhythms:
            return score

        message = ctx.user_message.lower()
        for rhythm in rhythms:
            next_due = comparable_datetime(rhythm.next_due_at) if rhythm.next_due_at else None
            if rhythm.rhythm_type.value == "hard" and next_due:
                minutes_until = (next_due - now).total_seconds() / 60
                if -60 <= minutes_until <= rhythm.remind_before_min:
                    score.add(0.6, f"hard ритм скоро: {rhythm.title}")

            if next_due and next_due <= now:
                score.add(0.4, f"просрочен: {rhythm.title}")
            elif next_due and next_due <= now + timedelta(hours=24):
                score.add(0.2, f"сегодня: {rhythm.title}")

            if rhythm.title.lower() in message or "ритм" in message:
                score.add(0.3, "упомянуто в сообщении")

        return score

    async def fetch(self, depth: str, ctx: BuildContext) -> str:
        rhythms = await rhythm_repo.get_rhythms(ctx.db, is_active=True)
        if not rhythms:
            return ""

        now = comparable_datetime(ctx.current_time)
        limit = 10 if depth == "full" else 5
        lines = [f"[Ритмы] Активных: {len(rhythms)}"]
        for rhythm in rhythms[:limit]:
            lines.append(f"  - [{rhythm.id}] {rhythm.title}")
            if rhythm.last_done_at:
                lines.append(f"    последний раз: {format_relative_datetime(rhythm.last_done_at, now)}")
            else:
                lines.append("    последний раз: ни разу")

            if rhythm.next_due_at:
                due = comparable_datetime(rhythm.next_due_at)
                prefix = "просрочено с" if due < now else "следующий раз"
                lines.append(f"    {prefix}: {format_relative_datetime(rhythm.next_due_at, now)}")
        return "\n".join(lines)
