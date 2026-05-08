from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

import pytest

from app.config import settings
from app.dependencies import get_llm
from app.integrations.home_assistant import HomeAssistantIntegration
from app.integrations.running_portal import RunningPortalIntegration
from app.main import app
from app.repositories import memory_repo, reminder_repo
from app.services.llm.base import LLMResponse


def test_running_portal_summary_and_relevance():
    integration = RunningPortalIntegration()
    data = {
        "status": "on_track",
        "goal": {"runs_goal": 10, "km_goal": 100},
        "progress": {"runs_count": 8, "total_km": 76.0},
        "runs_remaining": 2,
        "days_remaining": 16,
        "needed_km_per_day": 3.13,
    }

    summary = integration._build_summary(data)

    assert integration._compute_relevance(data) == 0.3
    assert "on_track" in summary
    assert "10 пробежек" in summary


@pytest.mark.asyncio
async def test_running_portal_fetch_on_track(monkeypatch):
    monkeypatch.setattr(settings, "RUNNING_PORTAL_URL", "http://running.test")
    integration = RunningPortalIntegration()
    mock_data = {
        "status": "on_track",
        "goal": {"runs_goal": 19, "km_goal": 190},
        "progress": {"runs_count": 8, "total_km": 76.0},
        "runs_remaining": 11,
        "days_remaining": 16,
        "needed_km_per_day": 3.13,
    }

    mock_response = Mock()
    mock_response.json.return_value = mock_data
    mock_response.raise_for_status = Mock()
    with patch("httpx.AsyncClient") as mock_client:
        mock_client.return_value.__aenter__.return_value.get = AsyncMock(return_value=mock_response)
        result = await integration.fetch()

    assert result is not None
    assert result.relevance_score == 0.3
    assert "on_track" in result.summary


@pytest.mark.asyncio
async def test_running_portal_unavailable(monkeypatch):
    monkeypatch.setattr(settings, "RUNNING_PORTAL_URL", "http://running.test")
    integration = RunningPortalIntegration()

    with patch("httpx.AsyncClient") as mock_client:
        mock_client.return_value.__aenter__.return_value.get = AsyncMock(side_effect=Exception("connection refused"))
        result = await integration.fetch()

    assert result is None


@pytest.mark.asyncio
async def test_home_assistant_trash_event(mock_db):
    integration = HomeAssistantIntegration()

    result = await integration.handle_event(
        {"entity_id": "sensor.trash_bin", "state": "full"},
        mock_db,
    )
    memories = await memory_repo.get_memories(mock_db)
    pending = await reminder_repo.get_pending(mock_db, before="2999-01-01T00:00:00")

    assert result is not None
    assert "мусор" in result.lower()
    assert memories[0].source == "home_assistant"
    assert len(pending) == 1


@pytest.mark.asyncio
async def test_home_assistant_unknown_entity(mock_db):
    integration = HomeAssistantIntegration()

    result = await integration.handle_event(
        {"entity_id": "sensor.unknown", "state": "42", "friendly_name": "Датчик"},
        mock_db,
    )
    memories = await memory_repo.get_memories(mock_db)
    pending = await reminder_repo.get_pending(mock_db, before="2999-01-01T00:00:00")

    assert result == "Событие записано: Датчик: 42"
    assert memories[0].content == "Датчик: 42"
    assert pending == []


@pytest.mark.asyncio
async def test_home_assistant_webhook_endpoint(client):
    mock_provider = SimpleNamespace(
        chat=AsyncMock(return_value=LLMResponse(content="Нужно вынести мусор.", prompt_chars=100, response_chars=20)),
        get_model_name=lambda: "mock",
    )
    app.dependency_overrides[get_llm] = lambda: mock_provider

    try:
        response = await client.post(
            "/api/webhooks/home_assistant",
            json={"entity_id": "sensor.trash_bin", "state": "full"},
        )
    finally:
        app.dependency_overrides.clear()

    assert response.status_code == 200
    assert response.json()["status"] == "ok"


@pytest.mark.asyncio
async def test_integrations_status_endpoint(client):
    response = await client.get("/api/integrations/status")

    assert response.status_code == 200
    assert "integrations" in response.json()


@pytest.mark.asyncio
async def test_integrations_status_endpoint_includes_structured_data(client, monkeypatch):
    from app.api import system
    from app.integrations.base import IntegrationContext

    integration = SimpleNamespace(
        name="running_portal",
        enabled=True,
        fetch=AsyncMock(
            return_value=IntegrationContext(
                source_name="running_portal",
                data={"goal": {"runs_goal": 19}, "progress": {"runs_count": 3, "total_km": 12.3}},
                summary="[Бег] Выполнено: 3 главы",
            )
        ),
    )
    monkeypatch.setattr(system, "get_pull_integrations", lambda: [integration])

    response = await client.get("/api/integrations/status")

    assert response.status_code == 200
    assert response.json()["integrations"][0]["data"]["progress"]["runs_count"] == 3
