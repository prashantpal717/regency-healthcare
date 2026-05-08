from __future__ import annotations

from functools import lru_cache

from app.ai.client import LLMClient


@lru_cache(maxsize=1)
def get_llm_client() -> LLMClient:
    """Return the appropriate LLM client based on settings.ai_mode.

    Cached — the same instance is reused for the lifetime of the process.
    """
    from app.config import settings

    if settings.ai_mode == "live":
        from app.ai.anthropic_client import AnthropicClient

        return AnthropicClient()

    from app.ai.demo_client import DemoClient

    return DemoClient()


__all__ = ["LLMClient", "get_llm_client"]
