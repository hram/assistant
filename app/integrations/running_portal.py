from __future__ import annotations

import logging

import httpx

from app.config import settings
from app.integrations.base import IntegrationContext, PullIntegration


logger = logging.getLogger(__name__)


class RunningPortalIntegration(PullIntegration):
    @property
    def name(self) -> str:
        return "running_portal"

    @property
    def enabled(self) -> bool:
        return bool(settings.RUNNING_PORTAL_URL)

    async def fetch(self) -> IntegrationContext | None:
        if not settings.RUNNING_PORTAL_URL:
            return None

        try:
            async with httpx.AsyncClient(timeout=5.0) as client:
                response = await client.get(f"{settings.RUNNING_PORTAL_URL}/api/goals/monthly")
                response.raise_for_status()
                data = response.json()
        except Exception as exc:
            logger.warning("RunningPortal unavailable: %s", exc)
            return None

        return IntegrationContext(
            source_name=self.name,
            data=data,
            summary=self._build_summary(data),
            relevance_score=self._compute_relevance(data),
        )

    def _build_summary(self, data: dict) -> str:
        status = data.get("status")
        if status == "no_goal":
            return "[Бег] Цель на месяц не задана"

        goal = data.get("goal", {})
        progress = data.get("progress", {})
        runs_goal = goal.get("runs_goal", "?")
        runs_done = progress.get("runs_count", 0)
        runs_remaining = data.get("runs_remaining", "?")
        km_goal = goal.get("km_goal", "?")
        km_done = float(progress.get("total_km", 0) or 0)
        days_remaining = data.get("days_remaining", "?")
        needed_per_day = data.get("needed_km_per_day", "?")

        return (
            f"[Бег] Цель: {runs_goal} пробежек / {km_goal} км\n"
            f"  Выполнено: {runs_done} пробежек / {km_done:.1f} км\n"
            f"  Осталось: {runs_remaining} пробежек за {days_remaining} дней\n"
            f"  Нужный темп: {needed_per_day} км/день\n"
            f"  Статус: {status}"
        )

    def _compute_relevance(self, data: dict) -> float:
        status = data.get("status")
        if status == "behind":
            return 0.7
        if status == "slightly_behind":
            return 0.5
        if status == "on_track":
            return 0.3
        return 0.2
