"""LangGraph wiring for the analytics platform (build milestone M1).

M1 flow (minimal, no LLM / no DB)::

    Entry → guardrail → respond → END

Later milestones expand ``guardrail`` into intent-classification + two-speed
routing, and replace ``respond`` with: domain sub-agent(s) → query validator →
output filter → synthesiser. The compiled graph is cached at module level —
building a ``StateGraph`` validates the schema and routing tables, which we
don't want to repeat per request (mirrors the Aria graph pattern).
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from langgraph.graph import END, StateGraph

from app.analytics import nodes
from app.analytics.state import AnalyticsState


def _build() -> Any:
    """Construct and compile the analytics StateGraph (M1 skeleton)."""
    g: StateGraph = StateGraph(AnalyticsState)

    g.add_node("guardrail", nodes.guardrail_node)
    g.add_node("respond", nodes.respond_node)

    g.set_entry_point("guardrail")
    # Both allowed and blocked requests flow to ``respond``, which branches on
    # ``state["route"]``. The conditional fan-out (fast vs planner) is added in
    # M2 — keeping M1 linear keeps the skeleton trivially reviewable.
    g.add_edge("guardrail", "respond")
    g.add_edge("respond", END)

    return g.compile()


@lru_cache(maxsize=1)
def build_analytics_graph() -> Any:
    """Return the compiled analytics graph (module-level singleton)."""
    return _build()
