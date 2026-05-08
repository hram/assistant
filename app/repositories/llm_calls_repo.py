from __future__ import annotations

from datetime import datetime, timezone

import aiosqlite

from ._helpers import iso_datetime


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def log_call(
    db: aiosqlite.Connection,
    source: str,
    prompt_chars: int,
    response_chars: int,
    duration_ms: int | None = None,
) -> None:
    await db.execute(
        """
        INSERT INTO llm_calls (
            source, prompt_chars, response_chars,
            prompt_tokens_approx, response_tokens_approx,
            duration_ms, created_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?)
        """,
        (
            source,
            prompt_chars,
            response_chars,
            prompt_chars // 4,
            response_chars // 4,
            duration_ms,
            iso_datetime(_now()),
        ),
    )
    await db.commit()


async def get_stats(db: aiosqlite.Connection, days: int = 7) -> dict:
    cursor = await db.execute(
        """
        SELECT
            COUNT(*) AS total_calls,
            SUM(prompt_tokens_approx) AS total_prompt_tokens,
            SUM(response_tokens_approx) AS total_response_tokens,
            SUM(prompt_tokens_approx + response_tokens_approx) AS total_tokens,
            AVG(duration_ms) AS avg_duration_ms
        FROM llm_calls
        WHERE created_at >= datetime('now', ? || ' days')
        """,
        (f"-{days}",),
    )
    row = await cursor.fetchone()
    await cursor.close()

    source_cursor = await db.execute(
        """
        SELECT
            source,
            COUNT(*) AS calls,
            SUM(prompt_tokens_approx + response_tokens_approx) AS tokens
        FROM llm_calls
        WHERE created_at >= datetime('now', ? || ' days')
        GROUP BY source
        ORDER BY calls DESC, source ASC
        """,
        (f"-{days}",),
    )
    source_rows = await source_cursor.fetchall()
    await source_cursor.close()

    return {
        "period_days": days,
        "total_calls": row["total_calls"] or 0,
        "total_tokens_approx": row["total_tokens"] or 0,
        "total_prompt_tokens": row["total_prompt_tokens"] or 0,
        "total_response_tokens": row["total_response_tokens"] or 0,
        "avg_duration_ms": round(row["avg_duration_ms"] or 0),
        "by_source": [dict(source_row) for source_row in source_rows],
    }


async def get_recent_calls(
    db: aiosqlite.Connection,
    limit: int = 20,
) -> list[dict]:
    cursor = await db.execute(
        """
        SELECT
            source, prompt_chars, response_chars,
            prompt_tokens_approx, response_tokens_approx,
            duration_ms, created_at
        FROM llm_calls
        ORDER BY created_at DESC, id DESC
        LIMIT ?
        """,
        (limit,),
    )
    rows = await cursor.fetchall()
    await cursor.close()
    return [dict(row) for row in rows]
