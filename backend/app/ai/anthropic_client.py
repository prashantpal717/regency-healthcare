"""Live Anthropic Claude implementation.

Wraps the ``anthropic`` SDK's async client, targeting Claude Sonnet 4.
Both ``complete()`` and ``stream()`` catch ``anthropic.APIError`` and
silently fall back to ``DemoClient`` on transient failures.  This means
the UI never sees an unrecoverable AI error — it just gets a demo
response instead of a live one.

The fallback is per-call: if the next request succeeds, it goes through
the live path again.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Any

import structlog

from app.ai.client import LLMClient, LLMUsage

log = structlog.get_logger()

_MODEL = "claude-sonnet-4-6"  # claude-sonnet-4-20250514 → current equivalent


class AnthropicClient(LLMClient):
    """Anthropic Claude implementation.

    Falls back to DemoClient silently on APIError so the UI stays functional
    even during transient API outages.
    """

    def __init__(self) -> None:
        import anthropic

        from app.config import settings

        self._client = anthropic.AsyncAnthropic(api_key=settings.ANTHROPIC_API_KEY)

    async def complete(self, system: str, messages: list[dict], **kwargs: Any) -> str:
        import anthropic

        max_tokens: int = kwargs.get("max_tokens", 1024)
        temperature: float = kwargs.get("temperature", 0.7)

        try:
            response = await self._client.messages.create(
                model=_MODEL,
                max_tokens=max_tokens,
                system=system,
                messages=messages,
            )
            return response.content[0].text  # type: ignore[union-attr]
        except anthropic.APIError as exc:
            log.warning("anthropic_complete_fallback", error=str(exc))
            from app.ai.demo_client import DemoClient

            return await DemoClient().complete(system, messages, **kwargs)

    async def complete_with_usage(
        self, system: str, messages: list[dict], **kwargs: Any
    ) -> tuple[str, LLMUsage]:
        """:meth:`complete` plus Claude's own token accounting.

        Mirrors :meth:`complete` exactly — including the silent DemoClient
        fallback on ``APIError`` — so a caller that meters cost never behaves
        differently from one that doesn't. On the fallback path the usage is
        reported as ``provider="none"`` with zero tokens, which is truthful:
        no Anthropic tokens were spent, and the analytics pipeline can tell a
        degraded call apart from a genuinely free demo-mode one.
        """
        import anthropic

        max_tokens: int = kwargs.get("max_tokens", 1024)

        try:
            response = await self._client.messages.create(
                model=_MODEL,
                max_tokens=max_tokens,
                system=system,
                messages=messages,
            )
            usage = getattr(response, "usage", None)
            return response.content[0].text, LLMUsage(  # type: ignore[union-attr]
                prompt_tokens=getattr(usage, "input_tokens", 0) or 0,
                completion_tokens=getattr(usage, "output_tokens", 0) or 0,
                provider="anthropic",
                model=_MODEL,
            )
        except anthropic.APIError as exc:
            log.warning("anthropic_complete_usage_fallback", error=str(exc))
            from app.ai.demo_client import DemoClient

            text = await DemoClient().complete(system, messages, **kwargs)
            return text, LLMUsage()

    async def stream(
        self, system: str, messages: list[dict], **kwargs: Any
    ) -> AsyncIterator[str]:
        import anthropic

        max_tokens: int = kwargs.get("max_tokens", 1024)

        try:
            async with self._client.messages.stream(
                model=_MODEL,
                max_tokens=max_tokens,
                system=system,
                messages=messages,
            ) as stream:
                async for text in stream.text_stream:
                    yield text
        except anthropic.APIError as exc:
            log.warning("anthropic_stream_fallback", error=str(exc))
            from app.ai.demo_client import DemoClient

            async for chunk in DemoClient().stream(system, messages, **kwargs):
                yield chunk
