from __future__ import annotations

import asyncio
import os
import tempfile
import time
from pathlib import Path

from .base import LLMMessage, LLMProvider, LLMResponse
from .exceptions import LLMProviderError


class CodexCLIProvider(LLMProvider):
    """
    Calls Codex through `codex exec`.
    The CLI path is configured via .env: CODEX_CLI_PATH=/home/user/.local/bin/codex
    """

    def __init__(
        self,
        cli_path: str,
        model: str | None = None,
        sandbox: str = "read-only",
        timeout_seconds: int = 90,
    ):
        self.cli_path = cli_path
        self.model = model
        self.sandbox = sandbox
        self.timeout_seconds = timeout_seconds

    def get_model_name(self) -> str:
        return f"codex-cli:{self.model}" if self.model else "codex-cli"

    def _build_prompt(
        self,
        messages: list[LLMMessage],
        system: str | None,
        expect_json: bool,
    ) -> str:
        parts: list[str] = [
            "Ты работаешь как LLM внутри personal assistant web app.",
            "Отвечай пользователю напрямую. Не изменяй файлы и не запускай долгие действия.",
        ]

        if system:
            parts.append(f"[SYSTEM]\n{system}")

        if len(messages) > 1:
            parts.append("[ИСТОРИЯ]")
            for msg in messages[:-1]:
                prefix = "User" if msg.role == "user" else "Assistant"
                parts.append(f"{prefix}: {msg.content}")

        if messages:
            parts.append(f"[ВОПРОС]\n{messages[-1].content}")

        if expect_json:
            parts.append(
                "[ВАЖНО] Верни ответ строго в формате JSON и ничего больше. "
                "Никакого текста до или после JSON."
            )

        return "\n\n".join(parts)

    async def chat(
        self,
        messages: list[LLMMessage],
        system: str | None = None,
        expect_json: bool = False,
    ) -> LLMResponse:
        prompt = self._build_prompt(messages, system, expect_json)
        start_ms = int(time.time() * 1000)

        output_fd, output_name = tempfile.mkstemp(prefix="assistant-codex-", suffix=".txt")
        os.close(output_fd)
        output_path = Path(output_name)
        output_path.unlink(missing_ok=True)

        cmd = [
            self.cli_path,
            "-a",
            "never",
            "-s",
            self.sandbox,
            "exec",
            "--skip-git-repo-check",
            "--ignore-user-config",
            "--ignore-rules",
            "--ephemeral",
            "--color",
            "never",
            "-o",
            str(output_path),
        ]
        if self.model:
            cmd.extend(["-m", self.model])
        cmd.append("-")

        try:
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
        except FileNotFoundError as exc:
            raise LLMProviderError(
                f"Codex CLI не найден: {self.cli_path}",
                provider="codex-cli",
                original=exc,
            ) from exc

        try:
            stdout, stderr = await asyncio.wait_for(
                process.communicate(prompt.encode("utf-8")),
                timeout=self.timeout_seconds,
            )
        except TimeoutError as exc:
            content = output_path.read_text(encoding="utf-8").strip() if output_path.exists() else ""
            if content:
                output_path.unlink(missing_ok=True)
                duration_ms = int(time.time() * 1000) - start_ms
                return LLMResponse(
                    content=content,
                    model=self.get_model_name(),
                    prompt_chars=len(prompt),
                    response_chars=len(content),
                    duration_ms=duration_ms,
                    raw=[],
                )
            try:
                process.kill()
            except ProcessLookupError:
                pass
            await process.wait()
            output_path.unlink(missing_ok=True)
            raise LLMProviderError(
                f"Codex CLI не ответил за {self.timeout_seconds} секунд",
                provider="codex-cli",
                original=exc,
            ) from exc
        duration_ms = int(time.time() * 1000) - start_ms

        content = output_path.read_text(encoding="utf-8").strip() if output_path.exists() else ""
        output_path.unlink(missing_ok=True)

        if process.returncode != 0:
            raise LLMProviderError(
                f"Codex CLI завершился с кодом {process.returncode}. stderr: {stderr.decode('utf-8', errors='replace')[:300]}",
                provider="codex-cli",
            )

        if not content:
            fallback = stdout.decode("utf-8", errors="replace").strip()
            content = fallback

        if not content:
            raise LLMProviderError(
                f"Codex CLI не вернул ответ. stderr: {stderr.decode('utf-8', errors='replace')[:300]}",
                provider="codex-cli",
            )

        return LLMResponse(
            content=content,
            model=self.get_model_name(),
            prompt_chars=len(prompt),
            response_chars=len(content),
            duration_ms=duration_ms,
            raw=[],
        )
