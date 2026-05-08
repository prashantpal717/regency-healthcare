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
