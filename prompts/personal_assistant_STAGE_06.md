# Этап 6 — Воркер + Напоминания + SSE

## Контекст

Продолжение проекта **Personal AI Assistant**. Этапы 1-5 выполнены: агент работает, память и дерево контекста функционируют корректно.

Перед выполнением прочитай `personal_assistant_MASTER.md`.

---

## Цель этапа

Агент начинает жить самостоятельно:

- Celery воркер периодически просыпается
- Планировщик заполняет `reminder_queue` исходя из ритмов и задач
- Исполнитель доставляет напоминания через SSE
- Браузер получает сообщения от агента без запроса пользователя

После этого этапа: открыл браузер — агент сам написал "Кстати, разминка уже 4 дня не отмечены".

---

## Архитектура воркера — два уровня

```
Планировщик (каждый час)
    → смотрит все ритмы и задачи
    → вычисляет когда нужно напомнить
    → пишет записи в reminder_queue

Исполнитель (каждые 15 минут)
    → берёт из reminder_queue где scheduled_at <= now() AND delivered_at IS NULL
    → hard priority → доставляет сразу, без LLM
    → soft priority → строит дерево контекста → LLM решает стоит ли будить → доставляет
    → пишет delivered_at
```

**Ключевое правило:** если после Pruning не выжила ни одна ветка — LLM не вызывается, тик закрыт бесплатно.

---

## app/worker/celery_app.py

```python
from celery import Celery
from celery.schedules import crontab
from app.config import settings

celery_app = Celery(
    "assistant",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_BROKER_URL,
)

celery_app.conf.update(
    task_serializer="json",
    result_serializer="json",
    accept_content=["json"],
    timezone="UTC",
    enable_utc=True,
)

celery_app.conf.beat_schedule = {
    # Планировщик — раз в час
    "schedule-reminders": {
        "task": "app.worker.tasks.schedule_reminders",
        "schedule": crontab(minute=0),  # каждый час в :00
    },
    # Исполнитель — каждые 15 минут
    "deliver-reminders": {
        "task": "app.worker.tasks.deliver_reminders",
        "schedule": crontab(minute="*/15"),
    },
}
```

---

## app/worker/tasks.py

```python
import asyncio
from datetime import datetime, timedelta
from app.worker.celery_app import celery_app
from app.db.database import get_db_sync   # синхронная версия для Celery

@celery_app.task(name="app.worker.tasks.schedule_reminders")
def schedule_reminders():
    """
    Планировщик. Запускается раз в час.
    Смотрит ритмы и задачи, заполняет reminder_queue.
    """
    asyncio.run(_schedule_reminders_async())

@celery_app.task(name="app.worker.tasks.deliver_reminders")
def deliver_reminders():
    """
    Исполнитель. Запускается каждые 15 минут.
    Доставляет созревшие напоминания из reminder_queue.
    """
    asyncio.run(_deliver_reminders_async())


async def _schedule_reminders_async():
    async with get_db_context() as db:
        await SchedulerService(db).run()

async def _deliver_reminders_async():
    async with get_db_context() as db:
        await DeliveryService(db).run()
```

---

## app/services/scheduler_service.py

```python
from datetime import datetime, timedelta
from app.repositories import rhythm_repo, task_repo, reminder_repo

class SchedulerService:
    """
    Планировщик: вычисляет когда нужно напомнить и пишет в reminder_queue.
    Не дублирует — проверяет что запись ещё не создана.
    """

    def __init__(self, db):
        self.db = db

    async def run(self):
        now = datetime.now()
        await self._schedule_rhythms(now)
        await self._schedule_tasks(now)

    async def _schedule_rhythms(self, now: datetime):
        rhythms = await rhythm_repo.get_rhythms(self.db, is_active=True)

        for rhythm in rhythms:
            if not rhythm.next_due_at:
                continue

            # Время напоминания = next_due_at минус remind_before_min
            remind_at = rhythm.next_due_at - timedelta(minutes=rhythm.remind_before_min)

            # Уже в прошлом — пропускаем
            if remind_at < now:
                continue

            # Уже есть в очереди — пропускаем
            exists = await reminder_repo.exists(
                self.db,
                source_type="rhythm",
                source_id=rhythm.id,
                scheduled_at=remind_at,
            )
            if exists:
                continue

            # Hard ритм — готовим сообщение заранее
            message = None
            if rhythm.rhythm_type == "hard":
                message = f"⏰ Время: {rhythm.title}"

            await reminder_repo.create_reminder(
                self.db,
                source_type="rhythm",
                source_id=rhythm.id,
                priority=rhythm.rhythm_type,   # "hard" | "soft"
                scheduled_at=remind_at,
                message=message,
            )

    async def _schedule_tasks(self, now: datetime):
        """Задачи с due_at в ближайшие 24 часа"""
        tasks = await task_repo.get_tasks(
            self.db,
            status="todo",
            due_before=now + timedelta(hours=24),
        )

        for task in tasks:
            if not task.due_at:
                continue

            remind_at = task.due_at - timedelta(hours=1)
            if remind_at < now:
                continue

            exists = await reminder_repo.exists(
                self.db,
                source_type="task",
                source_id=task.id,
                scheduled_at=remind_at,
            )
            if exists:
                continue

            await reminder_repo.create_reminder(
                self.db,
                source_type="task",
                source_id=task.id,
                priority="soft",
                scheduled_at=remind_at,
                message=None,  # LLM сгенерирует
            )
```

---

## app/services/delivery_service.py

```python
from datetime import datetime
from app.repositories import reminder_repo, message_repo
from app.services.context.builder import ContextBuilder, BuildContext
from app.services.context.sources.tasks import TasksSource
from app.services.context.sources.goals import GoalsSource
from app.services.context.sources.rhythms import RhythmsSource
from app.services.context.sources.memories import MemoriesSource
from app.services.llm.base import LLMMessage
from app.services.agent.prompts import SYSTEM_PROMPT

class DeliveryService:
    """
    Исполнитель: доставляет созревшие напоминания.
    """

    def __init__(self, db, llm=None):
        self.db = db
        self.llm = llm
        self.context_builder = ContextBuilder(sources=[
            RhythmsSource(), TasksSource(), GoalsSource(), MemoriesSource()
        ])

    async def run(self):
        now = datetime.now()
        pending = await reminder_repo.get_pending(self.db, before=now)

        for reminder in pending:
            try:
                await self._deliver(reminder, now)
            except Exception:
                pass  # один сломанный — не роняет остальные

    async def _deliver(self, reminder, now: datetime):
        # Hard — доставить готовое сообщение без LLM
        if reminder.priority == "hard" and reminder.message:
            await self._push_message(reminder.message, source="reminder")
            await reminder_repo.mark_delivered(self.db, reminder.id)
            return

        # Soft — спросить LLM стоит ли будить
        if not self.llm:
            return

        built = await self.context_builder.build(BuildContext(
            user_message="",   # пустой — воркер сам инициирует
            current_time=now,
            db=self.db,
            trigger="wakeup",
        ))

        # Нет релевантного контекста — не будим
        if not built.active_sources:
            await reminder_repo.mark_delivered(self.db, reminder.id)
            return

        # Генерируем сообщение
        from datetime import datetime as dt
        prompt = f"""Текущее время: {now.strftime('%-d %B %Y, %H:%M')}

{built.text}

Ты ассистент который сам инициирует разговор с пользователем.
Напиши короткое, естественное сообщение — одно или два предложения.
Не спрашивай как дела. Конкретно и по делу исходя из контекста.
Если нечего сказать — верни пустую строку."""

        response = await self.llm.chat(
            messages=[LLMMessage(role="user", content=prompt)],
            system=None,
        )

        message_text = response.content.strip()
        if not message_text:
            await reminder_repo.mark_delivered(self.db, reminder.id)
            return

        await self._push_message(message_text, source="wakeup")
        await reminder_repo.mark_delivered(self.db, reminder.id)

    async def _push_message(self, text: str, source: str):
        """Сохраняет сообщение в БД и отправляет через SSE"""
        await message_repo.save_message(self.db, role="assistant", content=text, source=source)
        # SSE push — через глобальную очередь событий
        from app.api.events import push_event
        await push_event({"type": "message", "content": text, "source": source})
```

---

## app/api/events.py — SSE endpoint

```python
import asyncio
import json
from fastapi import APIRouter
from fastapi.responses import StreamingResponse
from typing import AsyncGenerator

router = APIRouter(tags=["events"])

# Глобальная очередь событий
# В production заменить на Redis pub/sub, пока достаточно для одного пользователя
_subscribers: list[asyncio.Queue] = []

async def push_event(data: dict):
    """Отправить событие всем подключённым SSE клиентам"""
    for queue in _subscribers:
        await queue.put(data)

async def _event_generator(queue: asyncio.Queue) -> AsyncGenerator[str, None]:
    try:
        while True:
            try:
                data = await asyncio.wait_for(queue.get(), timeout=30.0)
                yield f"data: {json.dumps(data, ensure_ascii=False)}\n\n"
            except asyncio.TimeoutError:
                # Keepalive ping
                yield "data: {\"type\": \"ping\"}\n\n"
    except asyncio.CancelledError:
        pass
    finally:
        if queue in _subscribers:
            _subscribers.remove(queue)

@router.get("/api/events")
async def events():
    """SSE endpoint. Фронтенд подключается сюда и слушает события."""
    queue = asyncio.Queue()
    _subscribers.append(queue)
    return StreamingResponse(
        _event_generator(queue),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "X-Accel-Buffering": "no",
        }
    )
```

Подключить в `main.py`:
```python
from app.api.events import router as events_router
app.include_router(events_router)
```

---

## app/repositories/reminder_repo.py — полный

```python
import aiosqlite
from datetime import datetime

async def create_reminder(
    db,
    source_type: str,
    source_id: int | None,
    priority: str,
    scheduled_at: datetime,
    message: str | None = None,
) -> dict:
    ...

async def exists(
    db,
    source_type: str,
    source_id: int,
    scheduled_at: datetime,
) -> bool:
    """Проверить что такое напоминание уже есть в очереди (не доставленное)"""
    ...

async def get_pending(
    db,
    before: datetime,
) -> list[dict]:
    """
    Все недоставленные напоминания где scheduled_at <= before.
    ORDER BY priority DESC (hard первыми), scheduled_at ASC.
    """
    ...

async def mark_delivered(db, reminder_id: int) -> None:
    """Записать delivered_at = now()"""
    ...

async def mark_acknowledged(db, reminder_id: int) -> None:
    """Записать acknowledged_at = now() — пользователь отреагировал"""
    ...
```

---

## app/db/database.py — добавить get_db_context

Celery не может использовать FastAPI Depends. Нужен отдельный async context manager:

```python
from contextlib import asynccontextmanager

@asynccontextmanager
async def get_db_context():
    """Для использования вне FastAPI (воркер, скрипты)"""
    async with aiosqlite.connect(settings.DB_PATH) as db:
        db.row_factory = aiosqlite.Row
        await db.execute("PRAGMA foreign_keys = ON")
        yield db
```

---

## Обновить фронтенд

### static/js/chat.js — добавить SSE listener

```javascript
// SSE — слушаем события от воркера
function connectSSE() {
    const es = new EventSource('/api/events');

    es.onmessage = (event) => {
        const data = JSON.parse(event.data);

        if (data.type === 'message') {
            renderMessage({role: 'assistant', content: data.content});
            scrollToBottom();

            // Browser Notification если вкладка не активна
            if (document.hidden && Notification.permission === 'granted') {
                new Notification('Ассистент', {body: data.content});
            }
        }
    };

    es.onerror = () => {
        // Переподключиться через 5 секунд
        setTimeout(connectSSE, 5000);
    };
}

// Запросить разрешение на уведомления
if (Notification.permission === 'default') {
    Notification.requestPermission();
}

connectSSE();
```

---

## worker_start.py

```python
"""
Точка входа для запуска воркера.

Dev режим (воркер + beat в одном процессе):
    python worker_start.py

Production:
    celery -A app.worker.celery_app worker --loglevel=info
    celery -A app.worker.celery_app beat --loglevel=info
"""
import subprocess
import sys

if __name__ == "__main__":
    subprocess.run([
        sys.executable, "-m", "celery",
        "-A", "app.worker.celery_app",
        "worker",
        "--beat",
        "--loglevel=info",
        "--concurrency=1",
    ])
```

---

## Обновить .env.example

```env
# Worker
CELERY_BROKER_URL=redis://localhost:6379/0
WORKER_TICK_MINUTES=15
SCHEDULER_TICK_HOURS=1
```

Для dev без Redis можно использовать SQLite как брокер:
```env
CELERY_BROKER_URL=sqla+sqlite:///data/celery.db
```

---

## Тесты

### tests/test_scheduler.py

```python
import pytest
from datetime import datetime, timedelta
from app.services.scheduler_service import SchedulerService

@pytest.mark.asyncio
async def test_scheduler_creates_reminder_for_overdue_rhythm(mock_db):
    """Планировщик создаёт напоминание для просроченного ритма"""
    # Создать ритм с next_due_at в прошлом
    ...

@pytest.mark.asyncio
async def test_scheduler_no_duplicate_reminders(mock_db):
    """Планировщик не создаёт дубликаты"""
    # Запустить дважды — должна быть одна запись
    ...

@pytest.mark.asyncio
async def test_delivery_skips_empty_context(mock_db, mock_llm):
    """Исполнитель не вызывает LLM если контекст пустой"""
    ...
```

---

## Проверка после выполнения

```bash
# 1. Запустить Redis (или использовать sqla+sqlite брокер)
redis-server

# 2. Запустить воркер
python worker_start.py

# 3. Вручную запустить планировщик
curl -X POST http://localhost:8000/api/debug/schedule
# (добавить временный debug endpoint)

# 4. Проверить reminder_queue
sqlite3 data/assistant.db \
  "SELECT source_type, priority, scheduled_at, delivered_at FROM reminder_queue;"

# 5. Открыть браузер, подключиться к SSE
# DevTools → Network → /api/events → должен висеть открытым

# 6. Вручную запустить исполнитель
curl -X POST http://localhost:8000/api/debug/deliver

# 7. В браузере должно появиться сообщение от ассистента без запроса

# 8. Тесты
pytest tests/test_scheduler.py -v
```

---

## Что НЕ делать в этом этапе

- Не реализовывать интеграции с порталами — это Этап 7
- Не делать полноценный sidebar — это Этап 8
- Не реализовывать эскалацию неотвеченных напоминаний — это Этап 9
- Не переходить на Redis pub/sub для SSE — текущей in-memory очереди достаточно для одного пользователя
