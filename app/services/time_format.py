from __future__ import annotations

from datetime import date, datetime, timezone


def comparable_datetime(value: datetime) -> datetime:
    if value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def comparable_date(value: date | datetime) -> date:
    if isinstance(value, datetime):
        return comparable_datetime(value).date()
    return value


def format_relative_datetime(value: datetime, now: datetime) -> str:
    dt = comparable_datetime(value)
    current = comparable_datetime(now)
    days = (dt.date() - current.date()).days
    if days == -1:
        label = "вчера"
    elif days == 0:
        label = "сегодня"
    elif days == 1:
        label = "завтра"
    else:
        label = dt.strftime("%d.%m")
    return f"{label}, {dt.strftime('%H:%M')}"
