from __future__ import annotations

from app.config import settings

from .base import LLMProvider
from .exceptions import LLMProviderError
from .claude_cli_provider import ClaudeCLIProvider
from .codex_cli_provider import CodexCLIProvider


def get_llm_provider() -> LLMProvider:
    provider = settings.LLM_PROVIDER.lower()

    if provider == "claude-cli":
        if not settings.CLAUDE_CLI_PATH:
            raise LLMProviderError(
                "CLAUDE_CLI_PATH не задан в .env",
                provider="claude-cli",
            )
        return ClaudeCLIProvider(cli_path=settings.CLAUDE_CLI_PATH)

    if provider == "codex-cli":
        if not settings.CODEX_CLI_PATH:
            raise LLMProviderError(
                "CODEX_CLI_PATH не задан в .env",
                provider="codex-cli",
            )
        return CodexCLIProvider(
            cli_path=settings.CODEX_CLI_PATH,
            model=settings.CODEX_MODEL or None,
            sandbox=settings.CODEX_SANDBOX,
            timeout_seconds=settings.CODEX_TIMEOUT_SECONDS,
        )

    raise LLMProviderError(
        f"Неизвестный провайдер: {provider}. Доступные: claude-cli, codex-cli",
        provider=provider,
    )
