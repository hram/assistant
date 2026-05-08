from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from app.repositories import memory_repo
from app.services.agent.agent import Agent
from app.services.llm.base import LLMMessage, LLMResponse
from app.services.memory_service import MemoryService


@pytest.mark.asyncio
async def test_extract_facts_from_dialog(mock_db):
    llm = AsyncMock()
    llm.chat.return_value = LLMResponse(
        content='["устаёт по вечерам", "не любит читать в жару"]'
    )

    service = MemoryService(llm=llm)
    messages = [
        LLMMessage(role="user", content="вечером так устаю что не могу читать в жару"),
        LLMMessage(role="assistant", content="понял, учту это"),
    ]

    facts = await service.extract_and_save(messages, mock_db)
    memories = await memory_repo.get_memories(mock_db)

    assert len(facts) == 2
    assert "устаёт по вечерам" in facts
    assert [memory.content for memory in memories] == [
        "не любит читать в жару",
        "устаёт по вечерам",
    ]


@pytest.mark.asyncio
async def test_no_facts_from_commands(mock_db):
    llm = AsyncMock()
    llm.chat.return_value = LLMResponse(content="[]")

    service = MemoryService(llm=llm)
    messages = [
        LLMMessage(role="user", content="добавь задачу позвонить врачу"),
        LLMMessage(role="assistant", content="✓ Задача создана"),
    ]

    facts = await service.extract_and_save(messages, mock_db)

    assert facts == []
    assert await memory_repo.get_memories(mock_db) == []


@pytest.mark.asyncio
async def test_memory_injected_into_context(mock_db):
    llm = AsyncMock()
    llm.chat.return_value = LLMResponse(content="Понял!")

    agent_memories = ["устаёт по вечерам", "читает по утрам"]
    agent = Agent(llm=llm)
    system = agent._build_system_with_memory(agent_memories)

    assert "устаёт по вечерам" in system
    assert "читает по утрам" in system


@pytest.mark.asyncio
async def test_memories_api_lists_and_deletes(client):
    response = await client.get("/api/memories")
    assert response.status_code == 200
    assert response.json() == []

    delete_response = await client.delete("/api/memories/1")
    assert delete_response.status_code == 200
    assert delete_response.json() == {"status": "deleted"}
