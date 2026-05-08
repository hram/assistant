from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel


class TaskStatus(str, Enum):
    TODO = "todo"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    CANCELLED = "cancelled"


class TaskCreate(BaseModel):
    title: str
    description: str | None = None
    priority: int = 2
    goal_id: int | None = None
    parent_task_id: int | None = None
    scheduled_at: datetime | None = None
    due_at: datetime | None = None


class TaskUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    status: TaskStatus | None = None
    priority: int | None = None
    goal_id: int | None = None
    parent_task_id: int | None = None
    scheduled_at: datetime | None = None
    due_at: datetime | None = None
    closed_at: datetime | None = None


class Task(TaskCreate):
    id: int
    status: TaskStatus = TaskStatus.TODO
    closed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime


class TaskHistoryEvent(BaseModel):
    id: int
    task_id: int
    event_type: str
    old_value: str | None
    new_value: str | None
    comment: str | None
    created_at: datetime
