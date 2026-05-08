from __future__ import annotations

from abc import ABC, abstractmethod

from app.services.context.builder import BuildContext
from app.services.context.relevance import RelevanceScore


class ContextSource(ABC):
    @property
    @abstractmethod
    def name(self) -> str:
        pass

    @abstractmethod
    async def compute_relevance(self, ctx: BuildContext) -> RelevanceScore:
        pass

    @abstractmethod
    async def fetch(self, depth: str, ctx: BuildContext) -> str:
        pass
