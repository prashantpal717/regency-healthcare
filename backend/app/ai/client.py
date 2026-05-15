"""Abstract base class for all LLM interactions.

No router, service, or middleware ever imports a vendor SDK directly.
Instead, every AI call goes through the two methods defined here:

- ``complete()`` — single-turn request/response.
- ``stream()``   — yields text chunks as they arrive.

Concrete implementations live in ``anthropic_client.py`` (live Claude)
and ``demo_client.py`` (offline fallback).  The factory in
``__init__.py`` decides which one to instantiate.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import AsyncIterator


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
