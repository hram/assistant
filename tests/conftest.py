from __future__ import annotations

import aiosqlite
import pytest_asyncio
from httpx import ASGITransport, AsyncClient

from app.config import settings
from app.db.database import _initialized_db_paths, configure_connection, init_db
from app.dependencies import _create_llm_provider
from app.main import app


# Keep these fixtures fast. See TESTING.md before adding custom DB setup.
@pytest_asyncio.fixture
async def client(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "DB_PATH", str(tmp_path / "assistant.db"))
    monkeypatch.setattr(settings, "SQLITE_FAST_PRAGMAS", True)
    _initialized_db_paths.discard(tmp_path / "assistant.db")
    app.dependency_overrides.clear()
    _create_llm_provider.cache_clear()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()


@pytest_asyncio.fixture
async def mock_db(tmp_path, monkeypatch):
    db_path = tmp_path / "assistant.db"
    monkeypatch.setattr(settings, "DB_PATH", str(db_path))
    monkeypatch.setattr(settings, "SQLITE_FAST_PRAGMAS", True)
    _initialized_db_paths.discard(db_path)
    await init_db()
    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        await configure_connection(db)
        yield db
