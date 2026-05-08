from __future__ import annotations

from contextlib import asynccontextmanager
import logging
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from app.api.chat import router as chat_router
from app.api.events import router as events_router
from app.api.goals import router as goals_router
from app.api.memories import router as memories_router
from app.api.rhythms import router as rhythms_router
from app.api.system import router as system_router
from app.api.tasks import router as tasks_router
from app.api.webhooks import router as webhooks_router
from app.config import settings
from app.db.database import init_db
from app.dependencies import get_llm


APP_DIR = Path(__file__).resolve().parent
templates = Jinja2Templates(directory=str(APP_DIR / "templates"))
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()
    try:
        provider = get_llm()
        logger.info("LLM provider initialized: %s", provider.get_model_name())
    except Exception as exc:
        logger.error("LLM provider init failed: %s", exc)
    yield


app = FastAPI(title=settings.APP_NAME, lifespan=lifespan)
app.mount("/static", StaticFiles(directory=str(APP_DIR / "static")), name="static")

app.include_router(system_router)
app.include_router(events_router)
app.include_router(chat_router, prefix="/api")
app.include_router(tasks_router, prefix="/api")
app.include_router(goals_router, prefix="/api")
app.include_router(rhythms_router, prefix="/api")
app.include_router(memories_router, prefix="/api")
app.include_router(webhooks_router, prefix="/api")


@app.get("/", response_class=HTMLResponse)
async def index(request: Request) -> HTMLResponse:
    return templates.TemplateResponse(
        request=request,
        name="index.html",
        context={"app_name": settings.APP_NAME},
    )
