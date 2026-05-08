from __future__ import annotations

from fastapi import APIRouter, Depends

from app.db.database import get_db
from app.dependencies import get_llm
from app.models.message import ChatRequest
from app.services.agent.agent import Agent

router = APIRouter(tags=["chat"])


@router.post("/chat")
async def chat(
    request: ChatRequest,
    db=Depends(get_db),
    llm=Depends(get_llm),
):
    agent = Agent(llm=llm)
    response_text = await agent.handle_message(user_text=request.message, db=db)
    return {"response": response_text}


@router.get("/chat/history")
async def get_history(
    limit: int = 50,
    db=Depends(get_db),
):
    from app.repositories import message_repo

    messages = await message_repo.get_recent_messages(db, limit=limit)
    return {"messages": messages}
