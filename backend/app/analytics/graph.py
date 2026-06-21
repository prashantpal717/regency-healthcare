"""LangGraph wiring for the analytics platform — two-speed orchestrator (M5).

::

    guardrail ─┬─(blocked)→ respond_blocked → END
               └→ classify ─┬─(fast)→ query → synthesize → END
                            └─(planner)→ plan → query → synthesize → END

The fast path serves single-domain lookups directly; the planner path runs an
explicit plan then fans the cross-domain question out to multiple domain agents
before synthesis (the Deep-Agents-style pattern, kept on the complex path only
to avoid latency/cost on simple questions). Both converge at ``query`` →
``synthesize``. The compiled graph is cached at module level.
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any

from langgraph.graph import END, StateGraph

from app.analytics import nodes
from app.analytics.state import AnalyticsState


def _after_guardrail(state: AnalyticsState) -> str:
    """Refuse blocked requests, else continue to classification."""
    return "blocked" if state.get("route") == "blocked" else "classify"


def _after_classify(state: AnalyticsState) -> str:
    """Pick the fast (single-domain) or planner (cross-domain) path."""
    return "planner" if state.get("route") == "planner" else "fast"


def _build() -> Any:
    """Construct and compile the analytics StateGraph (M5)."""
    g: StateGraph = StateGraph(AnalyticsState)

    g.add_node("guardrail", nodes.guardrail_node)
    g.add_node("classify", nodes.classify_node)
    g.add_node("plan", nodes.plan_node)
    g.add_node("query", nodes.query_node)
    g.add_node("synthesize", nodes.synthesize_node)
    g.add_node("blocked", nodes.respond_blocked_node)

    g.set_entry_point("guardrail")
    g.add_conditional_edges(
        "guardrail", _after_guardrail, {"blocked": "blocked", "classify": "classify"}
    )
    g.add_conditional_edges(
        "classify", _after_classify, {"fast": "query", "planner": "plan"}
    )
    g.add_edge("plan", "query")
    g.add_edge("query", "synthesize")
    g.add_edge("synthesize", END)
    g.add_edge("blocked", END)

    return g.compile()


@lru_cache(maxsize=1)
def build_analytics_graph() -> Any:
    """Return the compiled analytics graph (module-level singleton)."""
    return _build()
