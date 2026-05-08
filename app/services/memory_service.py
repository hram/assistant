from __future__ import annotations

import json
import re
from typing import Any

from app.repositories import llm_calls_repo, memory_repo
from app.services.llm.base import LLMMessage, LLMProvider


class MemoryService:
    def __init__(self, llm: LLMProvider):
        self.llm = llm

    async def extract_and_save(self, messages: list[Any], db) -> list[str]:
        if not messages:
            return []

        recent = messages[-6:]
        dialog_text = "\n".join(
            f"{self._role_label(message)}: {getattr(message, 'content', '')}"
            for message in recent
        )

        prompt = f"""Проанализируй диалог и извлеки факты о пользователе которые стоит запомнить.

Диалог:
{dialog_text}

Верни JSON массив строк - только факты о пользователе, каждый до 100 символов.
Если фактов нет - верни пустой массив [].
Примеры фактов: "устаёт по вечерам", "не любит бегать в жару", "работает из дома по средам"
Не сохраняй как память задачи, цели, ритмы, прогресс по ним и служебные факты о том, что ассистент что-то создал.

Верни ТОЛЬКО JSON массив, без пояснений."""

        response = await self.llm.chat(
            messages=[LLMMessage(role="user", content=prompt)],
            expect_json=True,
        )
        await llm_calls_repo.log_call(
            db,
            source="memory",
            prompt_chars=response.prompt_chars,
            response_chars=response.response_chars,
            duration_ms=response.duration_ms,
        )

        facts = self._parse_facts(response.content)
        for fact in facts:
            exists = await memory_repo.find_similar(db, fact)
            if not exists:
                await memory_repo.create_memory(db, content=fact, source="dialog")
        return facts

    def _parse_facts(self, response_text: str) -> list[str]:
        text = response_text.strip()
        if not text.startswith("["):
            fenced = re.search(r"```(?:json)?\s*(\[.*\])\s*```", text, re.DOTALL)
            if fenced:
                text = fenced.group(1).strip()
        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return []
        if not isinstance(data, list):
            return []
        facts = []
        for fact in data:
            fact_text = str(fact).strip()
            if fact_text and len(fact_text) < 200:
                facts.append(fact_text)
        return facts

    async def get_relevant_memories(
        self,
        db,
        context: str,
        limit: int = 5,
    ) -> list[str]:
        keywords = self._extract_keywords(context)
        memories = await memory_repo.search_memories(db, keywords=keywords, limit=limit)
        return [memory.content for memory in memories]

    def _extract_keywords(self, text: str) -> list[str]:
        return self.extract_keywords_static(text)

    @staticmethod
    def extract_keywords_static(text: str) -> list[str]:
        stop_words = {
            "что",
            "как",
            "это",
            "для",
            "мне",
            "моя",
            "моё",
            "меня",
            "тебя",
            "буду",
            "хочу",
            "надо",
            "нужно",
            "можно",
            "когда",
        }
        words = re.findall(r"[0-9A-Za-zА-Яа-яЁё_-]+", text.lower())
        return [word for word in words if len(word) > 4 and word not in stop_words]

    def _role_label(self, message: Any) -> str:
        role = getattr(message, "role", "")
        role_value = getattr(role, "value", role)
        return "Пользователь" if role_value == "user" else "Ассистент"
