from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field


@dataclass
class LLMMessage:
    role: str
    content: str


@dataclass
class LLMResponse:
    content: str
    model: str = "claude-cli"
    input_tokens: int = 0
    output_tokens: int = 0
    prompt_chars: int = 0
    response_chars: int = 0
    duration_ms: int = 0
    raw: list = field(default_factory=list)


class LLMProvider(ABC):
    @abstractmethod
    async def chat(
        self,
        messages: list[LLMMessage],
        system: str | None = None,
        expect_json: bool = False,
    ) -> LLMResponse:
        """Отправить сообщения и получить ответ."""

    @abstractmethod
    def get_model_name(self) -> str:
        """Название используемой модели."""
