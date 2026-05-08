from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone

import aiosqlite

from ._helpers import iso_datetime, parse_datetime


@dataclass(frozen=True)
class Reminder:
    id: int
    source_type: str
    source_id: int | None
    priority: str
    scheduled_at: datetime
    message: str | None
    delivered_at: datetime | None
    acknowledged_at: datetime | None
    created_at: datetime


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _row_to_reminder(row: aiosqlite.Row) -> Reminder:
    scheduled_at = parse_datetime(row["scheduled_at"])
    created_at = parse_datetime(row["created_at"])
    return Reminder(
        id=row["id"],
        source_type=row["source_type"],
        source_id=row["source_id"],
        priority=row["priority"],
        scheduled_at=scheduled_at or _now(),
        message=row["message"],
        delivered_at=parse_datetime(row["delivered_at"]),
        acknowledged_at=parse_datetime(row["acknowledged_at"]),
        created_at=created_at or _now(),
    )


async def create_reminder(
    db: aiosqlite.Connection,
    source_type: str,
    source_id: int | None,
    priority: str,
    scheduled_at: datetime | str,
    message: str | None = None,
) -> Reminder:
    now = _now()
    cursor = await db.execute(
        """
        INSERT INTO reminder_queue (
            source_type, source_id, priority, scheduled_at, message, created_at
        ) VALUES (?, ?, ?, ?, ?, ?)
        """,
        (source_type, source_id, priority, iso_datetime(scheduled_at), message, iso_datetime(now)),
    )
    reminder_id = cursor.lastrowid
    await cursor.close()
    await db.commit()

    reminder = await get_reminder(db, reminder_id)
    if reminder is None:
        raise RuntimeError("Inserted reminder could not be loaded")
    return reminder


async def get_reminder(db: aiosqlite.Connection, reminder_id: int) -> Reminder | None:
    cursor = await db.execute("SELECT * FROM reminder_queue WHERE id = ?", (reminder_id,))
    row = await cursor.fetchone()
    await cursor.close()
    return _row_to_reminder(row) if row else None


async def exists(
    db: aiosqlite.Connection,
    source_type: str,
    source_id: int | None,
    scheduled_at: datetime | str,
) -> bool:
    cursor = await db.execute(
        """
        SELECT 1
        FROM reminder_queue
        WHERE source_type = ?
          AND source_id IS ?
          AND scheduled_at = ?
          AND delivered_at IS NULL
        LIMIT 1
        """,
        (source_type, source_id, iso_datetime(scheduled_at)),
    )
    row = await cursor.fetchone()
    await cursor.close()
    return row is not None


async def get_pending(
    db: aiosqlite.Connection,
    before: datetime | str,
) -> list[Reminder]:
    cursor = await db.execute(
        """
        SELECT *
        FROM reminder_queue
        WHERE scheduled_at <= ?
          AND delivered_at IS NULL
        ORDER BY
          CASE priority WHEN 'hard' THEN 0 ELSE 1 END,
          scheduled_at ASC,
          id ASC
        """,
        (iso_datetime(before),),
    )
    rows = await cursor.fetchall()
    await cursor.close()
    return [_row_to_reminder(row) for row in rows]


async def mark_delivered(db: aiosqlite.Connection, reminder_id: int) -> None:
    await db.execute(
        "UPDATE reminder_queue SET delivered_at = ? WHERE id = ?",
        (iso_datetime(_now()), reminder_id),
    )
    await db.commit()


async def mark_acknowledged(db: aiosqlite.Connection, reminder_id: int) -> None:
    await db.execute(
        "UPDATE reminder_queue SET acknowledged_at = ? WHERE id = ?",
        (iso_datetime(_now()), reminder_id),
    )
    await db.commit()


async def list_reminders(
    db: aiosqlite.Connection,
    limit: int = 50,
) -> list[Reminder]:
    cursor = await db.execute(
        "SELECT * FROM reminder_queue ORDER BY scheduled_at DESC, id DESC LIMIT ?",
        (limit,),
    )
    rows = await cursor.fetchall()
    await cursor.close()
    return [_row_to_reminder(row) for row in rows]
