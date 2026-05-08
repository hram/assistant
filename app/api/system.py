from __future__ import annotations

from datetime import datetime

from fastapi import APIRouter, Depends
from fastapi.responses import PlainTextResponse

from app.api import not_implemented_response
from app.db.database import get_db
from app.dependencies import get_llm
from app.models.message import MessageRole
from app.integrations.registry import get_pull_integrations
from app.repositories import llm_calls_repo, reminder_repo
from app.repositories import message_repo
from app.services.agent.agent import Agent
from app.services.delivery_service import DeliveryService
from app.services.llm.base import LLMMessage
from app.services.context.builder import BuildContext, ContextBuilder
from app.services.context.sources.goals import GoalsSource
from app.services.context.sources.memories import MemoriesSource
from app.services.context.sources.rhythms import RhythmsSource
from app.services.context.sources.running import RunningSource
from app.services.context.sources.tasks import TasksSource
from app.services.scheduler_service import SchedulerService


router = APIRouter()


@router.get("/health")
async def health(db=Depends(get_db)) -> dict[str, str]:
    try:
        await db.execute("SELECT 1")
        db_status = "ok"
    except Exception:
        db_status = "error"

    try:
        llm = get_llm()
        llm_status = llm.get_model_name()
    except Exception as exc:
        llm_status = f"error: {exc}"

    return {"status": "ok", "db": db_status, "llm": llm_status}


@router.get("/api/status")
async def status() -> object:
    return not_implemented_response()


@router.get("/api/context/debug")
async def debug_context(message: str = "привет", db=Depends(get_db)) -> dict:
    builder = ContextBuilder(
        sources=[
            RhythmsSource(),
            TasksSource(),
            GoalsSource(),
            MemoriesSource(),
            RunningSource(),
        ]
    )
    built = await builder.build(
        BuildContext(
            user_message=message,
            current_time=datetime.now(),
            db=db,
            trigger="dialog",
        )
    )
    return {
        "context_text": built.text,
        "active_sources": built.active_sources,
        "pruned_sources": built.pruned_sources,
        "scores": built.scores,
    }


@router.get("/api/debug/llm-prompt")
async def debug_llm_prompt(
    message: str = "привет",
    format: str = "json",
    db=Depends(get_db),
    llm=Depends(get_llm),
):
    agent = Agent(llm=llm)
    direct_intent = agent._parse_direct_task_intent(message) is not None

    history = await message_repo.get_messages_for_context(db, limit=19)
    built_context = await agent.context_builder.build(
        BuildContext(
            user_message=message,
            current_time=datetime.now(),
            db=db,
            trigger="dialog",
        )
    )
    system = agent._build_system(built_context.text)
    llm_messages = agent._format_history_for_llm(history)
    llm_messages.append(
        LLMMessage(
            role=MessageRole.USER.value,
            content=f"[{agent._format_datetime(datetime.now())}] {message}",
        )
    )

    prompt = None
    if hasattr(llm, "_build_prompt"):
        prompt = llm._build_prompt(llm_messages, system, expect_json=False)

    if format == "text":
        return PlainTextResponse(prompt or "")

    return {
        "provider": llm.get_model_name(),
        "direct_intent": direct_intent,
        "system": system,
        "messages": [{"role": message.role, "content": message.content} for message in llm_messages],
        "prompt": prompt,
        "prompt_chars": len(prompt) if prompt else None,
    }


@router.post("/api/debug/schedule")
async def debug_schedule(db=Depends(get_db)) -> dict:
    created = await SchedulerService(db).run()
    reminders = await reminder_repo.list_reminders(db, limit=20)
    return {"created": created, "reminders": reminders}


@router.post("/api/debug/deliver")
async def debug_deliver(db=Depends(get_db), llm=Depends(get_llm)) -> dict:
    delivered = await DeliveryService(db, llm=llm).run()
    reminders = await reminder_repo.list_reminders(db, limit=20)
    return {"delivered": delivered, "reminders": reminders}


@router.get("/api/stats/llm")
async def llm_stats(days: int = 7, db=Depends(get_db)) -> dict:
    return await llm_calls_repo.get_stats(db, days=days)


@router.get("/api/stats/llm/recent")
async def llm_recent(limit: int = 20, db=Depends(get_db)) -> list[dict]:
    return await llm_calls_repo.get_recent_calls(db, limit=limit)


@router.get("/api/integrations/status")
async def integrations_status() -> dict:
    result = []
    for integration in get_pull_integrations():
        status = {"name": integration.name, "enabled": integration.enabled}
        if integration.enabled:
            try:
                ctx = await integration.fetch()
            except Exception as exc:
                status["status"] = "error"
                status["error"] = str(exc)
            else:
                status["status"] = "ok" if ctx else "no_data"
                status["summary"] = ctx.summary if ctx else None
                status["data"] = ctx.data if ctx else None
        else:
            status["status"] = "disabled"
        result.append(status)
    return {"integrations": result}
