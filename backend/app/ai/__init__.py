"""AI client factory — the only import site for LLM access.

Every module that needs to call an LLM imports ``get_llm_client()`` from
here.  The factory inspects ``settings.ai_mode``:

- ``"live"`` → ``AnthropicClient`` (requires ``ANTHROPIC_API_KEY``).
- ``"demo"`` → ``DemoClient``  (keyword-matching, deterministic, free).

The returned instance is cached (``lru_cache``) so the same client is
reused for the lifetime of the process, avoiding repeated SDK
initialisation.
"""

from __future__ import annotations

from functools import lru_cache

from app.ai.client import LLMClient, LLMUsage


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


__all__ = ["LLMClient", "LLMUsage", "get_llm_client"]
