from __future__ import annotations

from datetime import datetime

import aiosqlite

from app.models.message import Message, MessageRole


def _parse_datetime(value: str | datetime | None) -> datetime:
    if isinstance(value, datetime):
        return value
    if value is None:
        return datetime.utcnow()
    return datetime.fromisoformat(value.replace(" ", "T"))


def _row_to_message(row: aiosqlite.Row) -> Message:
    return Message(
        id=row["id"],
        role=MessageRole(row["role"]),
        content=row["content"],
        source=row["source"],
        created_at=_parse_datetime(row["created_at"]),
    )


async def save_message(
    db: aiosqlite.Connection,
    role: MessageRole,
    content: str,
    source: str = "dialog",
) -> Message:
    """Сохранить сообщение и вернуть с id и created_at."""
    cursor = await db.execute(
        "INSERT INTO messages (role, content, source) VALUES (?, ?, ?)",
        (role.value, content, source),
    )
    row_id = cursor.lastrowid
    await cursor.close()

    row_cursor = await db.execute("SELECT * FROM messages WHERE id = ?", (row_id,))
    row = await row_cursor.fetchone()
    await row_cursor.close()
    if row is None:
        raise RuntimeError("Failed to load inserted message")
    return _row_to_message(row)


async def get_recent_messages(
    db: aiosqlite.Connection,
    limit: int = 50,
) -> list[Message]:
    """Последние N сообщений, отсортированные по created_at ASC."""
    if limit <= 0:
        return []

    cursor = await db.execute(
        """
        SELECT *
        FROM (
            SELECT *
            FROM messages
            ORDER BY created_at DESC, id DESC
            LIMIT ?
        )
        ORDER BY created_at ASC, id ASC
        """,
        (limit,),
    )
    rows = await cursor.fetchall()
    await cursor.close()
    return [_row_to_message(row) for row in rows]


async def get_messages_for_context(
    db: aiosqlite.Connection,
    limit: int = 20,
) -> list[Message]:
    """Последние N сообщений для передачи в LLM."""
    if limit <= 0:
        return []

    cursor = await db.execute(
        """
        SELECT *
        FROM (
            SELECT *
            FROM messages
            WHERE role IN ('user', 'assistant')
            ORDER BY created_at DESC, id DESC
            LIMIT ?
        )
        ORDER BY created_at ASC, id ASC
        """,
        (limit,),
    )
    rows = await cursor.fetchall()
    await cursor.close()
    return [_row_to_message(row) for row in rows]
