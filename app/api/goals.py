from __future__ import annotations

from fastapi import APIRouter, Depends

from app.db.database import get_db
from app.models.goal import GoalCreate, GoalUpdate
from app.repositories import goal_repo


router = APIRouter(tags=["goals"])


@router.get("/goals")
async def list_goals(status: str | None = None, db=Depends(get_db)):
    return await goal_repo.get_goals(db, status=status)


@router.post("/goals")
async def create_goal(payload: GoalCreate, db=Depends(get_db)):
    return await goal_repo.create_goal(db, **payload.model_dump())


@router.get("/goals/{goal_id}")
async def get_goal(goal_id: int, db=Depends(get_db)):
    return await goal_repo.get_goal(db, goal_id)


@router.put("/goals/{goal_id}")
async def update_goal(goal_id: int, payload: GoalUpdate, db=Depends(get_db)):
    return await goal_repo.update_goal(db, goal_id, **payload.model_dump(exclude_none=True))


@router.delete("/goals/{goal_id}")
async def delete_goal(goal_id: int, db=Depends(get_db)):
    await goal_repo.delete_goal(db, goal_id)
    return {"status": "deleted"}


@router.post("/goals/{goal_id}/metric")
async def log_goal_metric(goal_id: int, payload: dict, db=Depends(get_db)):
    return await goal_repo.log_metric(db, goal_id, value=payload["value"], comment=payload.get("comment"))
