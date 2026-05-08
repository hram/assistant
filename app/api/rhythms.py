from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends

from app.db.database import get_db
from app.models.rhythm import Rhythm, RhythmCreate, RhythmUpdate
from app.repositories import rhythm_repo
from app.services.time_format import comparable_datetime, format_relative_datetime


router = APIRouter(tags=["rhythms"])


@router.get("/rhythms")
async def list_rhythms(is_active: bool = True, db=Depends(get_db)):
    rhythms = await rhythm_repo.get_rhythms(db, is_active=is_active)
    now = datetime.now()
    return [_present_rhythm(rhythm, now) for rhythm in rhythms]


@router.post("/rhythms")
async def create_rhythm(payload: RhythmCreate, db=Depends(get_db)):
    rhythm = await rhythm_repo.create_rhythm(db, **payload.model_dump())
    return _present_rhythm(rhythm, datetime.now())


@router.get("/rhythms/{rhythm_id}")
async def get_rhythm(rhythm_id: int, db=Depends(get_db)):
    rhythm = await rhythm_repo.get_rhythm(db, rhythm_id)
    return _present_rhythm(rhythm, datetime.now()) if rhythm else None


@router.put("/rhythms/{rhythm_id}")
async def update_rhythm(rhythm_id: int, payload: RhythmUpdate, db=Depends(get_db)):
    rhythm = await rhythm_repo.update_rhythm(db, rhythm_id, **payload.model_dump(exclude_none=True))
    return _present_rhythm(rhythm, datetime.now())


@router.delete("/rhythms/{rhythm_id}")
async def delete_rhythm(rhythm_id: int, db=Depends(get_db)):
    await rhythm_repo.delete_rhythm(db, rhythm_id)
    return {"status": "deleted"}


@router.post("/rhythms/{rhythm_id}/done")
async def mark_rhythm_done(rhythm_id: int, payload: dict | None = None, db=Depends(get_db)):
    comment = None if payload is None else payload.get("comment")
    rhythm = await rhythm_repo.log_done(db, rhythm_id, comment=comment)
    return _present_rhythm(rhythm, datetime.now())


def _present_rhythm(rhythm: Rhythm, now: datetime) -> dict:
    data = rhythm.model_dump()
    display = {
        "last_done_at": format_relative_datetime(rhythm.last_done_at, now) if rhythm.last_done_at else None,
        "next_due_at": format_relative_datetime(rhythm.next_due_at, now) if rhythm.next_due_at else None,
    }
    if rhythm.next_due_at:
        due = comparable_datetime(rhythm.next_due_at)
        is_overdue = due < comparable_datetime(now)
        display["is_overdue"] = is_overdue
        display["next_due_label"] = "просрочено с" if is_overdue else "следующий раз"
    else:
        display["is_overdue"] = False
        display["next_due_label"] = None
    data["display"] = display
    return data
