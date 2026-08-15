"""Abstract base class for all LLM interactions.

No router, service, or middleware ever imports a vendor SDK directly.
Instead, every AI call goes through the methods defined here:

- ``complete()``            — single-turn request/response.
- ``stream()``              — yields text chunks as they arrive.
- ``complete_with_usage()`` — ``complete()`` plus the provider's token
  accounting, for callers that need to meter cost (WhatsApp analytics).

Concrete implementations live in ``anthropic_client.py`` (live Claude)
and ``demo_client.py`` (offline fallback).  The factory in
``__init__.py`` decides which one to instantiate.

Why ``complete_with_usage`` is a *separate* method rather than a changed
``complete()`` return type
--------------------------------------------------------------------------
Practically every service in the codebase calls ``complete()`` and unpacks a
bare ``str``. Widening that return type to a tuple would be a breaking change
across the whole backend for the benefit of one caller — exactly the kind of
out-of-scope blast radius root ``CLAUDE.md`` rule #1 forbids. Instead this is
purely additive: the ABC ships a concrete default that delegates to
``complete()`` and reports zero usage, so ``DemoClient`` and any future client
inherit working behaviour with no edit at all. Only ``AnthropicClient``
overrides it, because only it has a real token count to report.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator
from dataclasses import dataclass


@dataclass(frozen=True)
class LLMUsage:
    """Token accounting for a single completion.

    Zero-valued (and ``provider="none"``) when the underlying client cannot
    report usage — the offline ``DemoClient``, or a live client that fell back
    to it mid-call. Callers must treat zeros as "not measured", never as
    "genuinely free": a demo-mode reply really did cost nothing, but so does a
    silently-degraded live call, and the analytics pipeline distinguishes the
    two by ``provider``.
    """

    prompt_tokens: int = 0
    completion_tokens: int = 0
    provider: str = "none"
    model: str = ""

    @property
    def total_tokens(self) -> int:
        return self.prompt_tokens + self.completion_tokens


class LLMClient(ABC):
    """
    Abstract interface for all LLM interactions.
    No router, service, or other module imports from vendor SDKs directly.
    All AI calls go through this interface.
    """

    @abstractmethod
    async def complete(self, system: str, messages: list[dict], **kwargs) -> str:
        """Single-turn completion. Returns full response string."""
        ...

    @abstractmethod
    async def stream(
        self, system: str, messages: list[dict], **kwargs
    ) -> AsyncIterator[str]:
        """Streaming completion. Yields text chunks as they arrive."""
        ...

    async def complete_with_usage(
        self, system: str, messages: list[dict], **kwargs
    ) -> tuple[str, LLMUsage]:
        """Single-turn completion plus token accounting.

        Default implementation delegates to :meth:`complete` and reports an
        empty :class:`LLMUsage`, so every existing client keeps working
        unchanged. Clients backed by a provider that returns usage metadata
        override this.
        """
        return await self.complete(system, messages, **kwargs), LLMUsage()
