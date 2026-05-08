# Хотфикс — Временные метки в истории сообщений

## Проблема

Агент не знает когда было каждое сообщение в истории. Все сообщения выглядят как "сегодняшние". Пользователь написал "отметь" 3 мая — агент считает что это было сегодня 7 мая.

## Причина

В `message_repo.get_messages_for_context()` сообщения передаются в LLM в формате:
```
User: отметь
Assistant: ✓ Отмечено
```

Без дат. LLM не знает временной контекст.

## Фикс

### app/repositories/message_repo.py

`get_messages_for_context()` возвращает объекты с `created_at` — убедиться что поле заполнено корректно из БД.

### app/services/agent/agent.py

В методе `handle_message` при формировании `llm_messages` добавлять дату к каждому сообщению пользователя:

```python
from datetime import datetime, timezone

def _format_history_for_llm(self, messages: list) -> list[LLMMessage]:
    """
    Формирует историю для LLM с временными метками.
    Дата добавляется в начало каждого сообщения пользователя.
    """
    result = []
    for msg in messages:
        content = msg.content
        if msg.role == "user" and hasattr(msg, 'created_at') and msg.created_at:
            # Форматируем дату: "3 мая 2026, 14:32"
            dt = msg.created_at
            date_str = dt.strftime("%-d %B %Y, %H:%M") if hasattr(dt, 'strftime') else str(dt)
            content = f"[{date_str}] {content}"
        result.append(LLMMessage(role=msg.role, content=content))
    return result
```

Заменить в `handle_message`:
```python
# Было:
llm_messages = [LLMMessage(role=m.role, content=m.content) for m in history]

# Стало:
llm_messages = self._format_history_for_llm(history)
```

### app/services/agent/prompts.py

Добавить в SYSTEM_PROMPT:

```
## Время и даты

Текущая дата и время передаётся в начале каждого системного сообщения.
История сообщений содержит временные метки в формате [день месяц год, ЧЧ:ММ].
Всегда опирайся на эти метки чтобы понять когда что происходило.
Никогда не считай старые сообщения "сегодняшними" если их дата отличается от текущей.
```

### Текущая дата в system prompt

В `agent.py` в методе `_build_system_with_memory` добавлять текущую дату:

```python
def _build_system_with_memory(self, memories: list[str]) -> str:
    from app.services.agent.prompts import SYSTEM_PROMPT
    from datetime import datetime

    now = datetime.now()
    date_str = now.strftime("%-d %B %Y, %H:%M")
    date_block = f"\n## Текущее время\nСейчас: {date_str}\n"

    memory_block = ""
    if memories:
        memory_block = "\n## Что ты знаешь о пользователе\n" + \
                       "\n".join(f"- {m}" for m in memories)

    return SYSTEM_PROMPT + date_block + memory_block
```

## Проверка

```bash
sqlite3 data/assistant.db \
  "SELECT role, created_at, substr(content,1,40) FROM messages ORDER BY created_at;"

# Убедиться что старые сообщения имеют корректный created_at
# Затем спросить агента:
# "когда я последний раз отмечал разминка?"
# → должен ответить "3 мая"
```
