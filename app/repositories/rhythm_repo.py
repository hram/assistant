from __future__ import annotations

import calendar
import json
from datetime import datetime, timedelta, timezone
from typing import Any

import aiosqlite

from app.models.rhythm import Rhythm, RhythmType

from ._helpers import iso_datetime, parse_datetime, parse_json


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _row_to_rhythm(row: aiosqlite.Row) -> Rhythm:
    return Rhythm(
        id=row["id"],
        title=row["title"],
        rhythm_type=RhythmType(row["rhythm_type"]),
        frequency_days=row["frequency_days"],
        weekdays=parse_json(row["weekdays"], None),
        time_of_day=row["time_of_day"],
        due_day_of_month=row["due_day_of_month"],
        remind_before_min=row["remind_before_min"],
        last_done_at=parse_datetime(row["last_done_at"]),
        next_due_at=parse_datetime(row["next_due_at"]),
        is_active=bool(row["is_active"]),
        notes=row["notes"],
        created_at=parse_datetime(row["created_at"]) or _now(),
    )


def _serialize_weekdays(weekdays: list[int] | None) -> str | None:
    return json.dumps(weekdays, ensure_ascii=False) if weekdays is not None else None


def _month_last_day(year: int, month: int) -> int:
    return calendar.monthrange(year, month)[1]


def _infer_frequency_days(title: str | None) -> int | None:
    if not title:
        return None
    title_lower = title.lower()
    if any(marker in title_lower for marker in ["каждый день", "ежеднев", "ежедневно", "в день"]):
        return 1
    return None


async def compute_next_due(rhythm: Rhythm | dict[str, Any]) -> datetime | None:
    title = rhythm.title if isinstance(rhythm, Rhythm) else rhythm.get("title")
    frequency_days = rhythm.frequency_days if isinstance(rhythm, Rhythm) else rhythm.get("frequency_days")
    weekdays = rhythm.weekdays if isinstance(rhythm, Rhythm) else rhythm.get("weekdays")
    time_of_day = rhythm.time_of_day if isinstance(rhythm, Rhythm) else rhythm.get("time_of_day")
    due_day_of_month = rhythm.due_day_of_month if isinstance(rhythm, Rhythm) else rhythm.get("due_day_of_month")
    last_done_at = rhythm.last_done_at if isinstance(rhythm, Rhythm) else rhythm.get("last_done_at")

    base = last_done_at or _now()
    if isinstance(base, str):
        base = parse_datetime(base) or _now()

    if not frequency_days:
        frequency_days = _infer_frequency_days(title)

    if frequency_days:
        return base + timedelta(days=int(frequency_days))

    if due_day_of_month:
        next_month = base.month + 1 if base.day >= int(due_day_of_month) else base.month
        year = base.year
        if next_month > 12:
            next_month = 1
            year += 1
        day = min(int(due_day_of_month), _month_last_day(year, next_month))
        hour, minute = (0, 0)
        if time_of_day:
            hour, minute = map(int, time_of_day.split(":", 1))
        return datetime(year, next_month, day, hour, minute, tzinfo=timezone.utc)

    if weekdays:
        weekday_set = {int(item) for item in weekdays}
        hour, minute = (0, 0)
        if time_of_day:
            hour, minute = map(int, time_of_day.split(":", 1))
        start = base.replace(second=0, microsecond=0)
        for offset in range(1, 15):
            candidate = start + timedelta(days=offset)
            if candidate.weekday() in weekday_set:
                return candidate.replace(hour=hour, minute=minute)

    return None


async def create_rhythm(db: aiosqlite.Connection, **kwargs) -> Rhythm:
    now = _now()
    frequency_days = kwargs.get("frequency_days") or _infer_frequency_days(kwargs.get("title"))
    next_due_at = await compute_next_due(
        {
            "title": kwargs.get("title"),
            "frequency_days": frequency_days,
            "weekdays": kwargs.get("weekdays"),
            "time_of_day": kwargs.get("time_of_day"),
            "due_day_of_month": kwargs.get("due_day_of_month"),
            "last_done_at": None,
        }
    )
    cursor = await db.execute(
        """
        INSERT INTO rhythms (
            title, rhythm_type, frequency_days, weekdays, time_of_day, due_day_of_month,
            remind_before_min, last_done_at, next_due_at, is_active, notes, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            kwargs["title"],
            (kwargs.get("rhythm_type") or RhythmType.SOFT).value
            if isinstance(kwargs.get("rhythm_type"), RhythmType)
            else str(kwargs.get("rhythm_type") or RhythmType.SOFT.value),
            frequency_days,
            _serialize_weekdays(kwargs.get("weekdays")),
            kwargs.get("time_of_day"),
            kwargs.get("due_day_of_month"),
            kwargs.get("remind_before_min", 30),
            None,
            iso_datetime(next_due_at),
            1,
            kwargs.get("notes"),
            iso_datetime(now),
        ),
    )
    rhythm_id = cursor.lastrowid
    await cursor.close()
    await db.commit()
    rhythm = await get_rhythm(db, rhythm_id)
    if rhythm is None:
        raise RuntimeError("Created rhythm could not be loaded")
    return rhythm


async def get_rhythm(db: aiosqlite.Connection, rhythm_id: int) -> Rhythm | None:
    cursor = await db.execute("SELECT * FROM rhythms WHERE id = ?", (rhythm_id,))
    row = await cursor.fetchone()
    await cursor.close()
    return _row_to_rhythm(row) if row else None


async def get_rhythms(db: aiosqlite.Connection, is_active: bool = True) -> list[Rhythm]:
    cursor = await db.execute(
        "SELECT * FROM rhythms WHERE is_active = ? ORDER BY created_at DESC, id DESC",
        (1 if is_active else 0,),
    )
    rows = await cursor.fetchall()
    await cursor.close()
    return [_row_to_rhythm(row) for row in rows]


async def update_rhythm(db: aiosqlite.Connection, rhythm_id: int, **kwargs) -> Rhythm:
    current = await get_rhythm(db, rhythm_id)
    if current is None:
        raise ValueError(f"Rhythm {rhythm_id} not found")

    updates: dict[str, Any] = {}
    if kwargs.get("title") is not None:
        updates["title"] = kwargs["title"]
    if kwargs.get("rhythm_type") is not None:
        updates["rhythm_type"] = (
            kwargs["rhythm_type"].value
            if isinstance(kwargs["rhythm_type"], RhythmType)
            else str(kwargs["rhythm_type"])
        )
    if "frequency_days" in kwargs and kwargs["frequency_days"] is not None:
        updates["frequency_days"] = kwargs["frequency_days"]
    if "weekdays" in kwargs and kwargs["weekdays"] is not None:
        updates["weekdays"] = _serialize_weekdays(kwargs["weekdays"])
    if "time_of_day" in kwargs and kwargs["time_of_day"] is not None:
        updates["time_of_day"] = kwargs["time_of_day"]
    if "due_day_of_month" in kwargs and kwargs["due_day_of_month"] is not None:
        updates["due_day_of_month"] = kwargs["due_day_of_month"]
    if "remind_before_min" in kwargs and kwargs["remind_before_min"] is not None:
        updates["remind_before_min"] = kwargs["remind_before_min"]
    if "notes" in kwargs and kwargs["notes"] is not None:
        updates["notes"] = kwargs["notes"]
    if "last_done_at" in kwargs:
        updates["last_done_at"] = iso_datetime(kwargs["last_done_at"]) if kwargs["last_done_at"] is not None else None
    if "next_due_at" in kwargs:
        updates["next_due_at"] = iso_datetime(kwargs["next_due_at"]) if kwargs["next_due_at"] is not None else None
    if "is_active" in kwargs and kwargs["is_active"] is not None:
        updates["is_active"] = 1 if kwargs["is_active"] else 0

    if updates:
        if "next_due_at" not in updates and any(key in updates for key in {"frequency_days", "weekdays", "time_of_day", "due_day_of_month", "last_done_at"}):
            next_due_at = await compute_next_due(
                {
                    "title": updates.get("title", current.title),
                    "frequency_days": updates.get("frequency_days", current.frequency_days),
                    "weekdays": kwargs.get("weekdays", current.weekdays),
                    "time_of_day": updates.get("time_of_day", current.time_of_day),
                    "due_day_of_month": updates.get("due_day_of_month", current.due_day_of_month),
                    "last_done_at": kwargs.get("last_done_at", current.last_done_at),
                }
            )
            updates["next_due_at"] = iso_datetime(next_due_at)

        set_parts = ", ".join(f"{column} = ?" for column in updates)
        params = list(updates.values()) + [rhythm_id]
        await db.execute(f"UPDATE rhythms SET {set_parts} WHERE id = ?", params)
        await db.commit()

    rhythm = await get_rhythm(db, rhythm_id)
    if rhythm is None:
        raise RuntimeError("Updated rhythm could not be loaded")
    return rhythm


async def delete_rhythm(db: aiosqlite.Connection, rhythm_id: int) -> None:
    await db.execute("DELETE FROM rhythms WHERE id = ?", (rhythm_id,))
    await db.commit()


async def log_done(
    db: aiosqlite.Connection,
    rhythm_id: int,
    comment: str | None = None,
) -> Rhythm:
    rhythm = await get_rhythm(db, rhythm_id)
    if rhythm is None:
        raise ValueError(f"Rhythm {rhythm_id} not found")
    now = _now()
    next_due_at = await compute_next_due(
        {
            "title": rhythm.title,
            "frequency_days": rhythm.frequency_days,
            "weekdays": rhythm.weekdays,
            "time_of_day": rhythm.time_of_day,
            "due_day_of_month": rhythm.due_day_of_month,
            "last_done_at": now,
        }
    )
    await db.execute(
        """
        INSERT INTO rhythm_log (rhythm_id, done_at, comment)
        VALUES (?, ?, ?)
        """,
        (rhythm_id, iso_datetime(now), comment),
    )
    await db.execute(
        """
        UPDATE rhythms
        SET last_done_at = ?, next_due_at = ?
        WHERE id = ?
        """,
        (iso_datetime(now), iso_datetime(next_due_at), rhythm_id),
    )
    await db.commit()
    updated = await get_rhythm(db, rhythm_id)
    if updated is None:
        raise RuntimeError("Updated rhythm could not be loaded")
    return updated
