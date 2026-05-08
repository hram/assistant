from __future__ import annotations

import re
from datetime import datetime
from difflib import SequenceMatcher

from app.models.message import MessageRole
from app.config import settings
from app.repositories import llm_calls_repo, message_repo, task_repo
from app.services.agent.prompts import SYSTEM_PROMPT
from app.services.agent.tool_executor import ToolExecutionError, ToolExecutor
from app.services.context.builder import BuildContext, ContextBuilder
from app.services.context.sources.goals import GoalsSource
from app.services.context.sources.memories import MemoriesSource
from app.services.context.sources.rhythms import RhythmsSource
from app.services.context.sources.running import RunningSource
from app.services.context.sources.tasks import TasksSource
from app.services.memory_service import MemoryService
from app.services.llm.base import LLMMessage, LLMProvider


class Agent:
    def __init__(self, llm: LLMProvider):
        self.llm = llm
        self.executor = ToolExecutor()
        self.memory_service = MemoryService(llm=llm)
        self.context_builder = ContextBuilder(
            sources=[
                RhythmsSource(),
                TasksSource(),
                GoalsSource(),
                MemoriesSource(),
                RunningSource(),
            ]
        )

    async def handle_message(self, user_text: str, db) -> str:
        await message_repo.save_message(db, role=MessageRole.USER, content=user_text)

        direct_response = await self._try_direct_intent(user_text, db)
        if direct_response:
            await message_repo.save_message(db, role=MessageRole.ASSISTANT, content=direct_response)
            return direct_response

        history = await message_repo.get_messages_for_context(db, limit=20)
        built_context = await self.context_builder.build(
            BuildContext(
                user_message=user_text,
                current_time=datetime.now(),
                db=db,
                trigger="dialog",
            )
        )
        system = self._build_system(built_context.text)
        llm_messages = self._format_history_for_llm(history)

        response = await self.llm.chat(
            messages=llm_messages,
            system=system,
            expect_json=False,
        )
        await llm_calls_repo.log_call(
            db,
            source="dialog",
            prompt_chars=response.prompt_chars,
            response_chars=response.response_chars,
            duration_ms=response.duration_ms,
        )

        tool_call = await self.executor.parse_tool_call(response.content)
        if tool_call:
            try:
                result = await self.executor.execute(tool_call, db)
            except ToolExecutionError as exc:
                result = f"Ошибка выполнения: {exc}"
            await message_repo.save_message(db, role=MessageRole.ASSISTANT, content=result)
            return result

        await message_repo.save_message(db, role=MessageRole.ASSISTANT, content=response.content)
        if settings.AUTO_MEMORY_EXTRACTION:
            await self._extract_memories_background(db)
        return response.content

    async def _try_direct_intent(self, user_text: str, db) -> str | None:
        task_intent = self._parse_direct_task_intent(user_text)
        if not task_intent:
            return await self._try_direct_task_list(user_text, db)

        kind, body = task_intent
        parent_task_id = None
        parent_match = re.search(r"(?:\s|^)(?:к|для)\s+задач[еи]\s+(?P<id>\d+)(?:\s|$)", body, flags=re.IGNORECASE)
        if parent_match:
            parent_task_id = int(parent_match.group("id"))
            body = (body[: parent_match.start()] + " " + body[parent_match.end() :]).strip()

        if kind == "subtask" and parent_task_id is None:
            return None

        title = body.strip(" .,:;\"'«»")
        if not title:
            return None

        title = title[0].upper() + title[1:]
        task = await task_repo.create_task(db, title=title, parent_task_id=parent_task_id)
        if parent_task_id:
            return f"✓ Подзадача «{task.title}» создана к задаче {parent_task_id} (id={task.id})"
        return f"✓ Задача «{task.title}» создана (id={task.id})"

    async def _try_direct_task_list(self, user_text: str, db) -> str | None:
        text = user_text.lower()
        asks_tasks = any(phrase in text for phrase in [
            "что мне сделать",
            "что сделать",
            "какие задачи",
            "список задач",
            "активные задачи",
            "мои задачи",
            "что на сегодня",
        ])
        if not asks_tasks:
            return None

        tasks = await task_repo.get_tasks(db, status="todo", limit=20)
        if not tasks:
            return "Активных задач сейчас нет."

        lines = [f"Активные задачи ({len(tasks)}):"]
        for task in tasks:
            meta = []
            if task.parent_task_id:
                meta.append(f"подзадача к {task.parent_task_id}")
            if task.due_at:
                meta.append(f"до {task.due_at.strftime('%d.%m %H:%M')}")
            suffix = f" ({', '.join(meta)})" if meta else ""
            lines.append(f"- [{task.id}] {task.title}{suffix}")
        return "\n".join(lines)

    def _parse_direct_task_intent(self, user_text: str) -> tuple[str, str] | None:
        words = re.findall(r"[а-яёa-z0-9]+", user_text.lower())
        if len(words) < 3:
            return None

        verb_index = self._find_fuzzy_word(words, {"добавь", "создай", "поставь", "запиши"}, max_index=2)
        if verb_index is None:
            return None

        task_index = self._find_fuzzy_word(words, {"задачу", "подзадачу"}, min_index=verb_index + 1, max_index=verb_index + 4)
        if task_index is None:
            return None

        kind = "subtask" if self._is_close_word(words[task_index], "подзадачу") else "task"
        body_match = re.search(r"\b" + re.escape(words[task_index]) + r"\b(?P<body>.+)$", user_text, flags=re.IGNORECASE)
        if not body_match:
            return None

        body = body_match.group("body").strip()
        return (kind, body) if body else None

    def _find_fuzzy_word(
        self,
        words: list[str],
        candidates: set[str],
        min_index: int = 0,
        max_index: int | None = None,
    ) -> int | None:
        end = len(words) if max_index is None else min(len(words), max_index + 1)
        for index in range(min_index, end):
            if any(self._is_close_word(words[index], candidate) for candidate in candidates):
                return index
        return None

    def _is_close_word(self, word: str, candidate: str) -> bool:
        if word == candidate:
            return True
        if abs(len(word) - len(candidate)) > 2:
            return False
        return SequenceMatcher(None, word, candidate).ratio() >= 0.74

    def _build_system(self, context_text: str) -> str:
        date_block = f"\n## Текущее время\nСейчас: {self._format_datetime(datetime.now())}\n"
        context_block = f"\n## Текущий контекст\n{context_text}\n" if context_text else ""
        return SYSTEM_PROMPT + date_block + context_block

    def _build_system_with_memory(self, memories: list[str]) -> str:
        context_text = ""
        if memories:
            context_text = "[Что ты знаешь о пользователе]\n" + "\n".join(f"  - {memory}" for memory in memories)
        return self._build_system(context_text)

    def _format_history_for_llm(self, messages: list) -> list[LLMMessage]:
        result = []
        for message in messages:
            role = getattr(message.role, "value", message.role)
            if self._is_history_noise(role, message.content):
                if role == "assistant" and self._is_provider_error(message.content) and result:
                    result.pop()
                continue
            content = message.content
            if getattr(message, "created_at", None):
                content = f"[{self._format_datetime(message.created_at)}] {content}"
            result.append(LLMMessage(role=role, content=content))
        return self._trim_history_to_user_start(result)

    def _trim_history_to_user_start(self, messages: list[LLMMessage]) -> list[LLMMessage]:
        for index, message in enumerate(messages):
            if message.role == "user":
                return messages[index:]
        return []

    def _is_history_noise(self, role: str, content: str) -> bool:
        text = content.strip().lower()
        if role == "user" and text in {
            "проверка связи",
            "проверка связи, ответь коротко",
        }:
            return True
        if role == "assistant" and text in {"на связи.", "на связи"}:
            return True
        return self._is_provider_error(content)

    def _is_provider_error(self, content: str) -> bool:
        text = content.strip().lower()
        provider_error_markers = (
            "you've hit your limit",
            "you have hit your limit",
            "resets 1am",
            "internal server error",
            "ошибка: internal server error",
        )
        return any(marker in text for marker in provider_error_markers)

    def _format_datetime(self, value: datetime) -> str:
        return value.strftime("%d.%m.%Y, %H:%M")

    async def _extract_memories_background(self, db) -> None:
        try:
            messages = await message_repo.get_messages_for_context(db, limit=20)
            await self.memory_service.extract_and_save(messages, db)
        except Exception:
            pass
