from __future__ import annotations

from datetime import date, datetime
from enum import Enum

from pydantic import BaseModel


class GoalStatus(str, Enum):
    ACTIVE = "active"
    COMPLETED = "completed"
    PAUSED = "paused"
    CANCELLED = "cancelled"


class GoalCreate(BaseModel):
    title: str
    description: str | None = None
    target_metric: float | None = None
    metric_unit: str | None = None
    deadline: date | None = None


class GoalUpdate(BaseModel):
    title: str | None = None
    description: str | None = None
    status: GoalStatus | None = None
    target_metric: float | None = None
    metric_unit: str | None = None
    deadline: date | None = None


class Goal(GoalCreate):
    id: int
    status: GoalStatus = GoalStatus.ACTIVE
    current_metric: float = 0
    created_at: datetime
    updated_at: datetime
