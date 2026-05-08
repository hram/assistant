from __future__ import annotations

import asyncio
import json
import time

from .base import LLMMessage, LLMProvider, LLMResponse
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
        parts: list[str] = []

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
        start_ms = int(time.time() * 1000)

        cmd = [
            self.cli_path,
            "-p",
            prompt,
            "--output-format",
            "stream-json",
            "--verbose",
        ]

        try:
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except FileNotFoundError as exc:
            raise LLMProviderError(
                f"Claude CLI не найден: {self.cli_path}",
                provider="claude-cli",
                original=exc,
            ) from exc

        if process.stdout is None or process.stderr is None:
            raise LLMProviderError(
                "Claude CLI process streams are unavailable",
                provider="claude-cli",
            )

        text_parts: list[str] = []
        raw_events: list[dict] = []

        async for line in process.stdout:
            decoded = line.decode("utf-8").strip()
            if not decoded:
                continue
            try:
                event = json.loads(decoded)
            except json.JSONDecodeError:
                continue

            raw_events.append(event)
            if event.get("type") == "assistant":
                message = event.get("message", {})
                for block in message.get("content", []):
                    if block.get("type") == "text" and "text" in block:
                        text_parts.append(block["text"])

        await process.wait()
        duration_ms = int(time.time() * 1000) - start_ms

        content = "".join(text_parts).strip()
        if not content:
            stderr = (await process.stderr.read()).decode("utf-8", errors="replace").strip()
            raise LLMProviderError(
                f"Claude CLI не вернул ответ. stderr: {stderr[:200]}",
                provider="claude-cli",
            )

        return LLMResponse(
            content=content,
            model=self.get_model_name(),
            prompt_chars=len(prompt),
            response_chars=len(content),
            duration_ms=duration_ms,
            raw=raw_events,
        )
