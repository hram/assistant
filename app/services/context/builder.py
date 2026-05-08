from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any

from app.services.context.relevance import PRUNE_THRESHOLD


@dataclass
class BuildContext:
    user_message: str
    current_time: datetime
    db: Any
    trigger: str = "dialog"


@dataclass
class BuiltContext:
    text: str
    active_sources: list[str]
    pruned_sources: list[str]
    scores: dict[str, float]


class ContextBuilder:
    def __init__(self, sources: list[Any]):
        self.sources = sources

    async def build(self, ctx: BuildContext) -> BuiltContext:
        active_sources: list[str] = []
        pruned_sources: list[str] = []
        scores: dict[str, float] = {}
        scored_sources = []

        for source in self.sources:
            try:
                score = await source.compute_relevance(ctx)
            except Exception:
                pruned_sources.append(source.name)
                continue

            scores[source.name] = round(score.value, 2)
            if score.value >= PRUNE_THRESHOLD:
                active_sources.append(source.name)
                scored_sources.append((source, score))
            else:
                pruned_sources.append(source.name)

        scored_sources.sort(key=lambda item: item[1].value, reverse=True)

        parts: list[str] = []
        for source, score in scored_sources:
            try:
                text = await source.fetch(depth=score.depth, ctx=ctx)
            except Exception:
                continue
            if text:
                parts.append(text)

        return BuiltContext(
            text="\n\n".join(parts),
            active_sources=active_sources,
            pruned_sources=pruned_sources,
            scores=scores,
        )
