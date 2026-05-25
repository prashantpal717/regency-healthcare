"""LangGraph wiring for the health-insights pipeline.

Linear: score → summarise. Data gather happens *outside* the graph in
the service layer so the compiled (sync) graph never touches the DB.

The compiled graph is cached at module level — building a StateGraph is
non-trivial and would otherwise re-run on every API request.
"""

from __future__ import annotations

from functools import lru_cache

from langgraph.graph import END, StateGraph

from app.ai.health_insights import nodes
from app.ai.health_insights.state import HealthInsightsState


def _build() -> "object":
    g: StateGraph = StateGraph(HealthInsightsState)
    g.add_node("score",     nodes.score_node)
    g.add_node("summarise", nodes.summarise_node)

    g.set_entry_point("score")
    g.add_edge("score",     "summarise")
    g.add_edge("summarise", END)

    return g.compile()


@lru_cache(maxsize=1)
def build_health_insights_graph():
    """Module-level compiled-graph singleton."""
    return _build()
