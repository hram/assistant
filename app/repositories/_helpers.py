from __future__ import annotations

import json
from datetime import date, datetime, time
from typing import Any

import aiosqlite


def parse_datetime(value: str | datetime | None) -> datetime | None:
    if value is None:
        return None
    if isinstance(value, datetime):
        return value
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def parse_date(value: str | date | None) -> date | None:
    if value is None:
        return None
    if isinstance(value, date) and not isinstance(value, datetime):
        return value
    if isinstance(value, datetime):
        return value.date()
    text = str(value)
    if "T" in text:
        return parse_datetime(text).date()
    return date.fromisoformat(text)


def parse_json(value: str | None, default: Any) -> Any:
    if not value:
        return default
    return json.loads(value)


def dumps_json(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False)


def iso_datetime(value: datetime | str | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        return value
    return value.isoformat(timespec="seconds")


def iso_date(value: date | str | None) -> str | None:
    if value is None:
        return None
    if isinstance(value, str):
        parsed = parse_date(value)
        return parsed.isoformat() if parsed else None
    if isinstance(value, datetime):
        return value.date().isoformat()
    return value.isoformat()


def ensure_connection(db: aiosqlite.Connection) -> aiosqlite.Connection:
    return db


def parse_time_of_day(value: str | None) -> time | None:
    if value is None:
        return None
    hour, minute = value.split(":", 1)
    return time(hour=int(hour), minute=int(minute))


def format_time_of_day(value: time | None) -> str | None:
    if value is None:
        return None
    return value.strftime("%H:%M")
