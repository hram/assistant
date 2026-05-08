# Personal AI Assistant — Мастер-документ

> **Роль этого документа:** контекст для Claude Code агента на все этапы разработки.
> Читать перед каждым этапом. Не отступать от архитектурных решений без явного указания.

---

## Концепция

Это не TODO-менеджер. Это **персональный жизненный операционный центр** — единый AI-агент с памятью, который знает о пользователе всё: задачи, цели, ритмы жизни, данные с внешних порталов и устройств. Агент сам инициирует диалог, адаптируется к контексту и помогает не забывать о важном.

**Главное отличие от обычного ассистента:** агент не ждёт команд — он живёт рядом.

---

## Стек

| Компонент | Технология |
|-----------|-----------|
| Язык | Python 3.12+ |
| Веб-фреймворк | FastAPI |
| ASGI-сервер | uvicorn[standard], в dev — с --reload |
| БД | SQLite + aiosqlite (асинхронный) |
| Шаблоны | Jinja2 (fastapi.templating.Jinja2Templates) |
| Конфиг | .env через python-dotenv |
| Файлы/формы | python-multipart, aiofiles |
| Фронт | Vanilla JS + CSS, без сборщика; внешние либы через CDN |
| Тесты | pytest, pytest-asyncio, httpx |
| Воркер | Celery + celery-beat |
| LLM | Абстракция с фабрикой (Anthropic / OpenAI / Ollama) |

---

## Архитектура проекта

```
personal_assistant/
├── app/
│   ├── main.py                        # FastAPI entry, lifespan
│   ├── config.py                      # .env, Settings (pydantic-settings)
│   │
│   ├── db/
│   │   ├── database.py                # aiosqlite connection, get_db
│   │   └── migrations/
│   │       ├── 001_init.sql
│   │       ├── 002_rhythms.sql
│   │       └── ...
│   │
│   ├── models/                        # Pydantic schemas (не ORM)
│   │   ├── task.py
│   │   ├── goal.py
│   │   ├── rhythm.py
│   │   ├── memory.py
│   │   └── message.py
│   │
│   ├── repositories/                  # Весь SQL здесь, чистые async функции
│   │   ├── task_repo.py
│   │   ├── goal_repo.py
│   │   ├── rhythm_repo.py
│   │   ├── memory_repo.py
│   │   └── reminder_repo.py
│   │
│   ├── services/
│   │   ├── llm/
│   │   │   ├── base.py                # Абстрактный LLMProvider
│   │   │   ├── anthropic_provider.py  # Claude impl
│   │   │   ├── openai_provider.py     # OpenAI impl
│   │   │   └── factory.py             # get_llm_provider() из .env
│   │   │
│   │   ├── agent/
│   │   │   ├── agent.py               # Главный мозг: system prompt + tool calls
│   │   │   ├── tools.py               # Все tool definitions для LLM
│   │   │   └── tool_executor.py       # Выполнение tool calls → repo вызовы
│   │   │
│   │   ├── context/
│   │   │   ├── builder.py             # Оркестратор дерева контекста
│   │   │   ├── pruner.py              # Проход 1: отрезаем нерелевантные ветки
│   │   │   ├── enricher.py            # Проход 2: обогащаем выжившие ветки
│   │   │   └── relevance.py           # RelevanceScore — логика оценки
│   │   │
│   │   ├── memory_service.py          # Запись/поиск воспоминаний
│   │   └── scheduler_service.py       # Логика планирования reminder_queue
│   │
│   ├── integrations/
│   │   ├── base.py                    # PullIntegration / PushIntegration ABC
│   │   ├── registry.py                # INTEGRATIONS dict, auto-discovery
│   │   ├── running_portal.py          # Беговой портал (Pull)
│   │   └── home_assistant.py          # Home Assistant (Push)
│   │
│   ├── worker/
│   │   ├── celery_app.py              # Celery instance + beat schedule
│   │   └── tasks.py                   # periodic_wakeup, deliver_reminders
│   │
│   ├── api/
│   │   ├── chat.py                    # POST /api/chat, GET /api/events (SSE)
│   │   ├── tasks.py                   # CRUD /api/tasks
│   │   ├── goals.py                   # CRUD /api/goals
│   │   ├── rhythms.py                 # CRUD /api/rhythms
│   │   ├── webhooks.py                # POST /api/webhooks/{integration}
│   │   └── system.py                  # GET /api/status
│   │
│   ├── templates/
│   │   └── index.html                 # SPA-shell
│   │
│   └── static/
│       ├── css/main.css
│       └── js/
│           ├── chat.js                # Диалог + SSE listener
│           ├── sidebar.js             # Задачи, цели, ритмы
│           └── notifications.js       # Browser Notifications API
│
├── worker_start.py                    # Точка входа воркера
├── .env.example
├── requirements.txt
└── tests/
    ├── conftest.py
    ├── test_agent.py
    ├── test_context.py
    └── test_rhythms.py
```

---

## Ключевые сущности

### tasks — одноразовые задачи
```sql
CREATE TABLE tasks (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT NOT NULL,
    description TEXT,
    status      TEXT DEFAULT 'todo',  -- todo | in_progress | done | cancelled
    priority    INTEGER DEFAULT 2,    -- 1=high 2=medium 3=low
    goal_id     INTEGER REFERENCES goals(id),
    scheduled_at DATETIME,
    due_at      DATETIME,
    closed_at   DATETIME,
    created_at  DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at  DATETIME DEFAULT CURRENT_TIMESTAMP
);

-- Полная история каждой задачи
CREATE TABLE task_history (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id     INTEGER NOT NULL REFERENCES tasks(id),
    event_type  TEXT NOT NULL,  -- status_change | attempt | comment | edit | reminder_sent
    old_value   TEXT,
    new_value   TEXT,
    comment     TEXT,           -- "звонил врачу, нет номерков"
    created_at  DATETIME DEFAULT CURRENT_TIMESTAMP
);
```

### goals — большие цели с метриками
```sql
CREATE TABLE goals (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    title           TEXT NOT NULL,
    description     TEXT,
    status          TEXT DEFAULT 'active',  -- active | completed | paused | cancelled
    target_metric   REAL,       -- 10 (глав)
    current_metric  REAL DEFAULT 0,
    metric_unit     TEXT,       -- "пробежек", "км", "страниц"
    deadline        DATE,
    created_at      DATETIME DEFAULT CURRENT_TIMESTAMP,
    updated_at      DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE goal_metric_log (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    goal_id   INTEGER NOT NULL REFERENCES goals(id),
    value     REAL NOT NULL,   -- +1, +5.2 и т.д.
    comment   TEXT,
    logged_at DATETIME DEFAULT CURRENT_TIMESTAMP
);
```

### rhythms — повторяющиеся ритмы жизни
```sql
CREATE TABLE rhythms (
    id                  INTEGER PRIMARY KEY AUTOINCREMENT,
    title               TEXT NOT NULL,
    rhythm_type         TEXT DEFAULT 'soft',   -- soft | hard
    frequency_days      INTEGER,               -- каждые N дней
    weekdays            TEXT,                  -- JSON: [0,1,2,3,4] пн-пт
    time_of_day         TEXT,                  -- "13:00" для hard ритмов
    due_day_of_month    INTEGER,               -- 25 (для счётчиков)
    remind_before_min   INTEGER DEFAULT 30,
    last_done_at        DATETIME,
    next_due_at         DATETIME,
    is_active           BOOLEAN DEFAULT TRUE,
    notes               TEXT,
    created_at          DATETIME DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE rhythm_log (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    rhythm_id INTEGER NOT NULL REFERENCES rhythms(id),
    done_at   DATETIME DEFAULT CURRENT_TIMESTAMP,
    comment   TEXT
);
```

### memories — извлечённые факты о пользователе
```sql
CREATE TABLE memories (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    content     TEXT NOT NULL,   -- "устаёт по вечерам"
    category    TEXT,            -- preference | habit | fact | event
    source      TEXT,            -- 'dialog' | 'inference'
    importance  INTEGER DEFAULT 2,  -- 1=high 2=medium 3=low
    created_at  DATETIME DEFAULT CURRENT_TIMESTAMP,
    last_used_at DATETIME
);
```

### reminder_queue — очередь напоминаний
```sql
CREATE TABLE reminder_queue (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    source_type   TEXT NOT NULL,   -- rhythm | task | goal | wakeup
    source_id     INTEGER,
    priority      TEXT DEFAULT 'soft',  -- hard | soft
    scheduled_at  DATETIME NOT NULL,
    message       TEXT,            -- готовый текст или NULL (LLM генерирует)
    delivered_at  DATETIME,
    acknowledged_at DATETIME,
    created_at    DATETIME DEFAULT CURRENT_TIMESTAMP
);
```

### messages — полная история диалога
```sql
CREATE TABLE messages (
    id         INTEGER PRIMARY KEY AUTOINCREMENT,
    role       TEXT NOT NULL,    -- user | assistant
    content    TEXT NOT NULL,
    source     TEXT DEFAULT 'dialog',  -- dialog | wakeup | reminder
    created_at DATETIME DEFAULT CURRENT_TIMESTAMP
);
```

---

## Архитектура контекста — Дерево

Перед каждым запросом к LLM `context/builder.py` делает два прохода:

**Проход 1 — Pruning (детерминированный, без LLM)**
Каждый источник отвечает на вопрос "я релевантен прямо сейчас?" через `RelevanceScore`.

```
RelevanceScore факторы:
  + дедлайн сегодня             → +0.5
  + просрочено                  → +0.4
  + давно не выполнялось        → +0.3
  + упомянуто в последнем диалоге → +0.3
  + время суток совпадает       → +0.2
  - только что выполнено        → -0.5
  - игнорировал последние N раз → -0.2

score < THRESHOLD → ветка отрезана, токены не тратятся
```

**Проход 2 — Enrichment (только выжившие ветки)**
```
score > 0.9 → полная история + все детали
score > 0.6 → краткая сводка
score > 0.3 → одна строка
```

Токены расходуются пропорционально срочности.

---

## Воркер — двухуровневая архитектура

```
Планировщик (раз в час)
  → смотрит все ритмы и задачи
  → вычисляет next_reminder_at
  → пишет в reminder_queue

Исполнитель (каждую минуту)
  → берёт из очереди всё где scheduled_at <= now()
  → hard priority → доставляет сразу, без LLM
  → soft priority → строит дерево контекста → LLM → доставляет
  → пишет delivered_at
```

**Правило:** LLM вызывается только если после Pruning выжила хотя бы одна ветка. Пустые тики — бесплатны.

---

## Интеграции — два типа

```python
class PullIntegration:
    """Опрашивается context_builder на каждом тике"""
    async def check_relevance(self) -> RelevanceScore: ...
    async def fetch_context(self, depth: str) -> str: ...

class PushIntegration:
    """Получает события через webhook"""
    async def handle_event(self, payload: dict) -> None: ...
```

Зарегистрированные интеграции:
- `running_portal` — Pull, беговой портал (GET /api/goals/monthly и др.)
- `home_assistant` — Push, webhook от HA

Добавить новую интеграцию = написать класс + зарегистрировать в `registry.py`.

---

## LLM — абстракция

```python
class LLMProvider(ABC):
    async def chat(self, messages: list, tools: list = None) -> LLMResponse: ...
    async def extract_tool_calls(self, response: LLMResponse) -> list[ToolCall]: ...
```

`LLM_PROVIDER=anthropic` в `.env` → Claude. `LLM_PROVIDER=openai` → GPT. Всё остальное не меняется.

---

## Tool Calls агента

Агент не просто отвечает текстом — он вызывает инструменты. Пользователь пишет "добавь задачу позвонить врачу завтра в 10" — агент сам решает вызвать `create_task(...)`.

Полный список инструментов:
- `create_task` / `update_task` / `delete_task`
- `create_goal` / `update_goal` / `log_goal_metric`
- `create_rhythm` / `update_rhythm` / `log_rhythm_done`
- `add_task_attempt` — запись попытки с комментарием
- `add_memory` — сохранить факт о пользователе
- `get_context` — получить текущее состояние (readonly)
- `decompose_goal` — разбить цель на задачи
- `set_reminder` — поставить разовое напоминание

**Правило:** мутирующие операции (`create_*`, `delete_*`, `update_*`) — агент подтверждает перед записью. Read-only — без подтверждения.

---

## Этапы разработки

### Этап 1 — Scaffold + БД + Конфиг
Структура проекта, все таблицы БД, миграции, конфиг через .env, базовый FastAPI с health-check, пустые роутеры.

### Этап 2 — LLM абстракция + базовый чат
LLMProvider, фабрика, Anthropic-имплементация. Простой чат: POST /api/chat → ответ LLM. Без tool calls, без памяти — просто убеждаемся что LLM работает.

### Этап 3 — Agent + Tool Calls
Agent.py с system prompt. Все tool definitions. Tool executor. Агент умеет создавать задачи, цели и ритмы через диалог.

### Этап 4 — Память + История
Memory service. Агент извлекает факты из диалога и сохраняет в memories. task_history пишется автоматически при любом изменении. Агент читает историю задачи перед ответом.

### Этап 5 — Дерево контекста
context/builder.py, pruner.py, enricher.py, relevance.py. Умная упаковка контекста перед каждым запросом к LLM.

### Этап 6 — Воркер + Reminder Queue
Celery + beat. Планировщик (раз в час). Исполнитель (каждую минуту). Логика hard vs soft. SSE доставка на фронт.

### Этап 7 — Интеграции
PullIntegration / PushIntegration базовые классы. RunningPortalClient. Webhook endpoint для Home Assistant. Реестр интеграций.

### Этап 8 — Фронтенд
SPA-shell на vanilla JS. Чат-интерфейс. Боковая панель (задачи, цели, ритмы). SSE listener. Browser Notifications.

### Этап 9 — Полировка
Тесты. Обработка ошибок в интеграциях (изоляция падений). Эскалация неотвеченных hard-напоминаний. .env.example, README.

---

## Принципы которые нельзя нарушать

1. **Весь SQL — только в repositories/.** Никакого SQL в сервисах, роутерах, агенте.
2. **LLM — только через абстракцию.** Никаких прямых вызовов anthropic/openai за пределами providers.
3. **Интеграции изолированы.** Падение одной интеграции не роняет остальные. Всегда try/except с таймаутом.
4. **Агент не мутирует данные напрямую.** Только через tool_executor → repository.
5. **Дерево контекста — обязательно.** Никогда не подавать весь контекст без pruning.
