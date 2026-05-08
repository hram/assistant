# Мини-этап — Мониторинг LLM вызовов

## Контекст

Продолжение проекта **Personal AI Assistant**. Этапы 1-6 выполнены.

Цель: знать как часто вызывается LLM, откуда, и сколько примерно токенов тратится.

---

## Новая таблица — добавить миграцию

### app/db/migrations/003_llm_calls.sql

```sql
CREATE TABLE IF NOT EXISTS llm_calls (
    id                     INTEGER PRIMARY KEY AUTOINCREMENT,
    source                 TEXT NOT NULL,   -- 'dialog' | 'wakeup' | 'memory' | 'delivery'
    prompt_chars           INTEGER NOT NULL,
    response_chars         INTEGER NOT NULL,
    prompt_tokens_approx   INTEGER NOT NULL,  -- prompt_chars / 4
    response_tokens_approx INTEGER NOT NULL,  -- response_chars / 4
    duration_ms            INTEGER,
    created_at             DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE INDEX IF NOT EXISTS idx_llm_calls_created ON llm_calls(created_at);
CREATE INDEX IF NOT EXISTS idx_llm_calls_source ON llm_calls(source);
```

---

## app/repositories/llm_calls_repo.py

```python
import aiosqlite
from datetime import datetime

async def log_call(
    db: aiosqlite.Connection,
    source: str,
    prompt_chars: int,
    response_chars: int,
    duration_ms: int | None = None,
) -> None:
    await db.execute(
        """INSERT INTO llm_calls
           (source, prompt_chars, response_chars, prompt_tokens_approx, response_tokens_approx, duration_ms)
           VALUES (?, ?, ?, ?, ?, ?)""",
        (
            source,
            prompt_chars,
            response_chars,
            prompt_chars // 4,
            response_chars // 4,
            duration_ms,
        )
    )
    await db.commit()

async def get_stats(db: aiosqlite.Connection, days: int = 7) -> dict:
    """
    Сводка за последние N дней.
    Возвращает: всего вызовов, по источникам, токены, среднее время.
    """
    row = await db.execute_fetchone(
        """SELECT
            COUNT(*)                          AS total_calls,
            SUM(prompt_tokens_approx)         AS total_prompt_tokens,
            SUM(response_tokens_approx)       AS total_response_tokens,
            SUM(prompt_tokens_approx + response_tokens_approx) AS total_tokens,
            AVG(duration_ms)                  AS avg_duration_ms
           FROM llm_calls
           WHERE created_at >= datetime('now', ? || ' days')""",
        (f"-{days}",)
    )

    by_source = await db.execute_fetchall(
        """SELECT
            source,
            COUNT(*)                          AS calls,
            SUM(prompt_tokens_approx + response_tokens_approx) AS tokens
           FROM llm_calls
           WHERE created_at >= datetime('now', ? || ' days')
           GROUP BY source
           ORDER BY calls DESC""",
        (f"-{days}",)
    )

    return {
        "period_days": days,
        "total_calls": row["total_calls"] or 0,
        "total_tokens_approx": row["total_tokens"] or 0,
        "total_prompt_tokens": row["total_prompt_tokens"] or 0,
        "total_response_tokens": row["total_response_tokens"] or 0,
        "avg_duration_ms": round(row["avg_duration_ms"] or 0),
        "by_source": [dict(r) for r in by_source],
    }

async def get_recent_calls(
    db: aiosqlite.Connection,
    limit: int = 20,
) -> list[dict]:
    rows = await db.execute_fetchall(
        """SELECT source, prompt_chars, response_chars,
                  prompt_tokens_approx, response_tokens_approx,
                  duration_ms, created_at
           FROM llm_calls
           ORDER BY created_at DESC
           LIMIT ?""",
        (limit,)
    )
    return [dict(r) for r in rows]
```

---

## Обновить app/services/llm/claude_cli_provider.py

Добавить замер времени и передавать в `LLMResponse`:

```python
import time

async def chat(self, messages, system=None, expect_json=False) -> LLMResponse:
    prompt = self._build_prompt(messages, system, expect_json)
    cmd = [self.cli_path, "-p", prompt, "--output-format", "stream-json", "--verbose"]

    start_ms = int(time.time() * 1000)

    try:
        process = await asyncio.create_subprocess_exec(...)
    except FileNotFoundError:
        raise LLMProviderError(...)

    # ... парсинг stream-json как раньше ...

    duration_ms = int(time.time() * 1000) - start_ms

    return LLMResponse(
        content=content,
        model="claude-cli",
        raw=raw_events,
        prompt_chars=len(prompt),       # НОВОЕ
        response_chars=len(content),    # НОВОЕ
        duration_ms=duration_ms,        # НОВОЕ
    )
```

Обновить `LLMResponse` в `base.py`:

```python
@dataclass
class LLMResponse:
    content: str
    model: str = "claude-cli"
    input_tokens: int = 0
    output_tokens: int = 0
    prompt_chars: int = 0      # НОВОЕ
    response_chars: int = 0    # НОВОЕ
    duration_ms: int = 0       # НОВОЕ
    raw: list = field(default_factory=list)
```

---

## Где логировать — три места

### 1. app/services/agent/agent.py — диалог

```python
from app.repositories import llm_calls_repo

# После вызова llm.chat() в handle_message:
await llm_calls_repo.log_call(
    db,
    source="dialog",
    prompt_chars=response.prompt_chars,
    response_chars=response.response_chars,
    duration_ms=response.duration_ms,
)
```

### 2. app/services/memory_service.py — извлечение фактов

```python
# После вызова llm.chat() в extract_and_save:
# memory_service не имеет доступа к db напрямую — передать db как параметр
# или логировать через отдельный fire-and-forget вызов

await llm_calls_repo.log_call(
    db,
    source="memory",
    prompt_chars=response.prompt_chars,
    response_chars=response.response_chars,
    duration_ms=response.duration_ms,
)
```

### 3. app/services/delivery_service.py — воркер

```python
# После вызова llm.chat() в _deliver:
async with get_db_context() as log_db:
    await llm_calls_repo.log_call(
        log_db,
        source="delivery",
        prompt_chars=response.prompt_chars,
        response_chars=response.response_chars,
        duration_ms=response.duration_ms,
    )
```

---

## app/api/system.py — добавить endpoints

```python
from app.repositories import llm_calls_repo

@router.get("/api/stats/llm")
async def llm_stats(days: int = 7, db=Depends(get_db)):
    """Сводка использования LLM за последние N дней"""
    return await llm_calls_repo.get_stats(db, days=days)

@router.get("/api/stats/llm/recent")
async def llm_recent(limit: int = 20, db=Depends(get_db)):
    """Последние N вызовов LLM"""
    return await llm_calls_repo.get_recent_calls(db, limit=limit)
```

---

## Проверка после выполнения

```bash
# 1. Написать несколько сообщений агенту
# "привет", "добавь задачу купить молоко", "что с моими целями?"

# 2. Посмотреть статистику
curl http://localhost:8000/api/stats/llm
# → {
#     "period_days": 7,
#     "total_calls": 5,
#     "total_tokens_approx": 3200,
#     "by_source": [
#       {"source": "dialog", "calls": 3, "tokens": 2100},
#       {"source": "memory", "calls": 2, "tokens": 1100}
#     ]
#   }

# 3. Посмотреть последние вызовы
curl http://localhost:8000/api/stats/llm/recent

# 4. Проверить что delivery тоже логируется
# Вручную запустить исполнитель и снова запросить статистику
```

---

## Что НЕ делать в этом мини-этапе

- Не строить дашборд — только API
- Не реализовывать алерты на превышение токенов
- Не интегрировать реальный биллинг Anthropic — только приблизительный подсчёт
