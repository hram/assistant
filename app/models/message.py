from __future__ import annotations

from datetime import datetime
from enum import Enum

from pydantic import BaseModel


class MessageRole(str, Enum):
    USER = "user"
    ASSISTANT = "assistant"


class Message(BaseModel):
    id: int
    role: MessageRole
    content: str
    source: str = "dialog"
    created_at: datetime


class ChatRequest(BaseModel):
    message: str
