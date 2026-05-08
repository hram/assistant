from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel


class RhythmType(str, Enum):
    SOFT = "soft"
    HARD = "hard"


class RhythmCreate(BaseModel):
    title: str
    rhythm_type: RhythmType = RhythmType.SOFT
    frequency_days: int | None = None
    weekdays: list[int] | None = None
    time_of_day: str | None = None
    due_day_of_month: int | None = None
    remind_before_min: int = 30
    notes: str | None = None


class RhythmUpdate(BaseModel):
    title: str | None = None
    rhythm_type: RhythmType | None = None
    frequency_days: int | None = None
    weekdays: list[int] | None = None
    time_of_day: str | None = None
    due_day_of_month: int | None = None
    remind_before_min: int | None = None
    last_done_at: datetime | None = None
    next_due_at: datetime | None = None
    is_active: bool | None = None
    notes: str | None = None


class Rhythm(RhythmCreate):
    id: int
    last_done_at: datetime | None = None
    next_due_at: datetime | None = None
    is_active: bool = True
    created_at: datetime
