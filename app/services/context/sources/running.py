from __future__ import annotations

from app.integrations.registry import get_pull_integrations
from app.services.context.builder import BuildContext
from app.services.context.relevance import RelevanceScore

from .base import ContextSource


class RunningSource(ContextSource):
    @property
    def name(self) -> str:
        return "running_portal"

    async def compute_relevance(self, ctx: BuildContext) -> RelevanceScore:
        score = RelevanceScore()
        message = ctx.user_message.lower()
        keywords = ["бег", "пробеж", "пробежал", "км", "километр", "бегать"]
        if any(keyword in message for keyword in keywords):
            score.add(0.4, "упомянуто в сообщении")

        if self._get_running_integration() is not None:
            score.add(0.2, "интеграция активна")
        return score

    async def fetch(self, depth: str, ctx: BuildContext) -> str:
        del ctx
        running = self._get_running_integration()
        if running is None:
            return ""

        result = await running.fetch()
        if result is None:
            return ""

        if depth == "brief":
            return f"[Бег] статус: {result.data.get('status', 'unknown')}"
        return result.summary

    def _get_running_integration(self):
        return next(
            (integration for integration in get_pull_integrations() if integration.name == "running_portal"),
            None,
        )
