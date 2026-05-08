from __future__ import annotations

from functools import lru_cache

from fastapi import HTTPException, status

from app.services.llm.base import LLMProvider
from app.services.llm.exceptions import LLMProviderError
from app.services.llm.factory import get_llm_provider


@lru_cache(maxsize=1)
def _create_llm_provider() -> LLMProvider:
    return get_llm_provider()


def get_llm() -> LLMProvider:
    try:
        return _create_llm_provider()
    except LLMProviderError as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=str(exc),
        ) from exc
