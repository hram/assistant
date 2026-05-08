from __future__ import annotations

from app.integrations.registry import get_pull_integrations
from app.repositories import goal_repo
from app.services.context.builder import BuildContext
from app.services.context.relevance import RelevanceScore

from ._time import comparable_date
from .base import ContextSource


class GoalsSource(ContextSource):
    @property
    def name(self) -> str:
        return "goals"

    async def compute_relevance(self, ctx: BuildContext) -> RelevanceScore:
        score = RelevanceScore()
        goals = await goal_repo.get_goals(ctx.db, status="active")
        if not goals:
            return score

        today = comparable_date(ctx.current_time)
        message = ctx.user_message.lower()

        for goal in goals:
            if goal.deadline:
                days_left = (goal.deadline - today).days
                if days_left <= 3:
                    score.add(0.5, f"дедлайн через {days_left}д: {goal.title}")
                elif days_left <= 7:
                    score.add(0.3, f"дедлайн через неделю: {goal.title}")

            if goal.title.lower() in message or "цел" in message:
                score.add(0.3, "упомянуто в сообщении")

            if goal.target_metric and goal.current_metric is not None:
                score.add(0.15, "цель с метрикой")

        score.add(0.1, f"активных целей: {len(goals)}")
        return score

    async def fetch(self, depth: str, ctx: BuildContext) -> str:
        goals = await goal_repo.get_goals(ctx.db, status="active")
        if not goals:
            return ""

        running_data = await self._fetch_running_data()
        if depth == "brief":
            lines = [f"[Цели] Активных: {len(goals)}"]
            for goal in goals[:5]:
                lines.append(f"  - {self._format_goal(goal, running_data)}")
            return "\n".join(lines)

        lines = [f"[Цели] Активных: {len(goals)}"]
        limit = 10 if depth == "full" else 5
        for goal in goals[:limit]:
            lines.append(f"  - {self._format_goal(goal, running_data)}")
        return "\n".join(lines)

    async def _fetch_running_data(self) -> dict | None:
        running = next(
            (integration for integration in get_pull_integrations() if integration.name == "running_portal"),
            None,
        )
        if running is None:
            return None

        result = await running.fetch()
        return result.data if result else None

    def _format_goal(self, goal, running_data: dict | None = None) -> str:
        deadline = f" -> {goal.deadline.isoformat()}" if goal.deadline else ""
        running = self._running_goal_override(goal, running_data)
        if running:
            current, target, km = running
            pct = round(current / target * 100) if target else 0
            return f"[{goal.id}] {goal.title} {current:g}/{target:g} пробежек ({pct}%) · {km:g} км{deadline}"

        metric = ""
        if goal.target_metric:
            pct = round((goal.current_metric or 0) / goal.target_metric * 100)
            unit = f" {goal.metric_unit}" if goal.metric_unit else ""
            metric = f" {(goal.current_metric or 0):g}/{goal.target_metric:g}{unit} ({pct}%)"
        return f"[{goal.id}] {goal.title}{metric}{deadline}"

    def _running_goal_override(self, goal, running_data: dict | None) -> tuple[float, float, float] | None:
        if not running_data or running_data.get("status") == "no_goal":
            return None

        text = f"{goal.title or ''} {goal.description or ''} {goal.metric_unit or ''}".lower()
        if not any(token in text for token in ["пробеж", "бег", "run"]):
            return None

        progress = running_data.get("progress", {})
        running_goal = running_data.get("goal", {})
        current = float(progress.get("runs_count") or 0)
        target = float(running_goal.get("runs_goal") or goal.target_metric or 0)
        km = float(progress.get("total_km") or 0)
        if not target:
            return None
        return current, target, km
