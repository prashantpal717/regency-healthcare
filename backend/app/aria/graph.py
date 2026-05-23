"""LangGraph wiring for the Aria conversation flow.

Flow
----
::

    Entry → detect_language → classify_intent
                                   │
              ┌────────────────────┼────────────────────┐
              ▼                    ▼                     ▼
         emergency_node       off_scope?            requires_consent?
              │               scope_guard            consent_node
              │                    │                     │
              │                   END              parse_consent
              │                                          │
              │                                 ┌────────┴────────┐
              │                              consented?       refused?
              │                                 │              scope_guard
              │                                 ▼
              └──────────────► retrieve_context
                                    │
                             generate_response
                                    │
                                   END

The compiled graph is cached at module level — building a ``StateGraph`` is
non-trivial (validates the schema, builds the routing tables) and would
otherwise run on every chat request.
"""

from __future__ import annotations

from functools import lru_cache

from langgraph.graph import END, StateGraph

from app.aria import nodes
from app.aria.state import AriaConversationState


# ── Edge router predicates ────────────────────────────────────────────────


def _route_after_intent(state: AriaConversationState) -> str:
    """Pick the next node based on intent + consent + PII + pre-fetched data.

    Priority order:
      1. Emergency — always wins, never asks for consent first.
      2. Pre-fetched doctor results override "off_scope" — the structured
         lookup already proved the query is on-scope (a Regency specialty +
         city were detected and matched live DB rows), so the LLM
         classifier's "off_scope" guess is overruled.
      3. Off-scope — bounced to the scope guard.
      4. Direct yes/no reply to a previous consent prompt — parse it.
      5. Appointment / billing with unconsented PII — ask for consent.
      6. Default — retrieve context and generate.
    """
    intent = state.get("intent", "off_scope")
    consent_given = state.get("consent_given", False)
    pii = state.get("pii_detected", False)
    has_doctor_results = bool(state.get("doctor_results", "").strip())

    if intent == "emergency":
        return "emergency"
    # Safety override: never short-circuit a query that produced real
    # doctor rows. The pre-graph doctor_lookup already confirmed on-scope.
    if intent == "off_scope" and not has_doctor_results:
        return "scope_guard"
    if intent == "consent_response":
        return "parse_consent"
    # PII gate — only block appointment/billing flows. Other intents
    # (regency_info, lab_report, greeting) never need PII.
    if intent in ("appointment", "billing") and not consent_given and pii:
        return "consent"
    return "retrieve"


def _route_after_consent(state: AriaConversationState) -> str:
    """After the user replies to a consent prompt, branch on the answer."""
    if state.get("consent_given"):
        return "retrieve"
    return "scope_guard"


# ── Graph builder ─────────────────────────────────────────────────────────


def _build() -> "object":
    """Construct and compile the StateGraph. Called only via the cached singleton."""
    g: StateGraph = StateGraph(AriaConversationState)

    # Nodes — names mirror the function names so the trace is self-documenting.
    g.add_node("detect_language",   nodes.detect_language_node)
    g.add_node("classify_intent",   nodes.classify_intent_node)
    g.add_node("emergency",         nodes.emergency_node)
    g.add_node("scope_guard",       nodes.scope_guard_node)
    g.add_node("consent",           nodes.consent_node)
    g.add_node("parse_consent",     nodes.parse_consent_node)
    g.add_node("retrieve",          nodes.retrieve_context_node)
    g.add_node("generate",          nodes.generate_response_node)

    # Linear preamble — always detect language, then classify intent.
    g.set_entry_point("detect_language")
    g.add_edge("detect_language", "classify_intent")

    # Conditional routing post-classification.
    g.add_conditional_edges(
        "classify_intent",
        _route_after_intent,
        {
            "emergency":     "emergency",
            "scope_guard":   "scope_guard",
            "consent":       "consent",
            "parse_consent": "parse_consent",
            "retrieve":      "retrieve",
        },
    )

    # Terminal branches.
    g.add_edge("emergency",   END)
    g.add_edge("scope_guard", END)
    g.add_edge("consent",     END)  # consent prompt is the response itself

    # Consent reply → either proceed to RAG or bounce.
    g.add_conditional_edges(
        "parse_consent",
        _route_after_consent,
        {"retrieve": "retrieve", "scope_guard": "scope_guard"},
    )

    # Main RAG path.
    g.add_edge("retrieve", "generate")
    g.add_edge("generate", END)

    return g.compile()


@lru_cache(maxsize=1)
def build_aria_graph():
    """Return the compiled Aria graph (module-level singleton)."""
    return _build()
