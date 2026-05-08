# Этап 3 — Agent + Tool Calls

## Контекст

Продолжение проекта **Personal AI Assistant**. Этапы 1 и 2 выполнены: проект запускается, Claude CLI интегрирован, диалог работает и сохраняется в БД.

Перед выполнением прочитай `personal_assistant_MASTER.md`.

---

## Цель этапа

Превратить простой чат в агента который действует:

- Агент понимает намерения из свободного текста
- Агент вызывает инструменты (создаёт задачи, цели, ритмы) через JSON в ответе
- Все мутации данных пишутся в БД через репозитории
- Реализованы CRUD репозитории для tasks, goals, rhythms
- `task_history` пишется автоматически при любом изменении задачи
- Агент подтверждает мутирующие действия перед записью

После этого этапа: пишешь "добавь задачу позвонить врачу завтра в 10" — агент создаёт задачу в БД и отвечает подтверждением.

---

## Принцип Tool Calls

Tool calls реализованы через **structured JSON output** — без нативных tool_use блоков Anthropic API.

Агент получает в system prompt инструкцию: если нужно выполнить действие — вернуть JSON, иначе — обычный текст.

```
Пользователь: "добавь задачу позвонить врачу завтра в 10"
    ↓
LLM возвращает:
{"tool": "create_task", "arguments": {"title": "Позвонить врачу", "scheduled_at": "2025-05-05T10:00:00"}, "confirm_message": "Создать задачу «Позвонить врачу» на завтра в 10:00?"}
    ↓
tool_executor.py парсит JSON → спрашивает подтверждение → пишет в БД → отвечает пользователю
```

Пользователь: "как дела?"
    ↓
LLM возвращает обычный текст: "Всё хорошо! Чем могу помочь?"
    ↓
Отдаётся как есть

---

## Структура новых файлов

```
app/services/agent/
    agent.py           # главный оркестратор
    tools.py           # определения всех инструментов (схемы JSON)
    tool_executor.py   # выполнение tool calls → вызовы репозиториев
    prompts.py         # system prompt (расширить из этапа 2)

app/repositories/
    task_repo.py       # полный CRUD + автозапись task_history
    goal_repo.py       # полный CRUD + log_metric
    rhythm_repo.py     # полный CRUD + log_done + вычисление next_due_at
```

---

## app/services/agent/tools.py

Определения всех инструментов — схемы аргументов для LLM.

```python
from dataclasses import dataclass

@dataclass
class ToolDefinition:
    name: str
    description: str
    arguments_schema: dict   # JSON Schema аргументов

TOOLS: list[ToolDefinition] = [

    ToolDefinition(
        name="create_task",
        description="Создать новую задачу",
        arguments_schema={
            "title": {"type": "str", "required": True},
            "description": {"type": "str", "required": False},
            "priority": {"type": "int", "required": False, "default": 2, "values": [1, 2, 3]},
            "goal_id": {"type": "int", "required": False},
            "scheduled_at": {"type": "datetime_iso", "required": False},
            "due_at": {"type": "datetime_iso", "required": False},
        }
    ),

    ToolDefinition(
        name="update_task",
        description="Обновить существующую задачу",
        arguments_schema={
            "task_id": {"type": "int", "required": True},
            "title": {"type": "str", "required": False},
            "status": {"type": "str", "required": False, "values": ["todo", "in_progress", "done", "cancelled"]},
            "priority": {"type": "int", "required": False},
            "scheduled_at": {"type": "datetime_iso", "required": False},
            "due_at": {"type": "datetime_iso", "required": False},
        }
    ),

    ToolDefinition(
        name="delete_task",
        description="Удалить задачу",
        arguments_schema={
            "task_id": {"type": "int", "required": True},
        }
    ),

    ToolDefinition(
        name="add_task_attempt",
        description="Записать попытку выполнения задачи с комментарием",
        arguments_schema={
            "task_id": {"type": "int", "required": True},
            "comment": {"type": "str", "required": True},
        }
    ),

    ToolDefinition(
        name="create_goal",
        description="Создать новую цель",
        arguments_schema={
            "title": {"type": "str", "required": True},
            "description": {"type": "str", "required": False},
            "target_metric": {"type": "float", "required": False},
            "metric_unit": {"type": "str", "required": False},
            "deadline": {"type": "date_iso", "required": False},
        }
    ),

    ToolDefinition(
        name="update_goal",
        description="Обновить цель",
        arguments_schema={
            "goal_id": {"type": "int", "required": True},
            "title": {"type": "str", "required": False},
            "status": {"type": "str", "required": False, "values": ["active", "completed", "paused", "cancelled"]},
            "target_metric": {"type": "float", "required": False},
            "deadline": {"type": "date_iso", "required": False},
        }
    ),

    ToolDefinition(
        name="log_goal_metric",
        description="Записать прогресс по цели (добавить к current_metric)",
        arguments_schema={
            "goal_id": {"type": "int", "required": True},
            "value": {"type": "float", "required": True},
            "comment": {"type": "str", "required": False},
        }
    ),

    ToolDefinition(
        name="create_rhythm",
        description="Создать новый ритм (повторяющееся действие)",
        arguments_schema={
            "title": {"type": "str", "required": True},
            "rhythm_type": {"type": "str", "required": False, "default": "soft", "values": ["soft", "hard"]},
            "frequency_days": {"type": "int", "required": False},
            "weekdays": {"type": "list[int]", "required": False, "note": "0=пн, 6=вс"},
            "time_of_day": {"type": "str", "required": False, "note": "формат HH:MM"},
            "due_day_of_month": {"type": "int", "required": False},
            "remind_before_min": {"type": "int", "required": False, "default": 30},
            "notes": {"type": "str", "required": False},
        }
    ),

    ToolDefinition(
        name="update_rhythm",
        description="Обновить ритм",
        arguments_schema={
            "rhythm_id": {"type": "int", "required": True},
            "title": {"type": "str", "required": False},
            "is_active": {"type": "bool", "required": False},
            "frequency_days": {"type": "int", "required": False},
            "time_of_day": {"type": "str", "required": False},
            "remind_before_min": {"type": "int", "required": False},
        }
    ),

    ToolDefinition(
        name="log_rhythm_done",
        description="Отметить ритм как выполненный",
        arguments_schema={
            "rhythm_id": {"type": "int", "required": True},
            "comment": {"type": "str", "required": False},
        }
    ),

    ToolDefinition(
        name="decompose_goal",
        description="Разбить цель на конкретные задачи",
        arguments_schema={
            "goal_id": {"type": "int", "required": True},
            "tasks": {
                "type": "list",
                "required": True,
                "items": {
                    "title": {"type": "str"},
                    "scheduled_at": {"type": "datetime_iso", "required": False},
                }
            }
        }
    ),

]

# Словарь для быстрого поиска по имени
TOOLS_BY_NAME: dict[str, ToolDefinition] = {t.name: t for t in TOOLS}
```

---

## app/services/agent/prompts.py — расширить

```python
from app.services.agent.tools import TOOLS

def _build_tools_description() -> str:
    """Генерирует описание инструментов для system prompt"""
    lines = []
    for tool in TOOLS:
        lines.append(f"- {tool.name}: {tool.description}")
    return "\n".join(lines)


SYSTEM_PROMPT = f"""Ты — персональный AI ассистент. Помогаешь пользователю управлять задачами, целями и ритмами жизни.

Отвечай по-русски, кратко и по делу. Будь дружелюбным, но не навязчивым.

## Инструменты

Если нужно выполнить действие — верни ТОЛЬКО валидный JSON и ничего больше:

{{
  "tool": "<название инструмента>",
  "arguments": {{<аргументы>}},
  "confirm_message": "<короткое сообщение пользователю для подтверждения>"
}}

Доступные инструменты:
{_build_tools_description()}

## Правила

1. Если пользователь просит создать, изменить или удалить что-либо — используй инструмент.
2. Если просто разговаривает или задаёт вопрос — отвечай обычным текстом.
3. confirm_message — короткая фраза: "Создать задачу «Позвонить врачу» на завтра в 10:00?"
4. Даты всегда в ISO 8601: "2025-05-05T10:00:00"
5. Если не знаешь task_id/goal_id/rhythm_id — спроси пользователя, не угадывай.
6. Никогда не возвращай JSON и текст одновременно — только одно из двух.
"""
```

---

## app/services/agent/tool_executor.py

```python
import json
from datetime import datetime
from app.repositories import task_repo, goal_repo, rhythm_repo
from app.services.agent.tools import TOOLS_BY_NAME

class ToolExecutionError(Exception):
    pass

class ToolExecutor:

    async def parse_tool_call(self, response_text: str) -> dict | None:
        """
        Пытается распарсить JSON из ответа LLM.
        Возвращает dict если это tool call, None если обычный текст.
        """
        text = response_text.strip()
        if not text.startswith("{"):
            return None
        try:
            data = json.loads(text)
            if "tool" in data and "arguments" in data:
                return data
        except json.JSONDecodeError:
            pass
        return None

    async def execute(self, tool_call: dict, db) -> str:
        """
        Выполняет tool call и возвращает текстовый результат для пользователя.
        """
        tool_name = tool_call.get("tool")
        arguments = tool_call.get("arguments", {})

        if tool_name not in TOOLS_BY_NAME:
            raise ToolExecutionError(f"Неизвестный инструмент: {tool_name}")

        handler = getattr(self, f"_handle_{tool_name}", None)
        if not handler:
            raise ToolExecutionError(f"Обработчик не реализован: {tool_name}")

        return await handler(arguments, db)

    # ── Tasks ──────────────────────────────────────────────────────────────

    async def _handle_create_task(self, args: dict, db) -> str:
        task = await task_repo.create_task(db, **args)
        return f"✓ Задача «{task.title}» создана (id={task.id})"

    async def _handle_update_task(self, args: dict, db) -> str:
        task_id = args.pop("task_id")
        task = await task_repo.update_task(db, task_id, **args)
        return f"✓ Задача «{task.title}» обновлена"

    async def _handle_delete_task(self, args: dict, db) -> str:
        await task_repo.delete_task(db, args["task_id"])
        return f"✓ Задача удалена"

    async def _handle_add_task_attempt(self, args: dict, db) -> str:
        await task_repo.add_history_event(
            db,
            task_id=args["task_id"],
            event_type="attempt",
            comment=args["comment"],
        )
        return f"✓ Попытка записана"

    # ── Goals ──────────────────────────────────────────────────────────────

    async def _handle_create_goal(self, args: dict, db) -> str:
        goal = await goal_repo.create_goal(db, **args)
        return f"✓ Цель «{goal.title}» создана (id={goal.id})"

    async def _handle_update_goal(self, args: dict, db) -> str:
        goal_id = args.pop("goal_id")
        goal = await goal_repo.update_goal(db, goal_id, **args)
        return f"✓ Цель «{goal.title}» обновлена"

    async def _handle_log_goal_metric(self, args: dict, db) -> str:
        goal = await goal_repo.log_metric(db, **args)
        return f"✓ Прогресс записан: {goal.current_metric} {goal.metric_unit or ''}"

    # ── Rhythms ────────────────────────────────────────────────────────────

    async def _handle_create_rhythm(self, args: dict, db) -> str:
        rhythm = await rhythm_repo.create_rhythm(db, **args)
        return f"✓ Ритм «{rhythm.title}» создан (id={rhythm.id})"

    async def _handle_update_rhythm(self, args: dict, db) -> str:
        rhythm_id = args.pop("rhythm_id")
        rhythm = await rhythm_repo.update_rhythm(db, rhythm_id, **args)
        return f"✓ Ритм «{rhythm.title}» обновлён"

    async def _handle_log_rhythm_done(self, args: dict, db) -> str:
        rhythm = await rhythm_repo.log_done(db, **args)
        next_due = rhythm.next_due_at.strftime("%d.%m %H:%M") if rhythm.next_due_at else "не задано"
        return f"✓ Отмечено выполненным. Следующий раз: {next_due}"

    async def _handle_decompose_goal(self, args: dict, db) -> str:
        goal_id = args["goal_id"]
        tasks_data = args["tasks"]
        created = []
        for t in tasks_data:
            task = await task_repo.create_task(db, goal_id=goal_id, **t)
            created.append(task.title)
        return f"✓ Создано {len(created)} задач для цели"
```

---

## app/services/agent/agent.py

```python
from app.services.llm.base import LLMProvider, LLMMessage
from app.services.agent.prompts import SYSTEM_PROMPT
from app.services.agent.tool_executor import ToolExecutor, ToolExecutionError
from app.repositories import message_repo

class Agent:

    def __init__(self, llm: LLMProvider):
        self.llm = llm
        self.executor = ToolExecutor()

    async def handle_message(self, user_text: str, db) -> str:
        """
        Главный метод. Принимает сообщение пользователя, возвращает ответ.

        Флоу:
        1. Сохранить user сообщение
        2. Получить историю
        3. Вызвать LLM
        4. Если ответ — tool call JSON:
              а. Показать confirm_message пользователю
              б. Дождаться подтверждения (следующее сообщение)
              в. Выполнить инструмент
              г. Сохранить результат как ответ ассистента
        5. Если обычный текст — сохранить и вернуть
        """
        # 1. Сохранить сообщение пользователя
        await message_repo.save_message(db, role="user", content=user_text)

        # 2. Получить историю
        history = await message_repo.get_messages_for_context(db, limit=20)
        llm_messages = [LLMMessage(role=m.role, content=m.content) for m in history]

        # 3. Проверить: предыдущее сообщение — pending tool call?
        pending = await self._get_pending_tool_call(db)
        if pending and user_text.strip().lower() in ("да", "yes", "ок", "ok", "давай", "+"):
            # Пользователь подтвердил — выполняем
            return await self._execute_pending(pending, db)
        elif pending:
            # Пользователь ответил что-то другое — отменяем pending
            await self._clear_pending(db)

        # 4. Вызвать LLM
        response = await self.llm.chat(
            messages=llm_messages,
            system=SYSTEM_PROMPT,
            expect_json=False,  # LLM сам решает когда вернуть JSON
        )

        # 5. Попытаться распарсить как tool call
        tool_call = await self.executor.parse_tool_call(response.content)

        if tool_call:
            confirm_msg = tool_call.get("confirm_message", "Выполнить это действие?")
            # Сохранить pending tool call в context_state
            await self._save_pending_tool_call(db, tool_call)
            # Ответить пользователю вопросом подтверждения
            await message_repo.save_message(db, role="assistant", content=confirm_msg)
            return confirm_msg

        # 6. Обычный текст
        await message_repo.save_message(db, role="assistant", content=response.content)
        return response.content

    async def _get_pending_tool_call(self, db) -> dict | None:
        """Читает pending tool call из context_state"""
        import json
        row = await db.execute_fetchone(
            "SELECT value FROM context_state WHERE key = 'pending_tool_call'"
        )
        if row:
            return json.loads(row["value"])
        return None

    async def _save_pending_tool_call(self, db, tool_call: dict):
        import json
        await db.execute(
            """INSERT INTO context_state (key, value, updated_at)
               VALUES ('pending_tool_call', ?, CURRENT_TIMESTAMP)
               ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at""",
            (json.dumps(tool_call),)
        )
        await db.commit()

    async def _clear_pending(self, db):
        await db.execute("DELETE FROM context_state WHERE key = 'pending_tool_call'")
        await db.commit()

    async def _execute_pending(self, tool_call: dict, db) -> str:
        await self._clear_pending(db)
        try:
            result = await self.executor.execute(tool_call, db)
        except ToolExecutionError as e:
            result = f"Ошибка выполнения: {e}"
        await message_repo.save_message(db, role="assistant", content=result)
        return result
```

**Важно:** таблица `context_state` должна иметь `UNIQUE` constraint на `key`. Добавить в миграцию если не было:
```sql
CREATE UNIQUE INDEX IF NOT EXISTS idx_context_state_key ON context_state(key);
```

---

## app/repositories/task_repo.py — полный CRUD

```python
import aiosqlite
from datetime import datetime
from app.models.task import Task, TaskStatus

async def create_task(db: aiosqlite.Connection, **kwargs) -> Task:
    """Создать задачу и автоматически записать в task_history event_type='created'"""
    ...

async def get_task(db: aiosqlite.Connection, task_id: int) -> Task | None:
    ...

async def get_tasks(
    db: aiosqlite.Connection,
    status: TaskStatus | None = None,
    goal_id: int | None = None,
    limit: int = 100,
) -> list[Task]:
    ...

async def update_task(db: aiosqlite.Connection, task_id: int, **kwargs) -> Task:
    """
    Обновить задачу.
    Если изменился status — автоматически записать event_type='status_change'
    с old_value и new_value в task_history.
    Обновить updated_at.
    """
    ...

async def delete_task(db: aiosqlite.Connection, task_id: int) -> None:
    ...

async def add_history_event(
    db: aiosqlite.Connection,
    task_id: int,
    event_type: str,
    old_value: str | None = None,
    new_value: str | None = None,
    comment: str | None = None,
) -> None:
    """Записать событие в task_history"""
    ...

async def get_task_history(
    db: aiosqlite.Connection,
    task_id: int,
) -> list[dict]:
    """Вся история задачи, ASC по created_at"""
    ...
```

**Правило:** любое изменение статуса задачи — всегда пишет в `task_history`. Это делается внутри `update_task`, не снаружи.

---

## app/repositories/goal_repo.py — полный CRUD

```python
async def create_goal(db, **kwargs) -> Goal: ...
async def get_goal(db, goal_id: int) -> Goal | None: ...
async def get_goals(db, status: str | None = None) -> list[Goal]: ...
async def update_goal(db, goal_id: int, **kwargs) -> Goal: ...
async def delete_goal(db, goal_id: int) -> None: ...

async def log_metric(db, goal_id: int, value: float, comment: str | None = None) -> Goal:
    """
    Записать в goal_metric_log.
    Прибавить value к current_metric в goals.
    Вернуть обновлённую цель.
    """
    ...
```

---

## app/repositories/rhythm_repo.py — полный CRUD

```python
async def create_rhythm(db, **kwargs) -> Rhythm: ...
async def get_rhythm(db, rhythm_id: int) -> Rhythm | None: ...
async def get_rhythms(db, is_active: bool = True) -> list[Rhythm]: ...
async def update_rhythm(db, rhythm_id: int, **kwargs) -> Rhythm: ...
async def delete_rhythm(db, rhythm_id: int) -> None: ...

async def log_done(db, rhythm_id: int, comment: str | None = None) -> Rhythm:
    """
    Записать в rhythm_log.
    Обновить last_done_at.
    Вычислить и записать next_due_at.
    Вернуть обновлённый ритм.
    """
    ...

async def compute_next_due(rhythm) -> datetime | None:
    """
    Логика вычисления следующего срока:
    - frequency_days → last_done_at + frequency_days
    - due_day_of_month → следующий месяц, тот же день
    - weekdays + time_of_day → ближайший подходящий день недели
    """
    ...
```

---

## Обновить app/api/chat.py

Заменить прямой вызов `llm.chat` на `agent.handle_message`:

```python
from app.services.agent.agent import Agent
from app.dependencies import get_llm

@router.post("/chat")
async def chat(
    request: ChatRequest,
    db=Depends(get_db),
    llm=Depends(get_llm),
):
    agent = Agent(llm=llm)
    response_text = await agent.handle_message(user_text=request.message, db=db)
    return {"response": response_text}
```

---

## Обновить app/api/tasks.py — реализация

Заменить заглушки на реальные обработчики через `task_repo`:

```
GET    /api/tasks              → task_repo.get_tasks()
POST   /api/tasks              → task_repo.create_task()
GET    /api/tasks/{id}         → task_repo.get_task()
PUT    /api/tasks/{id}         → task_repo.update_task()
DELETE /api/tasks/{id}         → task_repo.delete_task()
GET    /api/tasks/{id}/history → task_repo.get_task_history()
```

Аналогично для `goals_router` и `rhythms_router`.

---

## Тесты

### tests/test_agent.py

```python
import pytest
from unittest.mock import AsyncMock, patch
from app.services.agent.agent import Agent
from app.services.llm.base import LLMResponse

@pytest.mark.asyncio
async def test_agent_plain_text(mock_db):
    """Обычный текстовый ответ сохраняется и возвращается"""
    llm = AsyncMock()
    llm.chat.return_value = LLMResponse(content="Привет! Чем помочь?")

    agent = Agent(llm=llm)
    result = await agent.handle_message("привет", db=mock_db)

    assert result == "Привет! Чем помочь?"

@pytest.mark.asyncio
async def test_agent_tool_call_asks_confirmation(mock_db):
    """Если LLM вернул tool call — агент спрашивает подтверждение"""
    import json
    tool_call = {
        "tool": "create_task",
        "arguments": {"title": "Позвонить врачу"},
        "confirm_message": "Создать задачу «Позвонить врачу»?"
    }
    llm = AsyncMock()
    llm.chat.return_value = LLMResponse(content=json.dumps(tool_call))

    agent = Agent(llm=llm)
    result = await agent.handle_message("добавь задачу позвонить врачу", db=mock_db)

    assert "Позвонить врачу" in result

@pytest.mark.asyncio
async def test_agent_executes_on_confirmation(mock_db):
    """После 'да' агент выполняет tool call"""
    ...

### tests/test_tool_executor.py

@pytest.mark.asyncio
async def test_parse_tool_call_valid():
    """Валидный JSON с 'tool' и 'arguments' распарсится"""
    ...

@pytest.mark.asyncio
async def test_parse_tool_call_plain_text():
    """Обычный текст возвращает None"""
    ...
```

---

## Проверка после выполнения

```bash
# 1. Создать задачу через чат
curl -X POST http://localhost:8000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "добавь задачу позвонить врачу завтра в 10"}'
# → агент возвращает confirm_message

# 2. Подтвердить
curl -X POST http://localhost:8000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "да"}'
# → "✓ Задача «Позвонить врачу» создана (id=1)"

# 3. Проверить в БД
sqlite3 data/assistant.db "SELECT * FROM tasks;"
sqlite3 data/assistant.db "SELECT * FROM task_history;"

# 4. Создать ритм
curl -X POST http://localhost:8000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "каждый день в 15:00 делать 5 минут разминки"}'
# → подтверждение → "да" → ритм создан

# 5. REST API задач работает
curl http://localhost:8000/api/tasks
curl http://localhost:8000/api/goals
curl http://localhost:8000/api/rhythms

# 6. Тесты
pytest tests/test_agent.py tests/test_tool_executor.py -v
```

---

## Что НЕ делать в этом этапе

- Не реализовывать memory extraction — это Этап 4
- Не реализовывать дерево контекста — это Этап 5
- Не реализовывать Celery воркер — это Этап 6
- Не делать sidebar на фронте — это Этап 8
- Не реализовывать интеграции с порталами — это Этап 7
