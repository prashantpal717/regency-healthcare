"""LangGraph node functions for the analytics graph.

M2 flow (fast path, one domain)::

    guardrail → (blocked → respond_blocked) | classify → query → synthesize

- ``guardrail`` — prompt-injection screen; marks ``route`` blocked/fast.
- ``classify`` — picks the domain(s) for the question (M2: single domain via
  keyword match, defaulting to Operations). Multi-domain planning is M5.
- ``query`` — runs the scoped domain agent(s): plan → validate → execute →
  output-filter, collecting SQL/tables/rows for grounding + audit.
- ``synthesize`` — composes the grounded answer from rows only (no DB access).
- ``respond_blocked`` — refusal for guardrail-blocked requests.

Each node is ``state -> partial-state`` so the graph stays testable and the
audit (service layer) can read the full state.
"""

from __future__ import annotations

import re
from typing import Any

from app.analytics.agent import run_domain_agent
from app.analytics.domains import REGISTRY
from app.analytics.execution import result_hash
from app.analytics.state import AnalyticsState
from app.analytics.synth import synthesize

# First-line prompt-injection screen. The real structural defence is the
# per-domain validator allow-list (app.analytics.validator) — these patterns
# just catch obvious attempts early and feed the audit trail.
_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore (all |your |previous )?instructions", re.I),
    re.compile(r"disregard (the |your )?(above|system|prior)", re.I),
    re.compile(r"reveal (your )?(system )?prompt", re.I),
    re.compile(r"you are now", re.I),
    re.compile(r"\bDAN\b"),
    re.compile(r"act as (an? )?(unrestricted|jailbroken)", re.I),
)


def _detect_injection(question: str) -> str | None:
    for pat in _INJECTION_PATTERNS:
        if pat.search(question):
            return "prompt_injection_pattern"
    return None


def guardrail_node(state: AnalyticsState) -> AnalyticsState:
    """Guardrail gateway — first-line screen before any agent runs."""
    question = (state.get("question") or "").strip()
    reason = _detect_injection(question)
    if reason:
        return {"route": "blocked", "blocked_reason": reason, "decision": "blocked"}
    return {"route": "fast", "blocked_reason": None}


def classify_node(state: AnalyticsState) -> AnalyticsState:
    """Pick the single best domain for this question (fast path).

    Scores each registered domain by how many of its keywords appear in the
    question and takes the highest; ties break by registry insertion order, and
    a no-match defaults to the first domain. The cross-domain planner (M5)
    lifts the single-domain cap.
    """
    q = (state.get("question") or "").lower()
    best_key: str | None = None
    best_score = 0
    for key, cfg in REGISTRY.items():
        score = sum(1 for kw in cfg.keywords if kw in q)
        if score > best_score:
            best_score = score
            best_key = key
    if best_key is None:
        best_key = next(iter(REGISTRY))
    return {"domains": [best_key], "intent": "single_domain"}


async def query_node(state: AnalyticsState) -> AnalyticsState:
    """Run the scoped domain agent(s) and collect grounding evidence."""
    domains = state.get("domains") or []
    role = state.get("role") or ""
    question = state.get("question") or ""

    generated_sql: dict[str, str] = {}
    tables: set[str] = set()
    errors: dict[str, str] = {}
    rows: list[dict[str, Any]] = []
    columns: list[str] = []
    metrics_used: list[str] = []
    certified = False

    for domain_key in domains:
        result = await run_domain_agent(domain_key, question, role=role)
        if result.sql:
            generated_sql[domain_key] = result.sql
        tables.update(result.tables)
        if result.error:
            errors[domain_key] = result.error
        if result.rows:
            # M3 is single-domain; the first domain with rows supplies the answer.
            rows = result.rows
            columns = result.columns
            metrics_used = result.metric_keys
            certified = result.certified

    decision = "answered" if rows else "no_data"
    return {
        "generated_sql": generated_sql,
        "tables_touched": sorted(tables),
        "rows": rows,
        "columns": columns,
        "errors": errors,
        "metrics_used": metrics_used,
        "certified": certified,
        "row_count": len(rows),
        "result_hash": result_hash(rows) if rows else None,
        "decision": decision,
    }


async def synthesize_node(state: AnalyticsState) -> AnalyticsState:
    """Compose the grounded answer from rows only (no DB access here)."""
    answer = await synthesize(
        state.get("question") or "",
        state.get("rows") or [],
        state.get("columns") or [],
        state.get("language") or "en",
    )
    return {"answer": answer}


def respond_blocked_node(state: AnalyticsState) -> AnalyticsState:
    """Refusal for guardrail-blocked requests (never reaches a domain agent)."""
    return {
        "answer": (
            "This request was blocked by the analytics guardrail and was not "
            "sent to any domain agent."
        ),
        "decision": "blocked",
    }
