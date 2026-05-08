from __future__ import annotations

from fastapi import APIRouter, Depends

from app.db.database import get_db
from app.repositories import memory_repo


router = APIRouter(tags=["memories"])


@router.get("/memories")
async def list_memories(
    limit: int = 50,
    category: str | None = None,
    db=Depends(get_db),
):
    return await memory_repo.get_memories(db, limit=limit, category=category)


@router.delete("/memories/{memory_id}")
async def delete_memory(memory_id: int, db=Depends(get_db)):
    await memory_repo.delete_memory(db, memory_id)
    return {"status": "deleted"}
