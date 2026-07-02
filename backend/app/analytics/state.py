"""Typed state for the analytics LangGraph (build milestone M1).

The state is intentionally forward-looking: M1 only populates a subset, but
the shape anticipates the domain sub-agents, query validator, and synthesiser
that arrive in later milestones, so the graph doesn't need re-typing as nodes
are filled in.
"""

from __future__ import annotations

from typing import Any, Literal, TypedDict

# Routing decision produced by the (future) router node. ``blocked`` is set by
# the guardrail gateway; ``fast`` / ``planner`` are the two-speed paths.
RouteDecision = Literal["fast", "planner", "blocked"]


class AnalyticsState(TypedDict, total=False):
    """Mutable state threaded through the analytics graph.

    Fields populated in M1:
        question, language, role, route, blocked_reason, answer, decision.
    Fields reserved for later milestones (M2+):
        intent, domains, generated_sql, tables_touched, row_count,
        result_hash, aggregates.
    """

    # ── Input ────────────────────────────────────────────────────────────
    question: str
    language: str            # "en" | "hi"
    role: str                # caller's role (for RBAC / output filtering)

    # ── Guardrail / routing ──────────────────────────────────────────────
    route: RouteDecision
    blocked_reason: str | None
    intent: str
    plan: list[str]                    # planner todos (cross-domain path)

    # ── Domain work ──────────────────────────────────────────────────────
    domains: list[str]
    generated_sql: dict[str, str]      # domain → SQL
    tables_touched: list[str]
    rows: list[dict[str, Any]]         # output-filtered result rows (legacy/single)
    columns: list[str]
    # Per-domain outputs powering cross-domain synthesis (one entry per domain
    # that returned rows): {domain, label_en/hi, metric_label_en/hi, rows, columns}.
    domain_outputs: list[dict[str, Any]]
    errors: dict[str, str]             # domain → validation/execution error
    metrics_used: list[str]            # certified metric keys behind the answer
    certified: bool                    # True when answered from certified metrics
    suggestions: list[str]             # on no_data: what the domains CAN answer

    # ── Output ───────────────────────────────────────────────────────────
    answer: str
    decision: str            # "answered" | "blocked" | "no_data"
    row_count: int
    result_hash: str | None
