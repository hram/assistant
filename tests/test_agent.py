from __future__ import annotations

import json
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.dependencies import get_llm
from app.main import app
from app.models.goal import GoalCreate
from app.models.message import Message, MessageRole
from app.models.rhythm import RhythmCreate
from app.models.task import TaskCreate
from app.repositories import goal_repo, rhythm_repo, task_repo
from app.services.agent.agent import Agent
from app.services.llm.base import LLMResponse


@pytest.mark.asyncio
async def test_agent_plain_text(mock_db):
    llm = AsyncMock()
    llm.chat.return_value = LLMResponse(content="Привет! Чем помочь?")

    agent = Agent(llm=llm)
    result = await agent.handle_message("привет", db=mock_db)

    assert result == "Привет! Чем помочь?"
    tasks = await task_repo.get_tasks(mock_db)
    assert tasks == []


@pytest.mark.asyncio
async def test_agent_tool_call_executes_immediately(mock_db):
    llm = AsyncMock()

    agent = Agent(llm=llm)
    result = await agent.handle_message("добавь задачу позвонить врачу", db=mock_db)

    assert "создана" in result.lower()
    llm.chat.assert_not_called()
    tasks = await task_repo.get_tasks(mock_db)
    assert len(tasks) == 1
    assert tasks[0].title == "Позвонить врачу"


@pytest.mark.asyncio
async def test_agent_direct_subtask_creation(mock_db):
    parent = await task_repo.create_task(mock_db, title="Подготовить документы")
    llm = AsyncMock()

    agent = Agent(llm=llm)
    result = await agent.handle_message(f"создай подзадачу найти чек к задаче {parent.id}", db=mock_db)

    assert "подзадача" in result.lower()
    llm.chat.assert_not_called()
    subtasks = await task_repo.get_tasks(mock_db, parent_task_id=parent.id)
    assert len(subtasks) == 1
    assert subtasks[0].title == "Найти чек"


@pytest.mark.asyncio
async def test_agent_direct_task_creation_tolerates_typos(mock_db):
    llm = AsyncMock()

    agent = Agent(llm=llm)
    result = await agent.handle_message("дабавь здачу купить хлеб", db=mock_db)

    assert "создана" in result.lower()
    llm.chat.assert_not_called()
    tasks = await task_repo.get_tasks(mock_db)
    assert len(tasks) == 1
    assert tasks[0].title == "Купить хлеб"


@pytest.mark.asyncio
async def test_agent_direct_task_creation_does_not_overmatch(mock_db):
    llm = AsyncMock()
    llm.chat.return_value = LLMResponse(content="Обычный ответ")

    agent = Agent(llm=llm)
    result = await agent.handle_message("как дела сегодня", db=mock_db)

    assert result == "Обычный ответ"
    assert llm.chat.call_count >= 1
    tasks = await task_repo.get_tasks(mock_db)
    assert tasks == []


@pytest.mark.asyncio
async def test_agent_direct_task_list_includes_active_tasks(mock_db):
    parent = await task_repo.create_task(mock_db, title="Записаться на плановый прием")
    child = await task_repo.create_task(mock_db, title="Купить продукты", parent_task_id=parent.id)
    llm = AsyncMock()

    agent = Agent(llm=llm)
    result = await agent.handle_message("что мне сделать сегодня", db=mock_db)

    assert "Активные задачи (2):" in result
    assert f"[{parent.id}] Записаться на плановый прием" in result
    assert f"[{child.id}] Купить продукты" in result
    assert f"подзадача к {parent.id}" in result
    llm.chat.assert_not_called()


@pytest.mark.asyncio
async def test_agent_confirming_yes_still_executes_directly(mock_db):
    llm = AsyncMock()
    llm.chat.side_effect = [
        LLMResponse(
            content=json.dumps(
                {
                    "tool": "create_rhythm",
                    "arguments": {"title": "Разминка — 5 минут в день", "frequency_days": 1},
                }
            )
        ),
        LLMResponse(
            content=json.dumps(
                {
                    "tool": "log_rhythm_done",
                    "arguments": {"rhythm_id": 1, "comment": "сегодня"},
                }
            )
        ),
    ]
    agent = Agent(llm=llm)

    first = await agent.handle_message("я хочу каждый день присядать 15 раз", db=mock_db)
    second = await agent.handle_message("да", db=mock_db)

    assert "создан" in first.lower()
    assert "выполн" in second.lower()
    rhythms = await rhythm_repo.get_rhythms(mock_db)
    assert len(rhythms) == 1
    assert rhythms[0].title == "Разминка — 5 минут в день"
    assert rhythms[0].last_done_at is not None


@pytest.mark.asyncio
async def test_chat_endpoint_returns_response(client):
    mock_provider = SimpleNamespace(
        chat=AsyncMock(return_value=LLMResponse(content="Привет! Чем могу помочь?")),
        get_model_name=lambda: "claude-cli",
    )
    app.dependency_overrides[get_llm] = lambda: mock_provider

    try:
        response = await client.post("/api/chat", json={"message": "привет"})

        assert response.status_code == 200
        assert response.json() == {"response": "Привет! Чем могу помочь?"}
    finally:
        app.dependency_overrides.clear()


def test_agent_formats_user_history_with_timestamp():
    llm = AsyncMock()
    agent = Agent(llm=llm)
    messages = [
        Message(
            id=1,
            role=MessageRole.USER,
            content="отметь",
            created_at=datetime(2026, 5, 3, 14, 32),
        ),
        Message(
            id=2,
            role=MessageRole.ASSISTANT,
            content="✓ Отмечено",
            created_at=datetime(2026, 5, 3, 14, 33),
        ),
    ]

    result = agent._format_history_for_llm(messages)

    assert result[0].content == "[03.05.2026, 14:32] отметь"
    assert result[1].content == "[03.05.2026, 14:33] ✓ Отмечено"


def test_agent_filters_noisy_history_before_llm():
    llm = AsyncMock()
    agent = Agent(llm=llm)
    messages = [
        Message(
            id=1,
            role=MessageRole.USER,
            content="проверка связи, ответь коротко",
            created_at=datetime(2026, 5, 7, 17, 38),
        ),
        Message(
            id=2,
            role=MessageRole.ASSISTANT,
            content="На связи.",
            created_at=datetime(2026, 5, 7, 17, 39),
        ),
        Message(
            id=3,
            role=MessageRole.USER,
            content="добавь задачу разобрать документы",
            created_at=datetime(2026, 5, 7, 17, 29),
        ),
        Message(
            id=4,
            role=MessageRole.ASSISTANT,
            content="You've hit your limit · resets 1am (Europe/Moscow)",
            created_at=datetime(2026, 5, 7, 17, 29),
        ),
        Message(
            id=5,
            role=MessageRole.USER,
            content="что мне сделать сегодня",
            created_at=datetime(2026, 5, 8, 7, 23),
        ),
        Message(
            id=6,
            role=MessageRole.ASSISTANT,
            content="Активные задачи (3):",
            created_at=datetime(2026, 5, 8, 7, 23),
        ),
    ]

    result = agent._format_history_for_llm(messages)

    assert [message.content for message in result] == [
        "[08.05.2026, 07:23] что мне сделать сегодня",
        "[08.05.2026, 07:23] Активные задачи (3):",
    ]


def test_agent_trims_history_to_first_user_message():
    llm = AsyncMock()
    agent = Agent(llm=llm)
    messages = [
        Message(
            id=1,
            role=MessageRole.ASSISTANT,
            content="✓ Задача создана",
            created_at=datetime(2026, 5, 7, 13, 12),
        ),
        Message(
            id=2,
            role=MessageRole.USER,
            content="мне можно завтра утром читать?",
            created_at=datetime(2026, 5, 7, 17, 27),
        ),
        Message(
            id=3,
            role=MessageRole.ASSISTANT,
            content="Да, можно.",
            created_at=datetime(2026, 5, 7, 17, 28),
        ),
    ]

    result = agent._format_history_for_llm(messages)

    assert [message.role for message in result] == ["user", "assistant"]
    assert result[0].content == "[07.05.2026, 17:27] мне можно завтра утром читать?"


def test_agent_system_prompt_includes_current_time():
    llm = AsyncMock()
    agent = Agent(llm=llm)

    system = agent._build_system_with_memory([])

    assert "## Текущее время" in system
    assert "Сейчас:" in system
