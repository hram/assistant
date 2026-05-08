from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

import aiosqlite

from app.models.task import Task, TaskHistoryEvent, TaskStatus

from ._helpers import iso_datetime, parse_datetime, parse_json


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _row_to_task(row: aiosqlite.Row) -> Task:
    return Task(
        id=row["id"],
        title=row["title"],
        description=row["description"],
        priority=row["priority"],
        goal_id=row["goal_id"],
        parent_task_id=row["parent_task_id"],
        scheduled_at=parse_datetime(row["scheduled_at"]),
        due_at=parse_datetime(row["due_at"]),
        status=TaskStatus(row["status"]),
        closed_at=parse_datetime(row["closed_at"]),
        created_at=parse_datetime(row["created_at"]) or _now(),
        updated_at=parse_datetime(row["updated_at"]) or _now(),
    )


def _row_to_history(row: aiosqlite.Row) -> TaskHistoryEvent:
    return TaskHistoryEvent(
        id=row["id"],
        task_id=row["task_id"],
        event_type=row["event_type"],
        old_value=row["old_value"],
        new_value=row["new_value"],
        comment=row["comment"],
        created_at=parse_datetime(row["created_at"]) or _now(),
    )


async def add_history_event(
    db: aiosqlite.Connection,
    task_id: int,
    event_type: str,
    old_value: str | None = None,
    new_value: str | None = None,
    comment: str | None = None,
) -> None:
    await db.execute(
        """
        INSERT INTO task_history (task_id, event_type, old_value, new_value, comment, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        """,
        (task_id, event_type, old_value, new_value, comment, iso_datetime(_now())),
    )
    await db.commit()


async def create_task(
    db: aiosqlite.Connection,
    title: str,
    description: str | None = None,
    priority: int = 2,
    goal_id: int | None = None,
    parent_task_id: int | None = None,
    scheduled_at: datetime | None = None,
    due_at: datetime | None = None,
    status: TaskStatus | str = TaskStatus.TODO,
    closed_at: datetime | None = None,
) -> Task:
    status_value = status.value if isinstance(status, TaskStatus) else str(status)
    if status_value in {TaskStatus.DONE.value, TaskStatus.CANCELLED.value} and closed_at is None:
        closed_at = _now()

    now = _now()
    cursor = await db.execute(
        """
        INSERT INTO tasks (
            title, description, status, priority, goal_id, parent_task_id, scheduled_at, due_at, closed_at, created_at, updated_at
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            title,
            description,
            status_value,
            priority,
            goal_id,
            parent_task_id,
            iso_datetime(scheduled_at),
            iso_datetime(due_at),
            iso_datetime(closed_at),
            iso_datetime(now),
            iso_datetime(now),
        ),
    )
    task_id = cursor.lastrowid
    await cursor.close()
    await add_history_event(
        db,
        task_id=task_id,
        event_type="created",
        new_value=title,
    )
    row_cursor = await db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,))
    row = await row_cursor.fetchone()
    await row_cursor.close()
    await db.commit()
    if row is None:
        raise RuntimeError("Inserted task could not be loaded")
    return _row_to_task(row)


async def get_task(db: aiosqlite.Connection, task_id: int) -> Task | None:
    cursor = await db.execute("SELECT * FROM tasks WHERE id = ?", (task_id,))
    row = await cursor.fetchone()
    await cursor.close()
    return _row_to_task(row) if row else None


async def get_tasks(
    db: aiosqlite.Connection,
    status: TaskStatus | str | None = None,
    goal_id: int | None = None,
    parent_task_id: int | None = None,
    limit: int = 100,
) -> list[Task]:
    query = "SELECT * FROM tasks"
    clauses: list[str] = []
    params: list[Any] = []

    if status is not None:
        clauses.append("status = ?")
        params.append(status.value if isinstance(status, TaskStatus) else str(status))
    if goal_id is not None:
        clauses.append("goal_id = ?")
        params.append(goal_id)
    if parent_task_id is not None:
        clauses.append("parent_task_id = ?")
        params.append(parent_task_id)
    if clauses:
        query += " WHERE " + " AND ".join(clauses)
    query += " ORDER BY created_at DESC, id DESC LIMIT ?"
    params.append(limit)

    cursor = await db.execute(query, params)
    rows = await cursor.fetchall()
    await cursor.close()
    return [_row_to_task(row) for row in rows]


async def update_task(db: aiosqlite.Connection, task_id: int, **kwargs) -> Task:
    current = await get_task(db, task_id)
    if current is None:
        raise ValueError(f"Task {task_id} not found")

    old_snapshot = current.model_dump()
    updates: dict[str, Any] = {}
    if "title" in kwargs and kwargs["title"] is not None:
        updates["title"] = kwargs["title"]
    if "description" in kwargs and kwargs["description"] is not None:
        updates["description"] = kwargs["description"]
    if "priority" in kwargs and kwargs["priority"] is not None:
        updates["priority"] = kwargs["priority"]
    if "goal_id" in kwargs and kwargs["goal_id"] is not None:
        updates["goal_id"] = kwargs["goal_id"]
    if "parent_task_id" in kwargs:
        updates["parent_task_id"] = kwargs["parent_task_id"]
    if "scheduled_at" in kwargs and kwargs["scheduled_at"] is not None:
        updates["scheduled_at"] = iso_datetime(kwargs["scheduled_at"])
    if "due_at" in kwargs and kwargs["due_at"] is not None:
        updates["due_at"] = iso_datetime(kwargs["due_at"])
    if "closed_at" in kwargs:
        updates["closed_at"] = iso_datetime(kwargs["closed_at"]) if kwargs["closed_at"] is not None else None
    if "status" in kwargs and kwargs["status"] is not None:
        status_value = kwargs["status"].value if isinstance(kwargs["status"], TaskStatus) else str(kwargs["status"])
        updates["status"] = status_value
        if status_value in {TaskStatus.DONE.value, TaskStatus.CANCELLED.value}:
            updates.setdefault("closed_at", iso_datetime(_now()))
        elif "closed_at" not in kwargs:
            updates.setdefault("closed_at", None)

    if not updates:
        return current

    updates["updated_at"] = iso_datetime(_now())

    set_parts = ", ".join(f"{column} = ?" for column in updates)
    params = list(updates.values()) + [task_id]
    await db.execute(f"UPDATE tasks SET {set_parts} WHERE id = ?", params)

    if "status" in updates and updates["status"] != current.status.value:
        await add_history_event(
            db,
            task_id=task_id,
            event_type="status_change",
            old_value=current.status.value,
            new_value=updates["status"],
        )

    await add_history_event(
        db,
        task_id=task_id,
        event_type="updated",
        old_value=str(old_snapshot),
        new_value=str({**old_snapshot, **updates}),
    )

    row = await get_task(db, task_id)
    await db.commit()
    if row is None:
        raise RuntimeError("Updated task could not be loaded")
    return row


async def delete_task(db: aiosqlite.Connection, task_id: int) -> None:
    task = await get_task(db, task_id)
    if task is None:
        return
    await add_history_event(
        db,
        task_id=task_id,
        event_type="deleted",
        old_value=task.title,
    )
    await db.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
    await db.commit()


async def get_task_history(
    db: aiosqlite.Connection,
    task_id: int,
) -> list[TaskHistoryEvent]:
    cursor = await db.execute(
        "SELECT * FROM task_history WHERE task_id = ? ORDER BY created_at ASC, id ASC",
        (task_id,),
    )
    rows = await cursor.fetchall()
    await cursor.close()
    return [_row_to_history(row) for row in rows]
