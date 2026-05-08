from __future__ import annotations

from datetime import datetime, timezone

import aiosqlite

from app.models.memory import Memory, MemoryCategory

from ._helpers import iso_datetime, parse_datetime


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _row_to_memory(row: aiosqlite.Row) -> Memory:
    category = row["category"]
    return Memory(
        id=row["id"],
        content=row["content"],
        category=MemoryCategory(category) if category else None,
        source=row["source"],
        importance=row["importance"],
        created_at=parse_datetime(row["created_at"]) or _now(),
        last_used_at=parse_datetime(row["last_used_at"]),
    )


async def create_memory(
    db: aiosqlite.Connection,
    content: str,
    category: MemoryCategory | str | None = None,
    source: str = "dialog",
    importance: int = 2,
) -> Memory:
    category_value = category.value if isinstance(category, MemoryCategory) else category
    now = _now()
    cursor = await db.execute(
        """
        INSERT INTO memories (content, category, source, importance, created_at)
        VALUES (?, ?, ?, ?, ?)
        """,
        (content, category_value, source, importance, iso_datetime(now)),
    )
    memory_id = cursor.lastrowid
    await cursor.close()
    await db.commit()

    memory = await get_memory(db, memory_id)
    if memory is None:
        raise RuntimeError("Inserted memory could not be loaded")
    return memory


async def get_memory(db: aiosqlite.Connection, memory_id: int) -> Memory | None:
    cursor = await db.execute("SELECT * FROM memories WHERE id = ?", (memory_id,))
    row = await cursor.fetchone()
    await cursor.close()
    return _row_to_memory(row) if row else None


async def get_memories(
    db: aiosqlite.Connection,
    limit: int = 50,
    category: str | MemoryCategory | None = None,
) -> list[Memory]:
    query = "SELECT * FROM memories"
    params: list[object] = []
    if category is not None:
        query += " WHERE category = ?"
        params.append(category.value if isinstance(category, MemoryCategory) else str(category))
    query += " ORDER BY created_at DESC, id DESC LIMIT ?"
    params.append(limit)

    cursor = await db.execute(query, params)
    rows = await cursor.fetchall()
    await cursor.close()
    return [_row_to_memory(row) for row in rows]


async def search_memories(
    db: aiosqlite.Connection,
    keywords: list[str],
    limit: int = 5,
) -> list[Memory]:
    params: list[object] = []
    if keywords:
        clauses = []
        for keyword in keywords:
            clauses.append("content LIKE ?")
            params.append(f"%{keyword}%")
        query = "SELECT * FROM memories WHERE " + " OR ".join(clauses)
        query += " ORDER BY importance ASC, created_at DESC, id DESC LIMIT ?"
    else:
        query = "SELECT * FROM memories ORDER BY created_at DESC, id DESC LIMIT ?"
    params.append(limit)

    cursor = await db.execute(query, params)
    rows = await cursor.fetchall()
    await cursor.close()

    memories = [_row_to_memory(row) for row in rows]
    if memories:
        now = iso_datetime(_now())
        ids = [memory.id for memory in memories]
        placeholders = ", ".join("?" for _ in ids)
        await db.execute(f"UPDATE memories SET last_used_at = ? WHERE id IN ({placeholders})", [now, *ids])
        await db.commit()
    return memories


async def find_similar(
    db: aiosqlite.Connection,
    content: str,
    threshold: float = 0.8,
) -> Memory | None:
    del threshold
    words = content.split()[:3]
    if not words:
        return None
    pattern = "%" + "%".join(words) + "%"
    cursor = await db.execute("SELECT * FROM memories WHERE content LIKE ? LIMIT 1", (pattern,))
    row = await cursor.fetchone()
    await cursor.close()
    return _row_to_memory(row) if row else None


async def delete_memory(db: aiosqlite.Connection, memory_id: int) -> None:
    await db.execute("DELETE FROM memories WHERE id = ?", (memory_id,))
    await db.commit()


async def get_recent_memories(
    db: aiosqlite.Connection,
    limit: int = 10,
) -> list[Memory]:
    return await get_memories(db, limit=limit)


async def count_memories(db: aiosqlite.Connection) -> int:
    cursor = await db.execute("SELECT COUNT(*) AS cnt FROM memories")
    row = await cursor.fetchone()
    await cursor.close()
    return int(row["cnt"]) if row else 0
