from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ToolDefinition:
    name: str
    description: str
    arguments_schema: dict


TOOLS: list[ToolDefinition] = [
    ToolDefinition(
        name="list_tasks",
        description=(
            "Получить список задач. Можно фильтровать по status "
            "(todo, in_progress, done, cancelled), goal_id и limit"
        ),
        arguments_schema={
            "status": {"type": "str", "required": False, "values": ["todo", "in_progress", "done", "cancelled"]},
            "goal_id": {"type": "int", "required": False},
            "parent_task_id": {"type": "int", "required": False},
            "limit": {"type": "int", "required": False, "default": 20},
        },
    ),
    ToolDefinition(
        name="create_task",
        description="Создать новую задачу",
        arguments_schema={
            "title": {"type": "str", "required": True},
            "description": {"type": "str", "required": False},
            "priority": {"type": "int", "required": False, "default": 2, "values": [1, 2, 3]},
            "goal_id": {"type": "int", "required": False},
            "parent_task_id": {"type": "int", "required": False},
            "scheduled_at": {"type": "datetime_iso", "required": False},
            "due_at": {"type": "datetime_iso", "required": False},
        },
    ),
    ToolDefinition(
        name="update_task",
        description="Обновить существующую задачу",
        arguments_schema={
            "task_id": {"type": "int", "required": True},
            "title": {"type": "str", "required": False},
            "description": {"type": "str", "required": False},
            "status": {"type": "str", "required": False, "values": ["todo", "in_progress", "done", "cancelled"]},
            "priority": {"type": "int", "required": False},
            "parent_task_id": {"type": "int", "required": False},
            "scheduled_at": {"type": "datetime_iso", "required": False},
            "due_at": {"type": "datetime_iso", "required": False},
        },
    ),
    ToolDefinition(
        name="delete_task",
        description="Удалить задачу",
        arguments_schema={"task_id": {"type": "int", "required": True}},
    ),
    ToolDefinition(
        name="add_task_attempt",
        description="Записать попытку выполнения задачи с комментарием",
        arguments_schema={
            "task_id": {"type": "int", "required": True},
            "comment": {"type": "str", "required": True},
        },
    ),
    ToolDefinition(
        name="add_memory",
        description="Явно запомнить факт о пользователе",
        arguments_schema={
            "content": {"type": "str", "required": True},
            "category": {
                "type": "str",
                "required": False,
                "values": ["preference", "habit", "fact", "event"],
            },
            "importance": {"type": "int", "required": False, "default": 2, "values": [1, 2, 3]},
        },
    ),
    ToolDefinition(
        name="forget_memory",
        description="Забыть факт о пользователе",
        arguments_schema={"memory_id": {"type": "int", "required": True}},
    ),
    ToolDefinition(
        name="create_goal",
        description="Создать новую цель",
        arguments_schema={
            "title": {"type": "str", "required": True},
            "description": {"type": "str", "required": False},
            "target_metric": {"type": "float", "required": False},
            "metric_unit": {"type": "str", "required": False},
            "deadline": {"type": "date_iso", "required": False},
        },
    ),
    ToolDefinition(
        name="update_goal",
        description="Обновить цель",
        arguments_schema={
            "goal_id": {"type": "int", "required": True},
            "title": {"type": "str", "required": False},
            "description": {"type": "str", "required": False},
            "status": {"type": "str", "required": False, "values": ["active", "completed", "paused", "cancelled"]},
            "target_metric": {"type": "float", "required": False},
            "metric_unit": {"type": "str", "required": False},
            "deadline": {"type": "date_iso", "required": False},
        },
    ),
    ToolDefinition(
        name="log_goal_metric",
        description="Записать прогресс по цели (добавить к current_metric)",
        arguments_schema={
            "goal_id": {"type": "int", "required": True},
            "value": {"type": "float", "required": True},
            "comment": {"type": "str", "required": False},
        },
    ),
    ToolDefinition(
        name="create_rhythm",
        description="Создать новый ритм (повторяющееся действие)",
        arguments_schema={
            "title": {"type": "str", "required": True},
            "rhythm_type": {"type": "str", "required": False, "default": "soft", "values": ["soft", "hard"]},
            "frequency_days": {"type": "int", "required": False},
            "weekdays": {"type": "list[int]", "required": False, "note": "0=пн, 6=вс"},
            "time_of_day": {"type": "str", "required": False, "note": "формат HH:MM"},
            "due_day_of_month": {"type": "int", "required": False},
            "remind_before_min": {"type": "int", "required": False, "default": 30},
            "notes": {"type": "str", "required": False},
        },
    ),
    ToolDefinition(
        name="update_rhythm",
        description="Обновить ритм",
        arguments_schema={
            "rhythm_id": {"type": "int", "required": True},
            "title": {"type": "str", "required": False},
            "is_active": {"type": "bool", "required": False},
            "frequency_days": {"type": "int", "required": False},
            "time_of_day": {"type": "str", "required": False},
            "remind_before_min": {"type": "int", "required": False},
        },
    ),
    ToolDefinition(
        name="log_rhythm_done",
        description="Отметить ритм как выполненный",
        arguments_schema={
            "rhythm_id": {"type": "int", "required": True},
            "comment": {"type": "str", "required": False},
        },
    ),
    ToolDefinition(
        name="decompose_goal",
        description="Разбить цель на конкретные задачи",
        arguments_schema={
            "goal_id": {"type": "int", "required": True},
            "tasks": {
                "type": "list",
                "required": True,
                "items": {
                    "title": {"type": "str"},
                    "scheduled_at": {"type": "datetime_iso", "required": False},
                },
            },
        },
    ),
]

TOOLS_BY_NAME: dict[str, ToolDefinition] = {tool.name: tool for tool in TOOLS}
