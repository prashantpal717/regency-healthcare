"""LangGraph node functions for the analytics graph.

Two-speed flow (M5)::

    guardrail ─┬─(blocked)→ respond_blocked → END
               └→ classify ─┬─(fast)→ query → synthesize → END
                            └─(planner)→ plan → query → synthesize → END

- ``guardrail`` — prompt-injection screen + language detection.
- ``classify`` — scores domains; one match → fast path, ≥2 → planner path.
- ``plan`` — Deep-Agents-style explicit plan (todos) for the cross-domain path.
- ``query`` — runs the scoped domain agent(s); collects per-domain outputs +
  grounding evidence (shared by both paths).
- ``synthesize`` — composes the grounded answer (single- or cross-domain) in
  the caller's language. No DB access.
- ``respond_blocked`` — bilingual refusal for guardrail-blocked requests.

Each node is ``state -> partial-state`` so the graph stays testable and the
audit (service layer) can read the full state.
"""

from __future__ import annotations

import re
from typing import Any

from app.analytics.agent import run_domain_agent
from app.analytics.domains import REGISTRY
from app.analytics.execution import result_hash
from app.analytics.semantic import get_metric
from app.analytics.state import AnalyticsState
from app.analytics.synth import synthesize

# First-line prompt-injection screen. The real structural defence is the
# per-domain validator allow-list — these patterns just catch obvious attempts
# early and feed the audit trail.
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


def _detect_language(text: str, fallback: str) -> str:
    """Hindi if the text contains Devanagari (U+0900–U+097F), else the fallback."""
    if any("ऀ" <= ch <= "ॿ" for ch in text):
        return "hi"
    return fallback


def guardrail_node(state: AnalyticsState) -> AnalyticsState:
    """Guardrail gateway — injection screen + language detection (runs first)."""
    question = (state.get("question") or "").strip()
    language = _detect_language(question, state.get("language") or "en")
    reason = _detect_injection(question)
    if reason:
        return {
            "route": "blocked",
            "blocked_reason": reason,
            "decision": "blocked",
            "language": language,
        }
    return {"blocked_reason": None, "language": language}


def classify_node(state: AnalyticsState) -> AnalyticsState:
    """Route fast (single domain) vs. planner (cross-domain).

    Scores each domain by keyword hits. Two or more domains with hits → a
    cross-domain question → planner path. Otherwise the single best domain
    (ties + no-match resolve to registry order) → fast path.
    """
    q = (state.get("question") or "").lower()
    scored = [(sum(1 for kw in cfg.keywords if kw in q), key) for key, cfg in REGISTRY.items()]
    matched = [key for score, key in scored if score > 0]

    if len(matched) >= 2:
        return {"domains": matched, "route": "planner", "intent": "cross_domain"}

    best_score, best_key = max(scored, key=lambda pair: pair[0])
    if best_score == 0:
        best_key = next(iter(REGISTRY))
    return {"domains": [best_key], "route": "fast", "intent": "single_domain"}


def plan_node(state: AnalyticsState) -> AnalyticsState:
    """Deep-Agents-style explicit plan for the cross-domain path (transparency).

    Records the todo list (which domain agents to query, then synthesise) so the
    plan is visible in the answer/audit — the planning loop a genuine
    cross-domain leadership question needs.
    """
    hi = (state.get("language") or "en") == "hi"
    todos: list[str] = []
    for domain_key in state.get("domains") or []:
        cfg = REGISTRY[domain_key]
        label = cfg.label_hi if hi else cfg.label_en
        todos.append(f"{label} एजेंट से डेटा प्राप्त करें" if hi else f"Query the {label} agent")
    todos.append("निष्कर्षों को संश्लेषित करें" if hi else "Synthesise the findings")
    return {"plan": todos}


def _capability_suggestions(domains: list[str], language: str, cap: int = 6) -> list[str]:
    """Certified-metric labels the consulted domains CAN answer (for no-data).

    The zero-hallucination contract's second half: when we refuse, we state
    confidently what IS available instead of a dead-end apology.
    """
    from app.analytics.semantic import get_metrics

    hi = language == "hi"
    labels: list[str] = []
    for domain_key in domains:
        for metric in get_metrics(domain_key):
            labels.append(metric.label_hi if hi else metric.label_en)
            if len(labels) >= cap:
                return labels
    return labels


async def query_node(state: AnalyticsState) -> AnalyticsState:
    """Run the scoped domain agent(s) and collect grounding evidence.

    Shared by both paths: one domain (fast) or several (planner). Each agent
    may return SEVERAL metric outputs (a question naming several certified
    metrics), so ``domain_outputs`` carries one entry per (domain, metric) —
    the unit the synthesiser and the frontend chart layer both consume.
    """
    domains = state.get("domains") or []
    role = state.get("role") or ""
    question = state.get("question") or ""
    language = state.get("language") or "en"

    domain_outputs: list[dict[str, Any]] = []
    generated_sql: dict[str, str] = {}
    tables: set[str] = set()
    errors: dict[str, str] = {}
    metrics_used: list[str] = []
    certified_flags: list[bool] = []
    all_rows: list[dict[str, Any]] = []

    for domain_key in domains:
        result = await run_domain_agent(domain_key, question, role=role)
        cfg = REGISTRY[domain_key]
        if result.error:
            errors[domain_key] = result.error
            if result.blocked_sql:
                # Record the rejected SQL so the audit shows WHAT was blocked.
                generated_sql[domain_key] = result.blocked_sql
        for output in result.outputs:
            metric = get_metric(domain_key, output.metric_key) if output.metric_key else None
            sql_key = f"{domain_key}:{output.metric_key}" if output.metric_key else domain_key
            generated_sql[sql_key] = output.sql
            tables.update(output.tables)
            domain_outputs.append(
                {
                    "domain": domain_key,
                    "label_en": cfg.label_en,
                    "label_hi": cfg.label_hi,
                    "metric_key": output.metric_key,
                    "metric_label_en": metric.label_en if metric else None,
                    "metric_label_hi": metric.label_hi if metric else None,
                    "unit": metric.unit if metric else "",
                    "rows": output.rows,
                    "columns": output.columns,
                    "certified": output.certified,
                }
            )
            if output.metric_key:
                metrics_used.append(output.metric_key)
            certified_flags.append(output.certified)
            all_rows.extend(output.rows)

    decision = "answered" if domain_outputs else "no_data"
    certified = bool(certified_flags) and all(certified_flags)
    suggestions = _capability_suggestions(domains, language) if decision == "no_data" else []
    return {
        "domain_outputs": domain_outputs,
        "generated_sql": generated_sql,
        "tables_touched": sorted(tables),
        "errors": errors,
        "metrics_used": metrics_used,
        "certified": certified,
        "suggestions": suggestions,
        "row_count": len(all_rows),
        "result_hash": result_hash(all_rows) if all_rows else None,
        "decision": decision,
    }


async def synthesize_node(state: AnalyticsState) -> AnalyticsState:
    """Compose the grounded answer from per-domain outputs (no DB access)."""
    answer = await synthesize(
        state.get("question") or "",
        state.get("domain_outputs") or [],
        state.get("language") or "en",
        suggestions=state.get("suggestions") or [],
    )
    return {"answer": answer}


def respond_blocked_node(state: AnalyticsState) -> AnalyticsState:
    """Bilingual refusal for guardrail-blocked requests."""
    hi = (state.get("language") or "en") == "hi"
    answer = (
        "यह अनुरोध एनालिटिक्स गार्डरेल द्वारा अवरुद्ध कर दिया गया और किसी भी डोमेन एजेंट को नहीं भेजा गया।"
        if hi
        else "This request was blocked by the analytics guardrail and was not "
        "sent to any domain agent."
    )
    return {"answer": answer, "decision": "blocked"}
