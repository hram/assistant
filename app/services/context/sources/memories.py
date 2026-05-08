from __future__ import annotations

import re
from difflib import SequenceMatcher

from app.models.memory import Memory
from app.repositories import memory_repo
from app.services.context.builder import BuildContext
from app.services.context.relevance import RelevanceScore
from app.services.memory_service import MemoryService

from .base import ContextSource


class MemoriesSource(ContextSource):
    @property
    def name(self) -> str:
        return "memories"

    async def compute_relevance(self, ctx: BuildContext) -> RelevanceScore:
        score = RelevanceScore()
        count = await memory_repo.count_memories(ctx.db)
        if count:
            score.add(0.3, f"есть воспоминаний: {count}")
        return score

    async def fetch(self, depth: str, ctx: BuildContext) -> str:
        del depth
        keywords = MemoryService.extract_keywords_static(ctx.user_message)
        memories = await memory_repo.search_memories(ctx.db, keywords=keywords, limit=20)
        if keywords and not memories:
            memories = await memory_repo.get_recent_memories(ctx.db, limit=20)
        memories = self._compact(memories, limit=7)
        if not memories:
            return ""

        lines = ["[Что ты знаешь о пользователе]"]
        for memory in memories:
            lines.append(f"  - {memory.content}")
        return "\n".join(lines)

    def _compact(self, memories: list[Memory], limit: int) -> list[Memory]:
        result: list[Memory] = []
        seen_keys: list[str] = []
        for memory in memories:
            if self._is_operational_fact(memory.content):
                continue
            key = self._normalize(memory.content)
            if not key:
                continue
            if any(self._is_duplicate(key, seen_key) for seen_key in seen_keys):
                continue
            result.append(memory)
            seen_keys.append(key)
            if len(result) >= limit:
                break
        return result

    def _is_operational_fact(self, content: str) -> bool:
        text = content.lower()
        operational_markers = (
            "задач",
            "цель",
            "ритм",
            "планом пробежек",
            "поставил",
        )
        return any(marker in text for marker in operational_markers)

    def _normalize(self, content: str) -> str:
        text = content.lower()
        text = text.replace("у пользователя", "")
        text = text.replace("пользователь", "")
        text = text.replace("хранится", "хранит")
        text = text.replace("забирать", "взять")
        text = re.sub(r"[^0-9a-zа-яё]+", " ", text)
        return " ".join(text.split())

    def _is_duplicate(self, left: str, right: str) -> bool:
        if left == right:
            return True
        if left in right or right in left:
            return True
        return SequenceMatcher(None, left, right).ratio() >= 0.82
