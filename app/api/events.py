from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncGenerator

from fastapi import APIRouter
from fastapi.responses import StreamingResponse


router = APIRouter(tags=["events"])
_subscribers: list[asyncio.Queue] = []


async def push_event(data: dict) -> None:
    stale = []
    for queue in list(_subscribers):
        try:
            await queue.put(data)
        except Exception:
            stale.append(queue)
    for queue in stale:
        if queue in _subscribers:
            _subscribers.remove(queue)


async def _event_generator(queue: asyncio.Queue) -> AsyncGenerator[str, None]:
    try:
        yield 'data: {"type": "ping"}\n\n'
        while True:
            try:
                data = await asyncio.wait_for(queue.get(), timeout=30.0)
            except asyncio.TimeoutError:
                data = {"type": "ping"}
            yield f"data: {json.dumps(data, ensure_ascii=False)}\n\n"
    except asyncio.CancelledError:
        pass
    finally:
        if queue in _subscribers:
            _subscribers.remove(queue)


@router.get("/api/events")
async def events():
    queue = asyncio.Queue()
    _subscribers.append(queue)
    return StreamingResponse(
        _event_generator(queue),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        },
    )
