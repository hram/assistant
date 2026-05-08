from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import aiosqlite

from app.models.goal import Goal, GoalStatus

from ._helpers import iso_date, iso_datetime, parse_date, parse_datetime


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _row_to_goal(row: aiosqlite.Row) -> Goal:
    return Goal(
        id=row["id"],
        title=row["title"],
        description=row["description"],
        status=GoalStatus(row["status"]),
        target_metric=row["target_metric"],
        current_metric=row["current_metric"],
        metric_unit=row["metric_unit"],
        deadline=parse_date(row["deadline"]),
        created_at=parse_datetime(row["created_at"]) or _now(),
        updated_at=parse_datetime(row["updated_at"]) or _now(),
    )


async def create_goal(db: aiosqlite.Connection, **kwargs) -> Goal:
    now = _now()
    cursor = await db.execute(
        """
        INSERT INTO goals (
            title, description, status, target_metric, current_metric, metric_unit, deadline, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            kwargs["title"],
            kwargs.get("description"),
            GoalStatus.ACTIVE.value,
            kwargs.get("target_metric"),
            0,
            kwargs.get("metric_unit"),
            iso_date(kwargs.get("deadline")),
            iso_datetime(now),
            iso_datetime(now),
        ),
    )
    goal_id = cursor.lastrowid
    await cursor.close()
    await db.commit()
    goal = await get_goal(db, goal_id)
    if goal is None:
        raise RuntimeError("Created goal could not be loaded")
    return goal


async def get_goal(db: aiosqlite.Connection, goal_id: int) -> Goal | None:
    cursor = await db.execute("SELECT * FROM goals WHERE id = ?", (goal_id,))
    row = await cursor.fetchone()
    await cursor.close()
    return _row_to_goal(row) if row else None


async def get_goals(db: aiosqlite.Connection, status: str | None = None) -> list[Goal]:
    query = "SELECT * FROM goals"
    params: list[Any] = []
    if status is not None:
        query += " WHERE status = ?"
        params.append(status.value if isinstance(status, GoalStatus) else str(status))
    query += " ORDER BY created_at DESC, id DESC"
    cursor = await db.execute(query, params)
    rows = await cursor.fetchall()
    await cursor.close()
    return [_row_to_goal(row) for row in rows]


async def update_goal(db: aiosqlite.Connection, goal_id: int, **kwargs) -> Goal:
    current = await get_goal(db, goal_id)
    if current is None:
        raise ValueError(f"Goal {goal_id} not found")

    updates: dict[str, Any] = {}
    if kwargs.get("title") is not None:
        updates["title"] = kwargs["title"]
    if kwargs.get("description") is not None:
        updates["description"] = kwargs["description"]
    if kwargs.get("status") is not None:
        updates["status"] = (
            kwargs["status"].value if isinstance(kwargs["status"], GoalStatus) else str(kwargs["status"])
        )
    if kwargs.get("target_metric") is not None:
        updates["target_metric"] = kwargs["target_metric"]
    if kwargs.get("metric_unit") is not None:
        updates["metric_unit"] = kwargs["metric_unit"]
    if "deadline" in kwargs and kwargs["deadline"] is not None:
        updates["deadline"] = iso_date(kwargs["deadline"])

    if not updates:
        return current

    updates["updated_at"] = iso_datetime(_now())
    set_parts = ", ".join(f"{column} = ?" for column in updates)
    params = list(updates.values()) + [goal_id]
    await db.execute(f"UPDATE goals SET {set_parts} WHERE id = ?", params)
    await db.commit()
    goal = await get_goal(db, goal_id)
    if goal is None:
        raise RuntimeError("Updated goal could not be loaded")
    return goal


async def delete_goal(db: aiosqlite.Connection, goal_id: int) -> None:
    await db.execute("DELETE FROM goals WHERE id = ?", (goal_id,))
    await db.commit()


async def log_metric(
    db: aiosqlite.Connection,
    goal_id: int,
    value: float,
    comment: str | None = None,
) -> Goal:
    goal = await get_goal(db, goal_id)
    if goal is None:
        raise ValueError(f"Goal {goal_id} not found")

    new_metric = (goal.current_metric or 0) + value
    now = _now()
    await db.execute(
        """
        INSERT INTO goal_metric_log (goal_id, value, comment, logged_at)
        VALUES (?, ?, ?, ?)
        """,
        (goal_id, value, comment, iso_datetime(now)),
    )
    await db.execute(
        """
        UPDATE goals
        SET current_metric = ?, updated_at = ?
        WHERE id = ?
        """,
        (new_metric, iso_datetime(now), goal_id),
    )
    await db.commit()
    updated = await get_goal(db, goal_id)
    if updated is None:
        raise RuntimeError("Updated goal could not be loaded")
    return updated
