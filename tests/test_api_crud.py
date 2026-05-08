from __future__ import annotations

from datetime import datetime, timezone

import pytest

from app.api.rhythms import _present_rhythm
from app.models.rhythm import Rhythm


@pytest.mark.asyncio
async def test_task_crud_flow(client):
    create = await client.post(
        "/api/tasks",
        json={"title": "Позвонить врачу", "description": "Записаться на прием", "priority": 1},
    )
    assert create.status_code == 200
    task = create.json()
    assert task["title"] == "Позвонить врачу"

    task_id = task["id"]

    update = await client.put(f"/api/tasks/{task_id}", json={"status": "done"})
    assert update.status_code == 200
    assert update.json()["status"] == "done"

    history = await client.get(f"/api/tasks/{task_id}/history")
    assert history.status_code == 200
    assert len(history.json()) >= 2


@pytest.mark.asyncio
async def test_task_subtask_flow(client):
    parent = await client.post("/api/tasks", json={"title": "Разобраться с налогами"})
    assert parent.status_code == 200
    parent_id = parent.json()["id"]

    child = await client.post("/api/tasks", json={"title": "Найти документы", "parent_task_id": parent_id})
    assert child.status_code == 200
    assert child.json()["parent_task_id"] == parent_id

    subtasks = await client.get(f"/api/tasks?parent_task_id={parent_id}")
    assert subtasks.status_code == 200
    assert [task["title"] for task in subtasks.json()] == ["Найти документы"]


@pytest.mark.asyncio
async def test_goal_metric_flow(client):
    create = await client.post(
        "/api/goals",
        json={"title": "Пробежать 10 км", "target_metric": 10, "metric_unit": "км"},
    )
    assert create.status_code == 200
    goal_id = create.json()["id"]

    metric = await client.post(f"/api/goals/{goal_id}/metric", json={"value": 3, "comment": "утренняя глава"})
    assert metric.status_code == 200
    assert metric.json()["current_metric"] == 3


@pytest.mark.asyncio
async def test_rhythm_done_flow(client):
    create = await client.post(
        "/api/rhythms",
        json={"title": "Делать разминку", "frequency_days": 1},
    )
    assert create.status_code == 200
    rhythm_id = create.json()["id"]

    done = await client.post(f"/api/rhythms/{rhythm_id}/done", json={"comment": "сделано"})
    assert done.status_code == 200
    assert done.json()["last_done_at"] is not None


@pytest.mark.asyncio
async def test_daily_rhythm_frequency_is_inferred_from_title(client):
    create = await client.post(
        "/api/rhythms",
        json={"title": "Разминка — 5 минут в день"},
    )
    assert create.status_code == 200
    rhythm = create.json()
    assert rhythm["frequency_days"] == 1
    assert rhythm["next_due_at"] is not None

    done = await client.post(f"/api/rhythms/{rhythm['id']}/done", json={})
    assert done.status_code == 200
    assert done.json()["next_due_at"] is not None


def test_rhythm_presentation_uses_backend_time_rule():
    rhythm = Rhythm(
        id=1,
        title="Разминка — 5 минут в день",
        last_done_at=datetime(2026, 5, 7, 12, 32, tzinfo=timezone.utc),
        next_due_at=datetime(2026, 5, 8, 12, 32, tzinfo=timezone.utc),
        created_at=datetime(2026, 5, 1, 10, 0, tzinfo=timezone.utc),
    )

    data = _present_rhythm(rhythm, datetime(2026, 5, 8, 10, 0, tzinfo=timezone.utc))

    assert data["display"]["last_done_at"] == "вчера, 12:32"
    assert data["display"]["next_due_at"] == "сегодня, 12:32"
