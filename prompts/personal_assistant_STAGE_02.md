# Этап 2 — LLM Абстракция + Базовый Чат

## Контекст

Продолжение проекта **Personal AI Assistant**. Этап 1 выполнен: структура проекта, БД, конфиг, заглушки API — всё работает.

Перед выполнением прочитай `personal_assistant_MASTER.md`.

---

## Цель этапа

Реализовать слой LLM и первый рабочий чат:

- Абстрактный `LLMProvider` с единым интерфейсом
- Реализация через **Claude CLI** (`subprocess` + `stream-json`) — основной провайдер
- Фабрика провайдеров через `.env`
- Репозиторий сообщений (`message_repo.py`)
- Рабочий `POST /api/chat` — принимает сообщение, сохраняет в БД, отдаёт ответ LLM
- Минимальный UI: поле ввода + история сообщений

После этого этапа: можно открыть браузер, написать в чат — получить ответ от LLM. Без tool calls, без памяти контекста — просто диалог работает.

---

## Принцип подключения LLM

LLM вызывается **не через Python SDK**, а через **Claude CLI как внешний процесс**:

```
prompt (str)
    → subprocess.Popen(["claude", "-p", prompt, "--output-format", "stream-json"])
    → читаем stdout построчно
    → парсим JSON-события
    → берём события type == "assistant"
    → из content собираем блоки type == "text"
    → возвращаем склеенный текст
```

Это тот же подход что используется в других проектах экосистемы.

---

## app/services/llm/base.py

```python
from abc import ABC, abstractmethod
from dataclasses import dataclass, field

@dataclass
class LLMMessage:
    role: str      # "user" | "assistant"
    content: str

@dataclass
class LLMResponse:
    content: str
    model: str = "claude-cli"
    input_tokens: int = 0
    output_tokens: int = 0
    raw: list = field(default_factory=list)  # все пойманные JSON-события для отладки

class LLMProvider(ABC):

    @abstractmethod
    async def chat(
        self,
        messages: list[LLMMessage],
        system: str | None = None,
        expect_json: bool = False,   # если True — в промпт добавляется требование JSON
    ) -> LLMResponse:
        """Отправить сообщения и получить ответ"""
        ...

    @abstractmethod
    def get_model_name(self) -> str:
        """Название / идентификатор используемой модели"""
        ...
```

---

## app/services/llm/claude_cli_provider.py

```python
import asyncio
import json
from .base import LLMProvider, LLMMessage, LLMResponse
from .exceptions import LLMProviderError

class ClaudeCLIProvider(LLMProvider):
    """
    Вызывает Claude через CLI-процесс.
    Путь до CLI задаётся в .env: CLAUDE_CLI_PATH=/home/user/.local/bin/claude
    """

    def __init__(self, cli_path: str):
        self.cli_path = cli_path

    def get_model_name(self) -> str:
        return "claude-cli"

    def _build_prompt(
        self,
        messages: list[LLMMessage],
        system: str | None,
        expect_json: bool,
    ) -> str:
        """
        Собирает единый текстовый промпт из system + истории сообщений.

        Формат:
            [SYSTEM]
            {system}

            [ИСТОРИЯ]
            User: ...
            Assistant: ...

            [ВОПРОС]
            {последнее сообщение пользователя}

        Если expect_json=True — добавляет требование вернуть только JSON.
        """
        parts = []

        if system:
            parts.append(f"[SYSTEM]\n{system}\n")

        if len(messages) > 1:
            parts.append("[ИСТОРИЯ]")
            for msg in messages[:-1]:
                prefix = "User" if msg.role == "user" else "Assistant"
                parts.append(f"{prefix}: {msg.content}")
            parts.append("")

        if messages:
            parts.append(f"[ВОПРОС]\n{messages[-1].content}")

        if expect_json:
            parts.append(
                "\n[ВАЖНО] Верни ответ строго в формате JSON и ничего больше. "
                "Никакого текста до или после JSON."
            )

        return "\n".join(parts)

    async def chat(
        self,
        messages: list[LLMMessage],
        system: str | None = None,
        expect_json: bool = False,
    ) -> LLMResponse:
        prompt = self._build_prompt(messages, system, expect_json)

        cmd = [
            self.cli_path,
            "-p", prompt,
            "--output-format", "stream-json",
            "--verbose",
        ]

        try:
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except FileNotFoundError:
            raise LLMProviderError(
                f"Claude CLI не найден: {self.cli_path}",
                provider="claude-cli",
            )

        text_parts = []
        raw_events = []

        async for line in process.stdout:
            line = line.decode("utf-8").strip()
            if not line:
                continue
            try:
                event = json.loads(line)
                raw_events.append(event)

                if event.get("type") == "assistant":
                    message = event.get("message", {})
                    for block in message.get("content", []):
                        if block.get("type") == "text":
                            text_parts.append(block["text"])

            except json.JSONDecodeError:
                continue

        await process.wait()

        content = "".join(text_parts).strip()

        if not content:
            stderr = await process.stderr.read()
            raise LLMProviderError(
                f"Claude CLI не вернул ответ. stderr: {stderr.decode()[:200]}",
                provider="claude-cli",
            )

        return LLMResponse(
            content=content,
            model="claude-cli",
            raw=raw_events,
        )
```

---

## app/services/llm/exceptions.py

```python
class LLMProviderError(Exception):
    """Базовое исключение для ошибок LLM провайдера"""
    def __init__(self, message: str, provider: str, original: Exception | None = None):
        super().__init__(message)
        self.provider = provider
        self.original = original
```

---

## app/services/llm/factory.py

```python
from app.config import settings
from .base import LLMProvider
from .claude_cli_provider import ClaudeCLIProvider
from .exceptions import LLMProviderError

def get_llm_provider() -> LLMProvider:
    """
    Возвращает провайдер согласно LLM_PROVIDER из .env.
    Абстракция сохраняется для будущих провайдеров.
    """
    provider = settings.LLM_PROVIDER.lower()

    if provider == "claude-cli":
        if not settings.CLAUDE_CLI_PATH:
            raise LLMProviderError(
                "CLAUDE_CLI_PATH не задан в .env",
                provider="claude-cli",
            )
        return ClaudeCLIProvider(cli_path=settings.CLAUDE_CLI_PATH)

    else:
        raise LLMProviderError(
            f"Неизвестный провайдер: {provider}. Доступные: claude-cli",
            provider=provider,
        )
```

---

## Обновить app/config.py

Заменить SDK-параметры на CLI:

```python
# LLM
LLM_PROVIDER: str = "claude-cli"
CLAUDE_CLI_PATH: str = "/home/user/.local/bin/claude"
```

Убрать: `ANTHROPIC_API_KEY`, `OPENAI_API_KEY`, `LLM_MODEL`.

---

## app/dependencies.py

```python
from functools import lru_cache
from app.services.llm.factory import get_llm_provider
from app.services.llm.base import LLMProvider

@lru_cache(maxsize=1)
def _create_llm_provider() -> LLMProvider:
    return get_llm_provider()

def get_llm() -> LLMProvider:
    return _create_llm_provider()
```

---

## app/repositories/message_repo.py

```python
import aiosqlite
from app.models.message import Message, MessageRole

async def save_message(
    db: aiosqlite.Connection,
    role: MessageRole,
    content: str,
    source: str = "dialog",
) -> Message:
    """Сохранить сообщение и вернуть с id и created_at"""
    ...

async def get_recent_messages(
    db: aiosqlite.Connection,
    limit: int = 50,
) -> list[Message]:
    """Последние N сообщений, ASC по created_at"""
    ...

async def get_messages_for_context(
    db: aiosqlite.Connection,
    limit: int = 20,
) -> list[Message]:
    """
    Последние N сообщений для передачи в LLM.
    Только role=user и role=assistant, ASC.
    """
    ...
```

---

## app/services/agent/prompts.py

```python
SYSTEM_PROMPT = """Ты — персональный AI ассистент. Твоя задача — помогать пользователю
управлять задачами, целями и ритмами жизни.

Ты знаешь о пользователе всё что он тебе рассказал. Ты помнишь историю разговоров.
Отвечай по-русски, кратко и по делу. Будь дружелюбным, но не навязчивым.

Сейчас ты работаешь в базовом режиме — просто веди диалог и помогай пользователю."""
```

---

## app/api/chat.py — реализация

```python
from fastapi import APIRouter, Depends, HTTPException
from app.db.database import get_db
from app.models.message import ChatRequest
from app.repositories import message_repo
from app.services.llm.base import LLMMessage
from app.services.llm.exceptions import LLMProviderError
from app.services.agent.prompts import SYSTEM_PROMPT
from app.dependencies import get_llm

router = APIRouter(tags=["chat"])

@router.post("/chat")
async def chat(
    request: ChatRequest,
    db=Depends(get_db),
    llm=Depends(get_llm),
):
    # 1. Сохранить user сообщение
    await message_repo.save_message(db, role="user", content=request.message)

    # 2. Получить историю для контекста
    history = await message_repo.get_messages_for_context(db, limit=20)

    # 3. Конвертировать в LLMMessage
    llm_messages = [LLMMessage(role=m.role, content=m.content) for m in history]

    # 4. Вызвать LLM
    try:
        response = await llm.chat(messages=llm_messages, system=SYSTEM_PROMPT)
    except LLMProviderError as e:
        raise HTTPException(status_code=503, detail=str(e))

    # 5. Сохранить ответ ассистента
    assistant_msg = await message_repo.save_message(
        db, role="assistant", content=response.content
    )

    return {
        "message": assistant_msg,
        "model": response.model,
    }


@router.get("/chat/history")
async def get_history(limit: int = 50, db=Depends(get_db)):
    messages = await message_repo.get_recent_messages(db, limit=limit)
    return {"messages": messages}
```

---

## Обновить app/main.py — lifespan

```python
@asynccontextmanager
async def lifespan(app: FastAPI):
    await init_db()

    try:
        provider = get_llm()
        logger.info(f"LLM провайдер готов: {provider.get_model_name()}")
    except LLMProviderError as e:
        logger.error(f"Ошибка LLM провайдера: {e}")

    yield
```

---

## Обновить GET /health

```python
@router.get("/health")
async def health(db=Depends(get_db)):
    try:
        await db.execute("SELECT 1")
        db_status = "ok"
    except Exception:
        db_status = "error"

    try:
        llm = get_llm()
        llm_status = llm.get_model_name()
    except Exception as e:
        llm_status = f"error: {e}"

    return {"status": "ok", "db": db_status, "llm": llm_status}
```

---

## Обновить .env.example

```env
# App
DEBUG=false

# Database
DB_PATH=data/assistant.db

# LLM
LLM_PROVIDER=claude-cli
CLAUDE_CLI_PATH=/home/user/.local/bin/claude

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

## Фронтенд

### templates/index.html

```html
<!DOCTYPE html>
<html lang="ru">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>Personal AI Assistant</title>
    <link rel="stylesheet" href="/static/css/main.css">
</head>
<body>
    <div id="app">
        <aside id="sidebar">
            <div class="sidebar-placeholder">Задачи и цели — скоро</div>
        </aside>
        <main id="chat">
            <div id="messages"></div>
            <div id="input-area">
                <textarea id="input" placeholder="Напиши что-нибудь..." rows="1"></textarea>
                <button id="send">→</button>
            </div>
        </main>
    </div>
    <script src="/static/js/chat.js"></script>
</body>
</html>
```

### static/js/chat.js

```javascript
const API = '/api';
const messagesEl = document.getElementById('messages');
const inputEl = document.getElementById('input');
const sendBtn = document.getElementById('send');

async function loadHistory() {
    const res = await fetch(`${API}/chat/history?limit=50`);
    const data = await res.json();
    data.messages.forEach(renderMessage);
    scrollToBottom();
}

async function sendMessage() {
    const text = inputEl.value.trim();
    if (!text) return;

    inputEl.value = '';
    inputEl.style.height = 'auto';

    renderMessage({role: 'user', content: text});
    const typing = renderTyping();
    scrollToBottom();

    try {
        const res = await fetch(`${API}/chat`, {
            method: 'POST',
            headers: {'Content-Type': 'application/json'},
            body: JSON.stringify({message: text}),
        });
        const data = await res.json();
        typing.remove();
        renderMessage(data.message);
    } catch (e) {
        typing.remove();
        renderMessage({role: 'assistant', content: 'Ошибка соединения'});
    }

    scrollToBottom();
}

function renderMessage(msg) {
    const div = document.createElement('div');
    div.className = `message ${msg.role}`;
    div.textContent = msg.content;
    messagesEl.appendChild(div);
    return div;
}

function renderTyping() {
    const div = document.createElement('div');
    div.className = 'message assistant typing';
    div.textContent = '...';
    messagesEl.appendChild(div);
    return div;
}

function scrollToBottom() {
    messagesEl.scrollTop = messagesEl.scrollHeight;
}

inputEl.addEventListener('input', () => {
    inputEl.style.height = 'auto';
    inputEl.style.height = inputEl.scrollHeight + 'px';
});

inputEl.addEventListener('keydown', (e) => {
    if (e.key === 'Enter' && !e.shiftKey) {
        e.preventDefault();
        sendMessage();
    }
});

sendBtn.addEventListener('click', sendMessage);
loadHistory();
```

### static/css/main.css

```css
* { box-sizing: border-box; margin: 0; padding: 0; }

body {
    font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', sans-serif;
    background: #1a1a1a;
    color: #e0e0e0;
    height: 100vh;
    overflow: hidden;
}

#app { display: flex; height: 100vh; }

#sidebar {
    width: 260px;
    background: #111;
    border-right: 1px solid #333;
    padding: 16px;
    flex-shrink: 0;
}

.sidebar-placeholder { color: #555; font-size: 13px; }

#chat { flex: 1; display: flex; flex-direction: column; overflow: hidden; }

#messages {
    flex: 1;
    overflow-y: auto;
    padding: 24px 16px;
    display: flex;
    flex-direction: column;
    gap: 12px;
}

.message {
    max-width: 70%;
    padding: 10px 14px;
    border-radius: 12px;
    line-height: 1.5;
    font-size: 14px;
    white-space: pre-wrap;
    word-break: break-word;
}

.message.user {
    background: #2563eb;
    color: #fff;
    align-self: flex-end;
    border-bottom-right-radius: 4px;
}

.message.assistant {
    background: #2a2a2a;
    color: #e0e0e0;
    align-self: flex-start;
    border-bottom-left-radius: 4px;
}

.message.typing { color: #666; font-style: italic; }

#input-area {
    display: flex;
    gap: 8px;
    padding: 12px 16px;
    border-top: 1px solid #333;
    align-items: flex-end;
}

#input {
    flex: 1;
    background: #2a2a2a;
    border: 1px solid #444;
    border-radius: 8px;
    color: #e0e0e0;
    font-size: 14px;
    padding: 10px 12px;
    resize: none;
    max-height: 150px;
    outline: none;
    font-family: inherit;
    line-height: 1.4;
}

#input:focus { border-color: #2563eb; }

#send {
    background: #2563eb;
    color: #fff;
    border: none;
    border-radius: 8px;
    padding: 10px 16px;
    font-size: 16px;
    cursor: pointer;
    height: 40px;
}

#send:hover { background: #1d4ed8; }
```

---

## Тесты

### tests/test_llm.py

```python
import pytest
from unittest.mock import patch, AsyncMock, MagicMock
from app.services.llm.claude_cli_provider import ClaudeCLIProvider
from app.services.llm.base import LLMMessage
from app.services.llm.exceptions import LLMProviderError

@pytest.mark.asyncio
async def test_cli_provider_parses_stream():
    """Провайдер правильно парсит stream-json события"""
    provider = ClaudeCLIProvider(cli_path="/usr/bin/claude")

    fake_lines = [
        b'{"type": "assistant", "message": {"content": [{"type": "text", "text": "Привет!"}]}}\n',
        b'{"type": "result", "cost_usd": 0.001}\n',
    ]

    mock_process = AsyncMock()
    mock_process.stdout.__aiter__ = MagicMock(return_value=iter(fake_lines))
    mock_process.stderr.read = AsyncMock(return_value=b"")
    mock_process.wait = AsyncMock()

    with patch('asyncio.create_subprocess_exec', return_value=mock_process):
        result = await provider.chat(
            messages=[LLMMessage(role="user", content="привет")],
        )

    assert result.content == "Привет!"
    assert result.model == "claude-cli"

@pytest.mark.asyncio
async def test_cli_not_found():
    """Если CLI не найден — выбрасывается LLMProviderError"""
    provider = ClaudeCLIProvider(cli_path="/nonexistent/claude")

    with patch('asyncio.create_subprocess_exec', side_effect=FileNotFoundError):
        with pytest.raises(LLMProviderError):
            await provider.chat(messages=[LLMMessage(role="user", content="test")])

@pytest.mark.asyncio
async def test_chat_endpoint(client):
    """POST /api/chat сохраняет сообщения и возвращает ответ"""
    from app.services.llm.base import LLMResponse

    with patch('app.dependencies._create_llm_provider') as mock_factory:
        mock_provider = AsyncMock()
        mock_provider.get_model_name.return_value = "claude-cli"
        mock_provider.chat.return_value = LLMResponse(content="Привет! Чем могу помочь?")
        mock_factory.return_value = mock_provider

        response = await client.post("/api/chat", json={"message": "привет"})

        assert response.status_code == 200
        data = response.json()
        assert data["message"]["role"] == "assistant"
        assert "Привет" in data["message"]["content"]
```

---

## Проверка после выполнения

```bash
# 1. CLI доступен
which claude

# 2. Health показывает провайдер
curl http://localhost:8000/health
# → {"status": "ok", "db": "ok", "llm": "claude-cli"}

# 3. Чат работает
curl -X POST http://localhost:8000/api/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "привет, как дела?"}'
# → {"message": {"role": "assistant", "content": "..."}, "model": "claude-cli"}

# 4. История сохраняется
curl http://localhost:8000/api/chat/history
# → {"messages": [...]}

# 5. В БД есть записи
sqlite3 data/assistant.db "SELECT role, substr(content,1,60) FROM messages;"

# 6. Тесты проходят
pytest tests/test_llm.py -v

# 7. Открыть браузер http://localhost:8000 — написать сообщение — получить ответ
```

---

## Что НЕ делать в этом этапе

- Не реализовывать tool calls — только обычный диалог
- Не добавлять SDK-провайдеры — абстракция есть, реализация позже если понадобится
- Не реализовывать memory extraction
- Не делать SSE / streaming на фронте — это Этап 6
- Не делать sidebar — только чат
- Не реализовывать Celery задачи
