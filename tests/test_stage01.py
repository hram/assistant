from __future__ import annotations

import sqlite3

import pytest

from app.main import app


@pytest.mark.asyncio
async def test_health_creates_database_and_tables(client, tmp_path):
    response = await client.get("/health")

    assert response.status_code == 200
    assert response.json()["status"] == "ok"
    assert response.json()["db"] == "ok"
    assert response.json()["llm"].split(":", 1)[0] in {"claude-cli", "codex-cli"}

    db_path = tmp_path / "assistant.db"
    assert db_path.exists()

    with sqlite3.connect(db_path) as conn:
        tables = {
            row[0]
            for row in conn.execute(
                "SELECT name FROM sqlite_master WHERE type='table'"
            ).fetchall()
        }

    assert {
        "messages",
        "tasks",
        "task_history",
        "goals",
        "goal_metric_log",
        "memories",
        "reminder_queue",
        "context_state",
        "rhythms",
        "rhythm_log",
        "llm_calls",
    }.issubset(tables)


@pytest.mark.asyncio
async def test_index_page_renders(client):
    response = await client.get("/")

    assert response.status_code == 200
    assert "Personal AI Assistant" in response.text


@pytest.mark.asyncio
async def test_chat_history_endpoint_is_available(client):
    response = await client.get("/api/chat/history")

    assert response.status_code == 200
    assert response.json() == {"messages": []}


@pytest.mark.asyncio
async def test_empty_crud_lists_are_available(client):
    tasks = await client.get("/api/tasks")
    goals = await client.get("/api/goals")
    rhythms = await client.get("/api/rhythms")

    assert tasks.status_code == 200
    assert goals.status_code == 200
    assert rhythms.status_code == 200
    assert tasks.json() == []
    assert goals.json() == []
    assert rhythms.json() == []


@pytest.mark.asyncio
async def test_events_route_is_registered(client):
    del client
    assert any(getattr(route, "path", None) == "/api/events" for route in app.routes)
