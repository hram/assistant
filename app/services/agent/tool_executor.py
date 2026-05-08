from __future__ import annotations

import json
import re
from typing import Any

from app.repositories import goal_repo, memory_repo, rhythm_repo, task_repo
from app.services.agent.tools import TOOLS_BY_NAME


class ToolExecutionError(Exception):
    pass


class ToolExecutor:
    async def parse_tool_call(self, response_text: str) -> dict | None:
        text = response_text.strip()
        if not text.startswith("{"):
            fenced = re.search(r"```(?:json)?\s*(\{.*\})\s*```", text, re.DOTALL)
            if not fenced:
                return None
            text = fenced.group(1).strip()

        try:
            data = json.loads(text)
        except json.JSONDecodeError:
            return None

        if isinstance(data, dict) and "tool" in data and "arguments" in data:
            return data
        return None

    async def execute(self, tool_call: dict, db) -> str:
        tool_name = tool_call.get("tool")
        arguments = tool_call.get("arguments", {})

        if tool_name not in TOOLS_BY_NAME:
            raise ToolExecutionError(f"Неизвестный инструмент: {tool_name}")

        handler = getattr(self, f"_handle_{tool_name}", None)
        if handler is None:
            raise ToolExecutionError(f"Обработчик не реализован: {tool_name}")

        arguments = self._sanitize_arguments(tool_name, arguments)
        return await handler(arguments, db)

    def _sanitize_arguments(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        schema = TOOLS_BY_NAME[tool_name].arguments_schema
        return {key: value for key, value in arguments.items() if key in schema}

    async def _handle_list_tasks(self, args: dict[str, Any], db) -> str:
        tasks = await task_repo.get_tasks(
            db,
            status=args.get("status"),
            goal_id=args.get("goal_id"),
            limit=args.get("limit", 20),
        )
        if not tasks:
            return "Задач не найдено"

        lines = ["Задачи:"]
        for task in tasks:
            parts = [
                f"id={task.id}",
                task.title,
                f"статус={task.status.value}",
                f"приоритет={task.priority}",
            ]
            if task.scheduled_at:
                parts.append(f"запланирована={task.scheduled_at.isoformat()}")
            if task.due_at:
                parts.append(f"срок={task.due_at.isoformat()}")
            if task.parent_task_id:
                parts.append(f"parent_task_id={task.parent_task_id}")
            lines.append("- " + " | ".join(parts))
        return "\n".join(lines)

    async def _handle_create_task(self, args: dict[str, Any], db) -> str:
        task = await task_repo.create_task(db, **args)
        return f"✓ Задача «{task.title}» создана (id={task.id})"

    async def _handle_update_task(self, args: dict[str, Any], db) -> str:
        task_id = args.pop("task_id")
        task = await task_repo.update_task(db, task_id, **args)
        return f"✓ Задача «{task.title}» обновлена"

    async def _handle_delete_task(self, args: dict[str, Any], db) -> str:
        await task_repo.delete_task(db, args["task_id"])
        return "✓ Задача удалена"

    async def _handle_add_task_attempt(self, args: dict[str, Any], db) -> str:
        await task_repo.add_history_event(
            db,
            task_id=args["task_id"],
            event_type="attempt",
            comment=args["comment"],
        )
        return "✓ Попытка записана"

    async def _handle_add_memory(self, args: dict[str, Any], db) -> str:
        memory = await memory_repo.create_memory(db, **args)
        return f"✓ Запомнил: {memory.content}"

    async def _handle_forget_memory(self, args: dict[str, Any], db) -> str:
        await memory_repo.delete_memory(db, args["memory_id"])
        return "✓ Забыл"

    async def _handle_create_goal(self, args: dict[str, Any], db) -> str:
        goal = await goal_repo.create_goal(db, **args)
        return f"✓ Цель «{goal.title}» создана (id={goal.id})"

    async def _handle_update_goal(self, args: dict[str, Any], db) -> str:
        goal_id = args.pop("goal_id")
        goal = await goal_repo.update_goal(db, goal_id, **args)
        return f"✓ Цель «{goal.title}» обновлена"

    async def _handle_log_goal_metric(self, args: dict[str, Any], db) -> str:
        goal = await goal_repo.log_metric(db, **args)
        unit = f" {goal.metric_unit}" if goal.metric_unit else ""
        return f"✓ Прогресс записан: {goal.current_metric}{unit}"

    async def _handle_create_rhythm(self, args: dict[str, Any], db) -> str:
        rhythm = await rhythm_repo.create_rhythm(db, **args)
        return f"✓ Ритм «{rhythm.title}» создан (id={rhythm.id})"

    async def _handle_update_rhythm(self, args: dict[str, Any], db) -> str:
        rhythm_id = args.pop("rhythm_id")
        rhythm = await rhythm_repo.update_rhythm(db, rhythm_id, **args)
        return f"✓ Ритм «{rhythm.title}» обновлён"

    async def _handle_log_rhythm_done(self, args: dict[str, Any], db) -> str:
        rhythm = await rhythm_repo.log_done(db, **args)
        next_due = rhythm.next_due_at.strftime("%d.%m %H:%M") if rhythm.next_due_at else "не задано"
        return f"✓ Отмечено выполненным. Следующий раз: {next_due}"

    async def _handle_decompose_goal(self, args: dict[str, Any], db) -> str:
        goal_id = args["goal_id"]
        tasks_data = args["tasks"]
        created = []
        for task_data in tasks_data:
            task_data = self._sanitize_arguments("create_task", task_data)
            task_data.pop("goal_id", None)
            task = await task_repo.create_task(db, goal_id=goal_id, **task_data)
            created.append(task.title)
        return f"✓ Создано {len(created)} задач для цели"
