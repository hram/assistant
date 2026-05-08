# Этап 4 — Память

## Контекст

Продолжение проекта **Personal AI Assistant**. Этапы 1-3 выполнены: проект запускается, агент понимает свободный текст и выполняет действия через tool calls.

Перед выполнением прочитай `personal_assistant_MASTER.md`.

---

## Цель этапа

Агент начинает помнить факты о пользователе:

- После каждого диалога агент анализирует разговор и извлекает факты
- Факты сохраняются в таблицу `memories`
- При каждом новом запросе релевантные воспоминания подаются в контекст
- Агент использует память чтобы отвечать персонализированно

После этого этапа: скажешь "устал сегодня" — агент запомнит. Через неделю когда предложит пробежку — учтёт что ты устаёшь и предложит лёгкий темп.

---

## Трёхуровневая память

```
working_memory    — текущий разговор (последние 20 сообщений, уже есть)
episodic_memory   — извлечённые факты из диалогов (таблица memories)
semantic_memory   — профиль: цели, ритмы, предпочтения (уже есть в tasks/goals/rhythms)
```

Этот этап реализует **episodic_memory**.

---

## Что считается фактом для извлечения

```
Извлекать:                          Не извлекать:
──────────────────────────────      ──────────────────────────
"устал сегодня"                     "добавь задачу" (это action)
"не люблю читать вечером"             "какие у меня задачи?" (это query)
"обычно ложусь в 23:00"             "ок" / "да" / "нет" (это reply)
"работаю из дома по средам"
"болит спина последние дни"
"настроение плохое"
"дочка заболела"
```

Правило: факт — это **информация о пользователе** которая может быть полезна в будущем.

---

## app/services/memory_service.py

```python
from app.repositories import memory_repo
from app.services.llm.base import LLMProvider, LLMMessage

class MemoryService:

    def __init__(self, llm: LLMProvider):
        self.llm = llm

    async def extract_and_save(self, messages: list, db) -> list[str]:
        """
        Анализирует последние сообщения диалога и извлекает факты.
        Вызывается после каждого ответа агента.
        Возвращает список извлечённых фактов (для отладки).
        """
        if not messages:
            return []

        # Берём только последние 6 сообщений — свежий контекст
        recent = messages[-6:]
        dialog_text = "\n".join(
            f"{'Пользователь' if m.role == 'user' else 'Ассистент'}: {m.content}"
            for m in recent
        )

        prompt = f"""Проанализируй диалог и извлеки факты о пользователе которые стоит запомнить.

Диалог:
{dialog_text}

Верни JSON массив строк — только факты о пользователе, каждый до 100 символов.
Если фактов нет — верни пустой массив [].
Примеры фактов: "устаёт по вечерам", "не любит бегать в жару", "работает из дома по средам"

Верни ТОЛЬКО JSON массив, без пояснений."""

        response = await self.llm.chat(
            messages=[LLMMessage(role="user", content=prompt)],
            expect_json=True,
        )

        facts = self._parse_facts(response.content)

        for fact in facts:
            # Не сохранять дубликаты
            exists = await memory_repo.find_similar(db, fact)
            if not exists:
                await memory_repo.create_memory(db, content=fact, source="dialog")

        return facts

    def _parse_facts(self, response_text: str) -> list[str]:
        """Парсит JSON массив из ответа LLM"""
        import json
        text = response_text.strip()
        try:
            data = json.loads(text)
            if isinstance(data, list):
                return [str(f) for f in data if f and len(str(f)) < 200]
        except json.JSONDecodeError:
            pass
        return []

    async def get_relevant_memories(
        self,
        db,
        context: str,
        limit: int = 5,
    ) -> list[str]:
        """
        Возвращает воспоминания релевантные текущему контексту.
        Простой поиск: последние N + поиск по ключевым словам из context.
        """
        # Извлечь ключевые слова из context (убрать стоп-слова)
        keywords = self._extract_keywords(context)

        memories = await memory_repo.search_memories(db, keywords=keywords, limit=limit)
        return [m.content for m in memories]

    def _extract_keywords(self, text: str) -> list[str]:
        """Простое извлечение ключевых слов — слова длиннее 4 символов"""
        stop_words = {"что", "как", "это", "для", "мне", "моя", "моё", "меня",
                      "тебя", "буду", "хочу", "надо", "нужно", "можно", "когда"}
        words = text.lower().split()
        return [w for w in words if len(w) > 4 and w not in stop_words]
```

---

## app/repositories/memory_repo.py — полный

```python
import aiosqlite
from app.models.memory import Memory, MemoryCategory

async def create_memory(
    db: aiosqlite.Connection,
    content: str,
    category: MemoryCategory | None = None,
    source: str = "dialog",
    importance: int = 2,
) -> Memory:
    """Создать воспоминание"""
    ...

async def get_memories(
    db: aiosqlite.Connection,
    limit: int = 50,
    category: str | None = None,
) -> list[Memory]:
    """Все воспоминания, свежие первые"""
    ...

async def search_memories(
    db: aiosqlite.Connection,
    keywords: list[str],
    limit: int = 5,
) -> list[Memory]:
    """
    Поиск по ключевым словам через LIKE.
    Если keywords пустой — вернуть последние limit записей.
    Обновить last_used_at для найденных записей.
    """
    ...

async def find_similar(
    db: aiosqlite.Connection,
    content: str,
    threshold: float = 0.8,
) -> Memory | None:
    """
    Найти похожее воспоминание чтобы не дублировать.
    Простая проверка: если content уже есть (LIKE '%ключевые слова%') — считать дублем.
    Берём первые 3 слова из content как fingerprint.
    """
    words = content.split()[:3]
    if not words:
        return None
    pattern = "%" + "%".join(words) + "%"
    row = await db.execute_fetchone(
        "SELECT * FROM memories WHERE content LIKE ?", (pattern,)
    )
    return Memory(**dict(row)) if row else None

async def delete_memory(db: aiosqlite.Connection, memory_id: int) -> None:
    ...

async def get_recent_memories(
    db: aiosqlite.Connection,
    limit: int = 10,
) -> list[Memory]:
    """Последние N воспоминаний по created_at DESC"""
    ...
```

---

## Обновить app/services/agent/agent.py

Добавить память в цикл агента:

```python
from app.services.memory_service import MemoryService

class Agent:

    def __init__(self, llm: LLMProvider):
        self.llm = llm
        self.executor = ToolExecutor()
        self.memory_service = MemoryService(llm=llm)

    async def handle_message(self, user_text: str, db) -> str:
        # 1. Сохранить user сообщение
        await message_repo.save_message(db, role="user", content=user_text)

        # 2. Получить историю
        history = await message_repo.get_messages_for_context(db, limit=20)

        # 3. Получить релевантные воспоминания
        memories = await self.memory_service.get_relevant_memories(
            db, context=user_text, limit=5
        )

        # 4. Собрать system prompt с памятью
        system = self._build_system_with_memory(memories)

        # 5. Вызвать LLM
        llm_messages = [LLMMessage(role=m.role, content=m.content) for m in history]
        response = await self.llm.chat(messages=llm_messages, system=system)

        # 6. Обработать tool call или текст
        tool_call = await self.executor.parse_tool_call(response.content)
        if tool_call:
            result = await self.executor.execute(tool_call, db)
            await message_repo.save_message(db, role="assistant", content=result)
            # 7. Извлечь факты из диалога (фоново, не блокирует ответ)
            await self._extract_memories_background(history + [
                type('M', (), {'role': 'user', 'content': user_text})(),
                type('M', (), {'role': 'assistant', 'content': result})(),
            ], db)
            return result

        await message_repo.save_message(db, role="assistant", content=response.content)
        # 7. Извлечь факты
        await self._extract_memories_background(history, db)
        return response.content

    def _build_system_with_memory(self, memories: list[str]) -> str:
        """Добавляет блок памяти в system prompt"""
        from app.services.agent.prompts import SYSTEM_PROMPT
        if not memories:
            return SYSTEM_PROMPT
        memory_block = "\n## Что ты знаешь о пользователе\n" + \
                       "\n".join(f"- {m}" for m in memories)
        return SYSTEM_PROMPT + memory_block

    async def _extract_memories_background(self, messages, db):
        """
        Извлечение фактов из диалога.
        Запускается после ответа — не блокирует пользователя.
        Ошибки глотаем — не критично.
        """
        try:
            await self.memory_service.extract_and_save(messages, db)
        except Exception:
            pass
```

---

## Добавить инструменты памяти в tools.py

```python
ToolDefinition(
    name="add_memory",
    description="Явно запомнить факт о пользователе",
    arguments_schema={
        "content": {"type": "str", "required": True},
        "category": {
            "type": "str",
            "required": False,
            "values": ["preference", "habit", "fact", "event"]
        },
        "importance": {"type": "int", "required": False, "default": 2, "values": [1, 2, 3]},
    }
),

ToolDefinition(
    name="forget_memory",
    description="Забыть факт о пользователе",
    arguments_schema={
        "memory_id": {"type": "int", "required": True},
    }
),
```

Добавить обработчики в `tool_executor.py`:

```python
async def _handle_add_memory(self, args: dict, db) -> str:
    await memory_repo.create_memory(db, **args)
    return f"✓ Запомнил: {args['content']}"

async def _handle_forget_memory(self, args: dict, db) -> str:
    await memory_repo.delete_memory(db, args["memory_id"])
    return "✓ Забыл"
```

---

## Добавить API для памяти

### app/api/memories.py

```
GET    /api/memories          → последние 50 воспоминаний
DELETE /api/memories/{id}     → удалить воспоминание
```

Подключить в `main.py`.

---

## Обновить system prompt

В `prompts.py` добавить инструкцию про память:

```python
"""
## Память

Используй раздел «Что ты знаешь о пользователе» чтобы персонализировать ответы.
Если пользователь рассказывает что-то важное о себе — используй инструмент add_memory.
Примеры когда запоминать явно:
- "я обычно...", "мне нравится...", "я не люблю...", "у меня есть..."
- важные события: "сегодня день рождения дочки"
- ограничения: "у меня болит колено"
"""
```

---

## Тесты

### tests/test_memory.py

```python
import pytest
from unittest.mock import AsyncMock
from app.services.memory_service import MemoryService
from app.services.llm.base import LLMResponse, LLMMessage

@pytest.mark.asyncio
async def test_extract_facts_from_dialog(mock_db):
    """MemoryService извлекает факты из диалога"""
    llm = AsyncMock()
    llm.chat.return_value = LLMResponse(
        content='["устаёт по вечерам", "не любит бегать в жару"]'
    )

    service = MemoryService(llm=llm)
    messages = [
        LLMMessage(role="user", content="вечером так устаю что не могу бегать в жару"),
        LLMMessage(role="assistant", content="понял, учту это"),
    ]

    facts = await service.extract_and_save(messages, mock_db)
    assert len(facts) == 2
    assert "устаёт по вечерам" in facts

@pytest.mark.asyncio
async def test_no_facts_from_commands(mock_db):
    """Из команд факты не извлекаются"""
    llm = AsyncMock()
    llm.chat.return_value = LLMResponse(content='[]')

    service = MemoryService(llm=llm)
    messages = [
        LLMMessage(role="user", content="добавь задачу позвонить врачу"),
        LLMMessage(role="assistant", content="✓ Задача создана"),
    ]

    facts = await service.extract_and_save(messages, mock_db)
    assert facts == []

@pytest.mark.asyncio
async def test_memory_injected_into_context(mock_db):
    """Воспоминания попадают в system prompt"""
    llm = AsyncMock()
    llm.chat.return_value = LLMResponse(content="Понял!")

    agent_memories = ["устаёт по вечерам", "бегает по утрам"]

    # Проверить что _build_system_with_memory включает факты
    from app.services.agent.agent import Agent
    agent = Agent(llm=llm)
    system = agent._build_system_with_memory(agent_memories)

    assert "устаёт по вечерам" in system
    assert "бегает по утрам" in system
```

---

## Проверка после выполнения

```bash
# 1. Сказать что-то личное
curl -X POST http://localhost:8000/api/chat \
  -d '{"message": "сегодня очень устал, работал до полуночи"}'

# 2. Проверить что факт сохранился
curl http://localhost:8000/api/memories
# → должен быть факт про усталость

# 3. Проверить в БД напрямую
sqlite3 data/assistant.db "SELECT content, source, created_at FROM memories;"

# 4. Спросить что-то связанное
curl -X POST http://localhost:8000/api/chat \
  -d '{"message": "что посоветуешь на вечер?"}'
# → агент должен учесть что пользователь устал

# 5. Явно попросить запомнить
curl -X POST http://localhost:8000/api/chat \
  -d '{"message": "запомни что я не люблю бегать в жару"}'
# → "✓ Запомнил: не любит бегать в жару"

# 6. Тесты
pytest tests/test_memory.py -v
```

---

## Что НЕ делать в этом этапе

- Не реализовывать векторный поиск по памяти — простой LIKE достаточно до Этапа 5
- Не реализовывать дерево контекста — это Этап 5
- Не реализовывать Celery воркер — это Этап 6
- Не менять UI — только бэкенд
