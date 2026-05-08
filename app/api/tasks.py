from __future__ import annotations

from fastapi import APIRouter, Depends

from app.db.database import get_db
from app.models.task import TaskCreate, TaskStatus, TaskUpdate
from app.repositories import task_repo


router = APIRouter(tags=["tasks"])


@router.get("/tasks")
async def list_tasks(
    status: TaskStatus | None = None,
    goal_id: int | None = None,
    parent_task_id: int | None = None,
    limit: int = 100,
    db=Depends(get_db),
):
    return await task_repo.get_tasks(db, status=status, goal_id=goal_id, parent_task_id=parent_task_id, limit=limit)


@router.post("/tasks")
async def create_task(payload: TaskCreate, db=Depends(get_db)):
    return await task_repo.create_task(db, **payload.model_dump())


@router.get("/tasks/{task_id}")
async def get_task(task_id: int, db=Depends(get_db)):
    return await task_repo.get_task(db, task_id)


@router.put("/tasks/{task_id}")
async def update_task(task_id: int, payload: TaskUpdate, db=Depends(get_db)):
    return await task_repo.update_task(db, task_id, **payload.model_dump(exclude_none=True))


@router.delete("/tasks/{task_id}")
async def delete_task(task_id: int, db=Depends(get_db)):
    await task_repo.delete_task(db, task_id)
    return {"status": "deleted"}


@router.get("/tasks/{task_id}/history")
async def task_history(task_id: int, db=Depends(get_db)):
    return await task_repo.get_task_history(db, task_id)
