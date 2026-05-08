from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel


class MemoryCategory(str, Enum):
    PREFERENCE = "preference"
    HABIT = "habit"
    FACT = "fact"
    EVENT = "event"


class Memory(BaseModel):
    id: int
    content: str
    category: MemoryCategory | None = None
    source: str = "dialog"
    importance: int = 2
    created_at: datetime
    last_used_at: datetime | None = None
