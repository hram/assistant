from __future__ import annotations

import pytest

from app.repositories import task_repo
from app.services.agent.tool_executor import ToolExecutor


@pytest.mark.asyncio
async def test_parse_tool_call_valid():
    executor = ToolExecutor()

    tool_call = await executor.parse_tool_call(
        '{"tool":"create_task","arguments":{"title":"Позвонить врачу"},"confirm_message":"Создать?"}'
    )

    assert tool_call is not None
    assert tool_call["tool"] == "create_task"
    assert tool_call["arguments"]["title"] == "Позвонить врачу"


@pytest.mark.asyncio
async def test_parse_tool_call_plain_text():
    executor = ToolExecutor()

    tool_call = await executor.parse_tool_call("Привет! Чем помочь?")

    assert tool_call is None


@pytest.mark.asyncio
async def test_list_tasks_tool_returns_readable_task_list(mock_db):
    await task_repo.create_task(mock_db, title="Позвонить врачу", priority=1)
    await task_repo.create_task(mock_db, title="Купить продукты", priority=2, status="done")
    executor = ToolExecutor()

    result = await executor.execute(
        {"tool": "list_tasks", "arguments": {"status": "todo"}},
        mock_db,
    )

    assert "Задачи:" in result
    assert "Позвонить врачу" in result
    assert "статус=todo" in result
    assert "Купить продукты" not in result


@pytest.mark.asyncio
async def test_list_tasks_tool_handles_empty_list(mock_db):
    executor = ToolExecutor()

    result = await executor.execute(
        {"tool": "list_tasks", "arguments": {"status": "todo"}},
        mock_db,
    )

    assert result == "Задач не найдено"


@pytest.mark.asyncio
async def test_create_task_tool_accepts_parent_task_id(mock_db):
    parent = await task_repo.create_task(mock_db, title="Разобраться с задачей")
    executor = ToolExecutor()

    result = await executor.execute(
        {
            "tool": "create_task",
            "arguments": {
                "title": "Позвонить врачу",
                "parent_task_id": parent.id,
            },
        },
        mock_db,
    )

    assert "создана" in result.lower()

    subtasks = await task_repo.get_tasks(mock_db, parent_task_id=parent.id)
    assert len(subtasks) == 1
    assert subtasks[0].title == "Позвонить врачу"


@pytest.mark.asyncio
async def test_create_goal_tool_accepts_deadline_string(mock_db):
    executor = ToolExecutor()

    result = await executor.execute(
        {
            "tool": "create_goal",
            "arguments": {
                "title": "Прочитать 10 глав за май",
                "target_metric": 19,
                "metric_unit": "глав",
                "deadline": "2026-05-31",
            },
        },
        mock_db,
    )

    assert "создана" in result.lower()


@pytest.mark.asyncio
async def test_create_goal_tool_accepts_deadline_datetime_string(mock_db):
    executor = ToolExecutor()

    result = await executor.execute(
        {
            "tool": "create_goal",
            "arguments": {
                "title": "Прочитать 10 глав за май",
                "target_metric": 19,
                "metric_unit": "глав",
                "deadline": "2026-05-31T23:59:59",
            },
        },
        mock_db,
    )

    assert "создана" in result.lower()
