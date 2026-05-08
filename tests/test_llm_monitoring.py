from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.dependencies import get_llm
from app.main import app
from app.repositories import llm_calls_repo
from app.services.llm.base import LLMResponse


@pytest.mark.asyncio
async def test_llm_call_logging_stats(mock_db):
    await llm_calls_repo.log_call(
        mock_db,
        source="dialog",
        prompt_chars=400,
        response_chars=80,
        duration_ms=1200,
    )
    await llm_calls_repo.log_call(
        mock_db,
        source="memory",
        prompt_chars=200,
        response_chars=40,
        duration_ms=300,
    )

    stats = await llm_calls_repo.get_stats(mock_db, days=7)
    recent = await llm_calls_repo.get_recent_calls(mock_db, limit=5)

    assert stats["total_calls"] == 2
    assert stats["total_tokens_approx"] == 180
    assert stats["avg_duration_ms"] == 750
    assert {item["source"] for item in stats["by_source"]} == {"dialog", "memory"}
    assert len(recent) == 2


@pytest.mark.asyncio
async def test_llm_stats_endpoints(client):
    response = await client.get("/api/stats/llm")
    recent = await client.get("/api/stats/llm/recent")

    assert response.status_code == 200
    assert response.json()["total_calls"] == 0
    assert recent.status_code == 200
    assert recent.json() == []


@pytest.mark.asyncio
async def test_chat_logs_dialog_and_memory_calls(client):
    from app.config import settings

    previous = settings.AUTO_MEMORY_EXTRACTION
    settings.AUTO_MEMORY_EXTRACTION = True
    mock_provider = SimpleNamespace(
        chat=AsyncMock(
            side_effect=[
                LLMResponse(content="Привет!", prompt_chars=100, response_chars=7, duration_ms=20),
                LLMResponse(content="[]", prompt_chars=200, response_chars=2, duration_ms=10),
            ]
        ),
        get_model_name=lambda: "mock",
    )
    app.dependency_overrides[get_llm] = lambda: mock_provider

    try:
        response = await client.post("/api/chat", json={"message": "привет"})
        stats = await client.get("/api/stats/llm")
    finally:
        app.dependency_overrides.clear()
        settings.AUTO_MEMORY_EXTRACTION = previous

    assert response.status_code == 200
    payload = stats.json()
    assert payload["total_calls"] == 2
    assert {item["source"] for item in payload["by_source"]} == {"dialog", "memory"}


@pytest.mark.asyncio
async def test_chat_does_not_block_on_memory_by_default(client):
    mock_provider = SimpleNamespace(
        chat=AsyncMock(return_value=LLMResponse(content="Привет!", prompt_chars=100, response_chars=7, duration_ms=20)),
        get_model_name=lambda: "mock",
    )
    app.dependency_overrides[get_llm] = lambda: mock_provider

    try:
        response = await client.post("/api/chat", json={"message": "привет"})
        stats = await client.get("/api/stats/llm")
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert mock_provider.chat.call_count == 1
    assert stats.json()["total_calls"] == 1
