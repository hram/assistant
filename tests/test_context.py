from __future__ import annotations

from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock

import pytest

from app.repositories import goal_repo, memory_repo, rhythm_repo, task_repo
from app.services.agent.agent import Agent
from app.services.context.builder import BuildContext, ContextBuilder
from app.services.context.relevance import PRUNE_THRESHOLD
from app.services.context.sources.goals import GoalsSource
from app.services.context.sources.memories import MemoriesSource
from app.services.context.sources.rhythms import RhythmsSource
from app.services.context.sources.tasks import TasksSource


@pytest.mark.asyncio
async def test_overdue_task_gets_high_score(mock_db):
    source = TasksSource()
    now = datetime.now(timezone.utc)
    await task_repo.create_task(
        mock_db,
        title="Просроченная задача",
        due_at=now - timedelta(days=1),
    )

    score = await source.compute_relevance(
        BuildContext(
            user_message="что делать?",
            current_time=now,
            db=mock_db,
        )
    )

    assert score.value >= 0.5


@pytest.mark.asyncio
async def test_no_tasks_pruned(mock_db):
    source = TasksSource()

    score = await source.compute_relevance(
        BuildContext(
            user_message="привет",
            current_time=datetime.now(timezone.utc),
            db=mock_db,
        )
    )

    assert score.value < PRUNE_THRESHOLD


@pytest.mark.asyncio
async def test_active_tasks_without_due_date_are_included(mock_db):
    source = TasksSource()
    await task_repo.create_task(mock_db, title="Купить продукты")

    score = await source.compute_relevance(
        BuildContext(
            user_message="привет",
            current_time=datetime.now(timezone.utc),
            db=mock_db,
        )
    )

    text = await source.fetch(depth=score.depth, ctx=BuildContext(
        user_message="привет",
        current_time=datetime.now(timezone.utc),
        db=mock_db,
    ))

    assert score.value >= PRUNE_THRESHOLD
    assert "[Задачи] Активных: 1" in text
    assert "[1] Купить продукты" in text


@pytest.mark.asyncio
async def test_task_question_gets_task_summary(mock_db):
    source = TasksSource()
    await task_repo.create_task(mock_db, title="Купить продукты")

    score = await source.compute_relevance(
        BuildContext(
            user_message="что мне сделать сегодня?",
            current_time=datetime.now(timezone.utc),
            db=mock_db,
        )
    )

    text = await source.fetch(depth=score.depth, ctx=BuildContext(
        user_message="что мне сделать сегодня?",
        current_time=datetime.now(timezone.utc),
        db=mock_db,
    ))

    assert score.value >= 0.5
    assert "Купить продукты" in text


@pytest.mark.asyncio
async def test_active_goals_brief_includes_goal_details(mock_db):
    from app.services.context.sources import goals as goals_module

    monkeypatch = pytest.MonkeyPatch()
    monkeypatch.setattr(goals_module, "get_pull_integrations", lambda: [])
    source = GoalsSource()
    try:
        await goal_repo.create_goal(
            mock_db,
            title="Прочитать 10 глав за май",
            target_metric=10,
            metric_unit="глав",
            deadline="2026-05-31",
        )

        score = await source.compute_relevance(
            BuildContext(
                user_message="привет",
                current_time=datetime(2026, 5, 8, tzinfo=timezone.utc),
                db=mock_db,
            )
        )
        text = await source.fetch(depth=score.depth, ctx=BuildContext(
            user_message="привет",
            current_time=datetime(2026, 5, 8, tzinfo=timezone.utc),
            db=mock_db,
        ))
    finally:
        monkeypatch.undo()

    assert score.value >= PRUNE_THRESHOLD
    assert "[Цели] Активных: 1" in text
    assert "[1] Прочитать 10 глав за май 0/10 глав (0%) -> 2026-05-31" in text


@pytest.mark.asyncio
async def test_running_goal_uses_running_portal_progress(mock_db, monkeypatch):
    from app.integrations.base import IntegrationContext
    from app.services.context.sources import goals as goals_module

    class FakeRunningIntegration:
        name = "running_portal"

        async def fetch(self):
            return IntegrationContext(
                source_name="running_portal",
                data={
                    "status": "on_track",
                    "goal": {"runs_goal": 10},
                    "progress": {"runs_count": 4, "total_km": 15.4},
                },
                summary="",
            )

    monkeypatch.setattr(goals_module, "get_pull_integrations", lambda: [FakeRunningIntegration()])
    source = GoalsSource()
    await goal_repo.create_goal(
        mock_db,
        title="Пробежать 10 раз за июнь",
        target_metric=10,
        deadline="2026-06-30",
    )

    score = await source.compute_relevance(
        BuildContext(
            user_message="привет",
            current_time=datetime(2026, 5, 8, tzinfo=timezone.utc),
            db=mock_db,
        )
    )
    text = await source.fetch(depth=score.depth, ctx=BuildContext(
        user_message="привет",
        current_time=datetime(2026, 5, 8, tzinfo=timezone.utc),
        db=mock_db,
    ))

    assert "[1] Пробежать 10 раз за июнь 4/10 пробежек (40%) · 15.4 км -> 2026-06-30" in text


@pytest.mark.asyncio
async def test_builder_returns_only_relevant_without_data(mock_db):
    builder = ContextBuilder(sources=[TasksSource(), GoalsSource()])

    built = await builder.build(
        BuildContext(
            user_message="привет",
            current_time=datetime.now(timezone.utc),
            db=mock_db,
        )
    )

    assert built.active_sources == []
    assert set(built.pruned_sources) == {"tasks", "goals"}
    assert built.text == ""


@pytest.mark.asyncio
async def test_memories_context_uses_user_knowledge_header(mock_db):
    source = MemoriesSource()
    await memory_repo.create_memory(mock_db, content="предпочитает короткие ответы")

    score = await source.compute_relevance(
        BuildContext(
            user_message="привет",
            current_time=datetime.now(timezone.utc),
            db=mock_db,
        )
    )
    text = await source.fetch(depth=score.depth, ctx=BuildContext(
        user_message="привет",
        current_time=datetime.now(timezone.utc),
        db=mock_db,
    ))

    assert score.value >= PRUNE_THRESHOLD
    assert "[Что ты знаешь о пользователе]" in text
    assert "предпочитает короткие ответы" in text


@pytest.mark.asyncio
async def test_memories_context_falls_back_to_recent_on_keyword_miss(mock_db):
    source = MemoriesSource()
    await memory_repo.create_memory(mock_db, content="ключи лежат в прихожей")

    text = await source.fetch(depth="brief", ctx=BuildContext(
        user_message="расскажи про отпуск",
        current_time=datetime.now(timezone.utc),
        db=mock_db,
    ))

    assert "[Что ты знаешь о пользователе]" in text
    assert "ключи лежат в прихожей" in text


@pytest.mark.asyncio
async def test_memories_context_filters_operational_duplicates(mock_db):
    source = MemoriesSource()
    await memory_repo.create_memory(mock_db, content="цель — 10 глав за май")
    await memory_repo.create_memory(mock_db, content="у пользователя цель — 10 глав за май")
    await memory_repo.create_memory(mock_db, content="у пользователя есть задача разобрать документы")
    await memory_repo.create_memory(mock_db, content="ключи лежат в прихожей")
    await memory_repo.create_memory(mock_db, content="ключи лежат в прихожей")
    await memory_repo.create_memory(mock_db, content="предпочитает короткие ответы")

    text = await source.fetch(depth="brief", ctx=BuildContext(
        user_message="привет",
        current_time=datetime.now(timezone.utc),
        db=mock_db,
    ))

    assert "цель" not in text
    assert "задача" not in text
    assert text.count("ключи") == 1
    assert "предпочитает короткие ответы" in text


@pytest.mark.asyncio
async def test_overdue_rhythm_gets_relevant_score(mock_db):
    source = RhythmsSource()
    rhythm = await rhythm_repo.create_rhythm(mock_db, title="Разминка — 5 минут в день")
    await rhythm_repo.update_rhythm(
        mock_db,
        rhythm.id,
        last_done_at=datetime.now(timezone.utc) - timedelta(days=2),
    )

    score = await source.compute_relevance(
        BuildContext(
            user_message="что мне сделать сегодня",
            current_time=datetime.now(timezone.utc),
            db=mock_db,
        )
    )

    assert score.value >= PRUNE_THRESHOLD


@pytest.mark.asyncio
async def test_rhythm_context_uses_readable_dates(mock_db):
    source = RhythmsSource()
    rhythm = await rhythm_repo.create_rhythm(mock_db, title="Разминка — 5 минут в день")
    await rhythm_repo.update_rhythm(
        mock_db,
        rhythm.id,
        last_done_at=datetime(2026, 5, 7, 12, 32, tzinfo=timezone.utc),
        next_due_at=datetime(2026, 5, 8, 12, 32, tzinfo=timezone.utc),
    )

    text = await source.fetch(
        depth="brief",
        ctx=BuildContext(
            user_message="привет",
            current_time=datetime(2026, 5, 8, 10, 0, tzinfo=timezone.utc),
            db=mock_db,
        ),
    )

    assert text == (
        "[Ритмы] Активных: 1\n"
        "  - [1] Разминка — 5 минут в день\n"
        "    последний раз: вчера, 12:32\n"
        "    следующий раз: сегодня, 12:32"
    )


def test_agent_system_prompt_includes_context_block():
    agent = Agent(llm=AsyncMock())

    system = agent._build_system("[Задачи] Активных: 1")

    assert "## Текущий контекст" in system
    assert "[Задачи] Активных: 1" in system


@pytest.mark.asyncio
async def test_context_debug_endpoint(client):
    response = await client.get("/api/context/debug", params={"message": "привет"})

    assert response.status_code == 200
    payload = response.json()
    assert "context_text" in payload
    assert "active_sources" in payload
    assert "pruned_sources" in payload
    assert "scores" in payload
