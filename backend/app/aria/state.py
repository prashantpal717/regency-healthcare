"""Shared LangGraph state bag for the Aria conversation flow.

The state object is intentionally flat (TypedDict, not a Pydantic model) so
LangGraph's reducer pattern can merge partial dictionaries returned from each
node without re-validating the entire payload on every hop.

Critical fields
---------------
``consent_given``
    Must be ``True`` before any PII (name / phone) is allowed into the graph.
    The consent + parse_consent nodes are the only places that flip it.

``pii_detected``
    Set by ``classify_intent_node`` when it sees a phone number or a name
    pattern in the user message. Triggers the consent branch when consent
    has not yet been recorded for the session.

``language``
    ISO 639-1 code resolved by ``detect_language_node``. Drives both i18n
    template selection (consent, scope guard, emergency) and the response
    style hint passed into the system prompt.

``retrieved_context``
    The BM25 retrieval payload trimmed to ``MAX_CONTEXT_CHARS = 1200`` so
    the prompt budget stays under the 800-token global cap.

``requires_handoff``
    Surfaced to the frontend so the chat bubble can render a "📞 Call Us"
    CTA. Triggered by off-scope queries and explicit handoff intents.
"""

from __future__ import annotations

import operator
from typing import Annotated, Optional

from typing_extensions import TypedDict

from langchain_core.messages import BaseMessage


class AriaConversationState(TypedDict, total=False):
    """Single state bag flowing through every LangGraph node.

    ``total=False`` so individual nodes can return partial updates without
    declaring every field — LangGraph merges them via the reducer below.
    """

    # ── Conversation core ─────────────────────────────────────────────────
    # ``operator.add`` so message lists accumulate across turns instead of
    # being replaced by each node that touches them.
    messages: Annotated[list[BaseMessage], operator.add]
    session_id: str

    # ── Classification + routing ──────────────────────────────────────────
    language: str            # "en" | "hi" | "ta" | "te" | "bn" | "mr"
    # When True, ``detect_language_node`` trusts ``language`` as-is instead of
    # re-detecting — the WhatsApp channel sets this to persist one language for
    # the whole conversation.
    language_locked: bool
    # Delivery channel ("web" | "whatsapp" | "voice"). Drives channel-specific
    # response formatting in ``generate_response_node``.
    channel: str
    intent: str              # one of INTENT_LABELS
    pii_detected: bool

    # ── DPDP consent gate ─────────────────────────────────────────────────
    consent_given: bool
    customer_name: Optional[str]
    customer_phone: Optional[str]

    # ── RAG + response ────────────────────────────────────────────────────
    retrieved_context: str
    # Sanitised structured-data lookup (e.g. live doctor directory) that
    # augments the BM25 KB context. Pre-computed before graph invocation
    # by ``aria_service.run_chat`` so the sync graph never touches the DB.
    doctor_results: str
    response: str
    requires_handoff: bool


# All possible intent labels — kept as a module constant so the prompt
# (prompts.INTENT_PROMPT) and the router (graph.route_after_intent) reference
# a single source of truth and never drift.
INTENT_LABELS: list[str] = [
    "greeting",
    "regency_info",
    "appointment",
    "emergency",
    "lab_report",
    "billing",
    "consent_response",
    "off_scope",
]


# Hard cap on retrieved-context character length passed into the LLM prompt.
# Empirically this is roughly ~400 tokens, leaving ~400 for system + history.
MAX_CONTEXT_CHARS: int = 1200
