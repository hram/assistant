from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import AsyncGenerator

import aiosqlite

from app.config import settings


PROJECT_ROOT = Path(__file__).resolve().parents[2]
MIGRATIONS_DIR = Path(__file__).resolve().parent / "migrations"
_initialized_db_paths: set[Path] = set()


def resolve_db_path() -> Path:
    db_path = Path(settings.DB_PATH)
    if db_path.is_absolute():
        return db_path
    return PROJECT_ROOT / db_path


async def configure_connection(db: aiosqlite.Connection) -> None:
    if settings.SQLITE_FAST_PRAGMAS:
        await db.execute("PRAGMA journal_mode = MEMORY")
        await db.execute("PRAGMA synchronous = OFF")
        await db.execute("PRAGMA temp_store = MEMORY")
    await db.execute("PRAGMA foreign_keys = ON")


async def init_db() -> None:
    """Run SQL migrations in filename order."""
    db_path = resolve_db_path()
    if db_path in _initialized_db_paths:
        return

    db_path.parent.mkdir(parents=True, exist_ok=True)

    migration_files = sorted(MIGRATIONS_DIR.glob("*.sql"), key=lambda path: path.name)
    async with aiosqlite.connect(db_path) as db:
        await configure_connection(db)
        for migration_file in migration_files:
            sql = migration_file.read_text(encoding="utf-8")
            if sql.strip():
                await db.executescript(sql)
        await _ensure_task_hierarchy(db)
        await db.commit()
    _initialized_db_paths.add(db_path)


async def _ensure_task_hierarchy(db: aiosqlite.Connection) -> None:
    cursor = await db.execute("PRAGMA table_info(tasks)")
    columns = {row[1] for row in await cursor.fetchall()}
    await cursor.close()

    if "parent_task_id" not in columns:
        await db.execute("ALTER TABLE tasks ADD COLUMN parent_task_id INTEGER REFERENCES tasks(id) ON DELETE SET NULL")
    await db.execute("CREATE INDEX IF NOT EXISTS idx_tasks_parent_task_id ON tasks(parent_task_id)")


async def get_db() -> AsyncGenerator[aiosqlite.Connection, None]:
    """FastAPI dependency returning a SQLite connection with foreign keys enabled."""
    await init_db()
    db_path = resolve_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)

    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        await configure_connection(db)
        try:
            yield db
        except Exception:
            await db.rollback()
            raise
        else:
            await db.commit()


@asynccontextmanager
async def get_db_context() -> AsyncGenerator[aiosqlite.Connection, None]:
    """Async DB context for workers and scripts outside FastAPI Depends."""
    await init_db()
    db_path = resolve_db_path()
    db_path.parent.mkdir(parents=True, exist_ok=True)

    async with aiosqlite.connect(db_path) as db:
        db.row_factory = aiosqlite.Row
        await configure_connection(db)
        try:
            yield db
        except Exception:
            await db.rollback()
            raise
        else:
            await db.commit()
