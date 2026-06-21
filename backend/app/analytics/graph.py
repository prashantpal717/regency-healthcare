"""LangGraph wiring for the analytics platform.

M2 flow (fast path, single domain)::

    guardrail ─┬─(blocked)→ respond_blocked → END
               └─(fast)→ classify → query → synthesize → END

M5 expands ``classify`` into two-speed routing (fast single-domain vs. a
planner that fans out to multiple domain agents and synthesises). The compiled
graph is cached at module level — building/validating a ``StateGraph`` per
request is wasteful (mirrors the Aria graph pattern).
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from langgraph.graph import END, StateGraph

from app.analytics import nodes
from app.analytics.state import AnalyticsState


def _after_guardrail(state: AnalyticsState) -> str:
    """Route to the refusal node when blocked, else into the query pipeline."""
    return "blocked" if state.get("route") == "blocked" else "fast"


def _build() -> Any:
    """Construct and compile the analytics StateGraph (M2)."""
    g: StateGraph = StateGraph(AnalyticsState)

    g.add_node("guardrail", nodes.guardrail_node)
    g.add_node("classify", nodes.classify_node)
    g.add_node("query", nodes.query_node)
    g.add_node("synthesize", nodes.synthesize_node)
    g.add_node("blocked", nodes.respond_blocked_node)

    g.set_entry_point("guardrail")
    g.add_conditional_edges(
        "guardrail", _after_guardrail, {"blocked": "blocked", "fast": "classify"}
    )
    g.add_edge("blocked", END)
    g.add_edge("classify", "query")
    g.add_edge("query", "synthesize")
    g.add_edge("synthesize", END)

    return g.compile()


@lru_cache(maxsize=1)
def build_analytics_graph() -> Any:
    """Return the compiled analytics graph (module-level singleton)."""
    return _build()
