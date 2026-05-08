from __future__ import annotations


class LLMProviderError(Exception):
    """Базовое исключение для ошибок LLM провайдера."""

    def __init__(self, message: str, provider: str, original: Exception | None = None):
        super().__init__(message)
        self.provider = provider
        self.original = original


class LLMRateLimitError(LLMProviderError):
    """Rate limit от провайдера."""


class LLMAuthError(LLMProviderError):
    """Ошибка аутентификации (неверный API ключ)."""
