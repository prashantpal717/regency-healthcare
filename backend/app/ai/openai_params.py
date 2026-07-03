"""Model-appropriate parameters for OpenAI ``chat.completions`` calls.

OpenAI's reasoning models (the ``gpt-5`` family and the ``o1``/``o3``/``o4``
series) changed the completion contract and will 400 otherwise:

* ``max_tokens`` is rejected — they require ``max_completion_tokens``.
* Any non-default ``temperature`` is rejected — only the default (1) is allowed.
* Part of the budget is spent on hidden *reasoning* tokens, so a cap sized for a
  classic model comes back empty (``finish_reason=length`` with no content).
  ``reasoning_effort="minimal"`` keeps that overhead — and the latency/cost —
  small, but the cap still has to be generous.

Classic chat models (``gpt-4o``, ``gpt-4.1``, …) keep the old
``max_tokens`` + ``temperature`` behaviour.

Centralised here so every OpenAI caller (the Aria graph, the health-insights
graph, and any future service) stays consistent instead of each one
re-discovering the 400s and silently degrading to its offline fallback — which
is exactly how the WhatsApp/Aria bot ended up dumping raw knowledge-base text.
"""

from __future__ import annotations

from app.config import settings


def is_reasoning_model(model: str | None = None) -> bool:
    """True for OpenAI reasoning models (``gpt-5`` / ``o``-series)."""
    m = (model or settings.OPENAI_MODEL).lower()
    return m.startswith(("gpt-5", "o1", "o3", "o4"))


def chat_output_kwargs(reasoning_cap: int, classic_cap: int, classic_temp: float) -> dict:
    """Return the token/temperature kwargs the configured model accepts.

    Args:
        reasoning_cap: ``max_completion_tokens`` for reasoning models. Must be
            large enough to survive the reasoning phase and still emit the
            visible answer (a tiny cap yields an empty completion).
        classic_cap: ``max_tokens`` for classic chat models.
        classic_temp: ``temperature`` for classic chat models (omitted for
            reasoning models, which only accept the default).
    """
    if is_reasoning_model():
        return {"max_completion_tokens": reasoning_cap, "reasoning_effort": "minimal"}
    return {"max_tokens": classic_cap, "temperature": classic_temp}
