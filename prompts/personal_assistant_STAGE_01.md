# Этап 1 — Scaffold + БД + Конфиг

## Контекст

Ты реализуешь первый этап проекта **Personal AI Assistant** — персонального жизненного операционного центра на базе AI-агента с памятью.

Перед выполнением прочитай `personal_assistant_MASTER.md` — там полная архитектура, принципы и список всех сущностей. Этот промпт описывает только Этап 1.

---

## Цель этапа

Создать работающий скелет проекта:
- Полная структура директорий и файлов
- Все таблицы БД через SQL-миграции
- Конфиг через .env
- FastAPI приложение с lifespan (запуск миграций при старте)
- Health-check endpoint
- Пустые роутеры (заглушки) для всех API
- requirements.txt

После этого этапа: `uvicorn app.main:app --reload` запускается без ошибок, GET /health возвращает 200, БД создаётся автоматически.

---

## Структура которую нужно создать

```
personal_assistant/
├── app/
│   ├── __init__.py
│   ├── main.py
│   ├── config.py
│   │
│   ├── db/
│   │   ├── __init__.py
│   │   ├── database.py
│   │   └── migrations/
│   │       ├── 001_init.sql
│   │       └── 002_rhythms.sql
│   │
│   ├── models/
│   │   ├── __init__.py
│   │   ├── task.py
│   │   ├── goal.py
│   │   ├── rhythm.py
│   │   ├── memory.py
│   │   └── message.py
│   │
│   ├── repositories/
│   │   ├── __init__.py
│   │   ├── task_repo.py
│   │   ├── goal_repo.py
│   │   ├── rhythm_repo.py
│   │   ├── memory_repo.py
│   │   └── reminder_repo.py
│   │
│   ├── services/
│   │   ├── __init__.py
│   │   └── llm/
│   │       └── __init__.py
│   │
│   ├── integrations/
│   │   ├── __init__.py
│   │   └── registry.py
│   │
│   ├── worker/
│   │   ├── __init__.py
│   │   └── celery_app.py
│   │
│   ├── api/
│   │   ├── __init__.py
│   │   ├── chat.py
│   │   ├── tasks.py
│   │   ├── goals.py
│   │   ├── rhythms.py
│   │   ├── webhooks.py
│   │   └── system.py
│   │
│   ├── templates/
│   │   └── index.html
│   │
│   └── static/
│       ├── css/
│       │   └── main.css
│       └── js/
│           ├── chat.js
│           ├── sidebar.js
│           └── notifications.js
│
├── worker_start.py
├── .env.example
├── .env                  # создать из .env.example, в .gitignore
├── requirements.txt
└── tests/
    ├── __init__.py
    └── conftest.py
```

---

## app/config.py

Использовать `pydantic-settings`. Все параметры читаются из `.env`.

```python
class Settings(BaseSettings):
    # App
    APP_NAME: str = "Personal AI Assistant"
    DEBUG: bool = False

    # Database
    DB_PATH: str = "data/assistant.db"

    # LLM
    LLM_PROVIDER: str = "anthropic"       # anthropic | openai | ollama
    ANTHROPIC_API_KEY: str = ""
    OPENAI_API_KEY: str = ""
    OLLAMA_BASE_URL: str = "http://localhost:11434"
    LLM_MODEL: str = ""                   # если пусто — дефолт провайдера

    # Worker
    CELERY_BROKER_URL: str = "redis://localhost:6379/0"
    WORKER_TICK_MINUTES: int = 15         # как часто исполнитель проверяет очередь
    SCHEDULER_TICK_HOURS: int = 1         # как часто планировщик пересчитывает

    # Integrations
    RUNNING_PORTAL_URL: str = ""          # http://localhost:8001
    HOME_ASSISTANT_URL: str = ""
    HOME_ASSISTANT_TOKEN: str = ""

    model_config = SettingsConfig(env_file=".env", env_file_encoding="utf-8")

settings = Settings()
```

---

## app/db/database.py

Асинхронное подключение через `aiosqlite`. Паттерн `get_db` как async context manager или dependency.

Требования:
- `init_db()` — запускает все SQL-миграции из `db/migrations/` в порядке имён файлов
- `get_db()` — FastAPI dependency, возвращает соединение с включёнными foreign keys (`PRAGMA foreign_keys = ON`)
- При старте создать директорию для БД если не существует (`data/`)

```python
async def init_db():
    """Запускает все миграции из migrations/ по порядку"""
    ...

async def get_db() -> AsyncGenerator[aiosqlite.Connection, None]:
    """FastAPI dependency"""
    ...
```

---

## Миграции

### migrations/001_init.sql
Создать таблицы (все с `IF NOT EXISTS`):
- `messages` (id, role, content, source, created_at)
- `tasks` (id, title, description, status, priority, goal_id, scheduled_at, due_at, closed_at, created_at, updated_at)
- `task_history` (id, task_id, event_type, old_value, new_value, comment, created_at)
- `goals` (id, title, description, status, target_metric, current_metric, metric_unit, deadline, created_at, updated_at)
- `goal_metric_log` (id, goal_id, value, comment, logged_at)
- `memories` (id, content, category, source, importance, created_at, last_used_at)
- `reminder_queue` (id, source_type, source_id, priority, scheduled_at, message, delivered_at, acknowledged_at, created_at)
- `context_state` (id, key, value, updated_at) — key-value хранилище текущего состояния

Полные DDL со всеми типами, констрейнтами и индексами взять из `personal_assistant_MASTER.md`.

Добавить индексы:
```sql
CREATE INDEX IF NOT EXISTS idx_tasks_status ON tasks(status);
CREATE INDEX IF NOT EXISTS idx_tasks_due_at ON tasks(due_at);
CREATE INDEX IF NOT EXISTS idx_reminder_queue_scheduled ON reminder_queue(scheduled_at) WHERE delivered_at IS NULL;
CREATE INDEX IF NOT EXISTS idx_messages_created ON messages(created_at);
```

### migrations/002_rhythms.sql
- `rhythms` (id, title, rhythm_type, frequency_days, weekdays, time_of_day, due_day_of_month, remind_before_min, last_done_at, next_due_at, is_active, notes, created_at)
- `rhythm_log` (id, rhythm_id, done_at, comment)

```sql
CREATE INDEX IF NOT EXISTS idx_rhythms_next_due ON rhythms(next_due_at) WHERE is_active = 1;
```

---

## app/main.py

```python
@asynccontextmanager
async def lifespan(app: FastAPI):
    # startup
    await init_db()
    yield
    # shutdown — ничего пока

app = FastAPI(title=settings.APP_NAME, lifespan=lifespan)

# Подключить роутеры
app.include_router(system_router)
app.include_router(chat_router, prefix="/api")
app.include_router(tasks_router, prefix="/api")
app.include_router(goals_router, prefix="/api")
app.include_router(rhythms_router, prefix="/api")
app.include_router(webhooks_router, prefix="/api")

# Static files + Jinja2 templates
```

---

## API роутеры — заглушки

Каждый роутер возвращает `{"status": "not_implemented"}` с кодом 501. Это временно — реализация в следующих этапах.

### api/system.py
```
GET  /health        → {"status": "ok", "db": "ok"}
GET  /api/status    → {"status": "not_implemented"}
```

### api/chat.py
```
POST /api/chat      → 501
GET  /api/events    → 501  (SSE endpoint — будущий)
```

### api/tasks.py
```
GET    /api/tasks           → 501
POST   /api/tasks           → 501
GET    /api/tasks/{id}      → 501
PUT    /api/tasks/{id}      → 501
DELETE /api/tasks/{id}      → 501
GET    /api/tasks/{id}/history → 501
```

### api/goals.py
```
GET    /api/goals           → 501
POST   /api/goals           → 501
GET    /api/goals/{id}      → 501
PUT    /api/goals/{id}      → 501
DELETE /api/goals/{id}      → 501
POST   /api/goals/{id}/metric → 501
```

### api/rhythms.py
```
GET    /api/rhythms         → 501
POST   /api/rhythms         → 501
GET    /api/rhythms/{id}    → 501
PUT    /api/rhythms/{id}    → 501
DELETE /api/rhythms/{id}    → 501
POST   /api/rhythms/{id}/done → 501
```

### api/webhooks.py
```
POST /api/webhooks/{integration} → 501
```

---

## Pydantic модели

Создать базовые схемы в `models/`. Пока только для валидации и документации — полная реализация в Этапе 3.

### models/task.py
```python
class TaskStatus(str, Enum):
    TODO = "todo"
    IN_PROGRESS = "in_progress"
    DONE = "done"
    CANCELLED = "cancelled"

class TaskCreate(BaseModel):
    title: str
    description: str | None = None
    priority: int = 2
    goal_id: int | None = None
    scheduled_at: datetime | None = None
    due_at: datetime | None = None

class Task(TaskCreate):
    id: int
    status: TaskStatus = TaskStatus.TODO
    closed_at: datetime | None = None
    created_at: datetime
    updated_at: datetime

class TaskHistoryEvent(BaseModel):
    id: int
    task_id: int
    event_type: str
    old_value: str | None
    new_value: str | None
    comment: str | None
    created_at: datetime
```

### models/goal.py
```python
class GoalStatus(str, Enum):
    ACTIVE = "active"
    COMPLETED = "completed"
    PAUSED = "paused"
    CANCELLED = "cancelled"

class GoalCreate(BaseModel):
    title: str
    description: str | None = None
    target_metric: float | None = None
    metric_unit: str | None = None
    deadline: date | None = None

class Goal(GoalCreate):
    id: int
    status: GoalStatus = GoalStatus.ACTIVE
    current_metric: float = 0
    created_at: datetime
    updated_at: datetime
```

### models/rhythm.py
```python
class RhythmType(str, Enum):
    SOFT = "soft"
    HARD = "hard"

class RhythmCreate(BaseModel):
    title: str
    rhythm_type: RhythmType = RhythmType.SOFT
    frequency_days: int | None = None
    weekdays: list[int] | None = None   # [0,1,2,3,4] = пн-пт
    time_of_day: str | None = None      # "13:00"
    due_day_of_month: int | None = None
    remind_before_min: int = 30
    notes: str | None = None

class Rhythm(RhythmCreate):
    id: int
    last_done_at: datetime | None = None
    next_due_at: datetime | None = None
    is_active: bool = True
    created_at: datetime
```

### models/memory.py
```python
class MemoryCategory(str, Enum):
    PREFERENCE = "preference"
    HABIT = "habit"
    FACT = "fact"
    EVENT = "event"

class Memory(BaseModel):
    id: int
    content: str
    category: MemoryCategory | None = None
    source: str = "dialog"
    importance: int = 2
    created_at: datetime
    last_used_at: datetime | None = None
```

### models/message.py
```python
class MessageRole(str, Enum):
    USER = "user"
    ASSISTANT = "assistant"

class Message(BaseModel):
    id: int
    role: MessageRole
    content: str
    source: str = "dialog"
    created_at: datetime

class ChatRequest(BaseModel):
    message: str
```

---

## requirements.txt

```
fastapi>=0.115.0
uvicorn[standard]>=0.30.0
aiosqlite>=0.20.0
jinja2>=3.1.0
python-dotenv>=1.0.0
python-multipart>=0.0.9
aiofiles>=23.2.0
pydantic>=2.0.0
pydantic-settings>=2.0.0
httpx>=0.27.0
celery>=5.4.0
redis>=5.0.0

# LLM providers
anthropic>=0.34.0
openai>=1.40.0

# Tests
pytest>=8.0.0
pytest-asyncio>=0.23.0
```

---

## .env.example

```env
# App
DEBUG=false

# Database
DB_PATH=data/assistant.db

# LLM — выбери провайдер и заполни ключ
LLM_PROVIDER=anthropic
ANTHROPIC_API_KEY=
OPENAI_API_KEY=
LLM_MODEL=

# Worker
CELERY_BROKER_URL=redis://localhost:6379/0
WORKER_TICK_MINUTES=15
SCHEDULER_TICK_HOURS=1

# Integrations (опционально)
RUNNING_PORTAL_URL=
HOME_ASSISTANT_URL=
HOME_ASSISTANT_TOKEN=
```

---

## templates/index.html

Минимальный HTML-shell. Пока просто страница с заголовком и placeholder-ом для чата. Полный UI — в Этапе 8.

```html
<!DOCTYPE html>
<html lang="ru">
<head>
    <meta charset="UTF-8">
    <title>Personal AI Assistant</title>
    <link rel="stylesheet" href="/static/css/main.css">
</head>
<body>
    <div id="app">
        <p>Personal AI Assistant — запускается...</p>
    </div>
    <script src="/static/js/chat.js"></script>
</body>
</html>
```

---

## tests/conftest.py

```python
import pytest
import pytest_asyncio
from httpx import AsyncClient, ASGITransport
from app.main import app
from app.db.database import init_db

@pytest_asyncio.fixture
async def client():
    # Тестовая БД в памяти
    async with AsyncClient(
        transport=ASGITransport(app=app),
        base_url="http://test"
    ) as ac:
        yield ac
```

---

## Проверка после выполнения

Агент обязан убедиться что:

```bash
# 1. Устанавливаются зависимости без ошибок
pip install -r requirements.txt

# 2. Приложение запускается
uvicorn app.main:app --reload

# 3. Health-check отвечает
curl http://localhost:8000/health
# → {"status": "ok", "db": "ok"}

# 4. БД создалась
ls data/assistant.db

# 5. Все таблицы на месте
sqlite3 data/assistant.db ".tables"
# → goals  goal_metric_log  memories  messages  reminder_queue
#    rhythms  rhythm_log  tasks  task_history  context_state

# 6. Заглушки отвечают
curl -X POST http://localhost:8000/api/chat
# → {"status": "not_implemented"} 501
```

---

## Что НЕ делать в этом этапе

- Не реализовывать логику LLM — только структура файлов
- Не реализовывать agent.py — только пустой файл с TODO
- Не реализовывать реальные CRUD операции — только 501 заглушки
- Не подключать Celery реально — только celery_app.py с конфигом
- Не делать фронтенд — только минимальный index.html
