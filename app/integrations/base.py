from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass


@dataclass(frozen=True)
class IntegrationContext:
    source_name: str
    data: dict
    summary: str
    relevance_score: float = 0.3


class PullIntegration(ABC):
    @property
    @abstractmethod
    def name(self) -> str:
        pass

    @property
    def enabled(self) -> bool:
        return True

    @abstractmethod
    async def fetch(self) -> IntegrationContext | None:
        pass


class PushIntegration(ABC):
    @property
    @abstractmethod
    def name(self) -> str:
        pass

    @abstractmethod
    async def handle_event(self, payload: dict, db) -> str | None:
        pass
