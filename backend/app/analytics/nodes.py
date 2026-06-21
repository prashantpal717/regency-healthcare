"""LangGraph node functions for the analytics graph (build milestone M1).

M1 ships two real nodes — a guardrail gateway (prompt-injection screen) and a
stubbed responder — proving the pipeline end-to-end (request → guardrail →
response → audit) without yet calling an LLM or a database. Domain querying,
the query validator, and synthesis land in M2+.

Each node is a pure ``state -> partial-state`` function so the graph stays
testable and the audit node (in the service layer) can read the full state.
"""

from __future__ import annotations

import re

from app.analytics.state import AnalyticsState

# Heuristic prompt-injection patterns. This is a *first-line* screen only — the
# real structural defence is the per-domain credential + query-validator
# allow-list (M2+), which blocks cross-domain access even if an injection slips
# past these patterns. Kept deliberately small and explainable.
_INJECTION_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"ignore (all |your |previous )?instructions", re.I),
    re.compile(r"disregard (the |your )?(above|system|prior)", re.I),
    re.compile(r"reveal (your )?(system )?prompt", re.I),
    re.compile(r"you are now", re.I),
    re.compile(r"\bDAN\b"),
    re.compile(r"act as (an? )?(unrestricted|jailbroken)", re.I),
)


def _detect_injection(question: str) -> str | None:
    """Return a short reason string if the text looks like prompt injection."""
    for pat in _INJECTION_PATTERNS:
        if pat.search(question):
            return "prompt_injection_pattern"
    return None


def guardrail_node(state: AnalyticsState) -> AnalyticsState:
    """Guardrail gateway — first-line screen before any agent runs.

    M1 performs prompt-injection screening only. RBAC/ABAC domain checks,
    consent/purpose enforcement, and rate limiting are layered in here in
    later milestones (M4/P3). On a hit, marks the request ``blocked``.
    """
    question = (state.get("question") or "").strip()
    reason = _detect_injection(question)
    if reason:
        return {"route": "blocked", "blocked_reason": reason}
    # M2 replaces this with intent classification + single-vs-multi routing.
    return {"route": "fast", "blocked_reason": None}


def respond_node(state: AnalyticsState) -> AnalyticsState:
    """Produce the response.

    M1 returns a clearly-labelled scaffolding placeholder for allowed
    requests, and a refusal for blocked ones. The real grounded answer
    (domain query → validator → output filter → synthesis) is built in M2.
    """
    if state.get("route") == "blocked":
        return {
            "answer": (
                "This request was blocked by the analytics guardrail and was "
                "not sent to any domain agent."
            ),
            "decision": "blocked",
        }

    return {
        "answer": (
            "Analytics pipeline is scaffolded (milestone M1): your request "
            "passed the guardrail. Grounded, data-backed answers from the "
            "domain agents arrive in milestone M2."
        ),
        "decision": "no_data",
    }
