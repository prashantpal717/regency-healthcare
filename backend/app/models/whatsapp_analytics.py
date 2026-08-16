"""Aria-on-WhatsApp analytics & conversation dashboard (Phase 7).

The channel already logs every message (``whatsapp_messages``, Phase 1) and
every identity link (``whatsapp_links``, Phase 2), but it has no notion of a
*conversation*, no AI telemetry, and no derived intelligence. These five
tables add that layer without touching the transport log's write path.

Five tables, one per concern — deliberately the same decomposition
``voice_call.py`` uses for the Aria-Voice Command Centre, so the two channels'
dashboards stay structurally comparable:

    - ``whatsapp_conversations``          — the session spine (≈ ``voice_calls``).
    - ``whatsapp_message_analytics``      — per-turn AI telemetry (≈ the per-turn
      latency columns on ``voice_call_turns``).
    - ``whatsapp_conversation_analytics`` — one derived-intelligence row per
      conversation (≈ ``voice_call_analytics``).
    - ``whatsapp_analytics_events``       — append-only funnel/drop-off events.
    - ``whatsapp_contact_profiles``       — per-``wa_id`` rollup (fully derived).

Why per-turn analytics is its own table, not columns on ``whatsapp_messages``
-----------------------------------------------------------------------------
``whatsapp_messages`` is written **synchronously inside the Meta webhook
request**, before the 200 ack that keeps the subscription alive. The analytics
pipeline writes asynchronously, seconds-to-minutes later. Keeping them in
separate tables means the background writer never contends for a row the hot
ingress path is writing — the webhook's latency profile is completely unaffected
by anything in this module. The one column added to ``whatsapp_messages``
(``conversation_id``) is nullable and back-filled asynchronously for the same
reason.

Conversation boundary (owner decision, 2026-08-15)
--------------------------------------------------
A conversation is **Meta's 24h customer-service window**: consecutive messages
for one ``wa_id`` belong to the same conversation until a gap exceeding
``WHATSAPP_ARIA_SESSION_WINDOW_HOURS`` (24) opens, or the contact sends STOP.
That reuses the existing setting rather than introducing a competing one, and
it means "one conversation" on the dashboard is exactly "one billable Meta
session" — the unit finance and Meta both already reason in.

DPDP Act 2023 (root ``CLAUDE.md`` rule #4)
------------------------------------------
``whatsapp_retention_service`` purges ``whatsapp_messages`` on a retention
clock and serves right-to-erasure. These tables would otherwise become an
un-purgeable shadow copy of exactly that personal data, so they are split by
design:

    - **Derived scores/labels** (sentiment, intent, token counts, latency,
      counters) are not personal data and are retained long-term — the
      dashboard's historical trends survive a purge.
    - **Free text** (``summary``, ``unresolved_query``, ``entities``,
      ``display_name``) is personal data and is nulled on the *same clock* as
      the messages it was derived from.

Both behaviours live in ``whatsapp_retention_service``; the split is what makes
long-range analytics and DPDP minimisation compatible rather than opposed.

Portable types only (``sa.Uuid``, ``sa.JSON``, ``sa.String``, ``sa.Text``,
``sa.Integer``, ``sa.Float``, ``sa.Boolean``) so SQLite (dev/tests) and
Postgres (prod) both work. Enum *values* are validated at the Pydantic-schema
layer; the columns themselves are plain ``String`` so adding a new label never
needs a migration.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import Any, Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    JSON,
    String,
    Text,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin


# ── Enums (stored as VARCHAR; validated in app/schemas/whatsapp_analytics.py) ─


class WhatsAppConversationStatus(str, enum.Enum):
    """Live state of a conversation. ``active`` until the window lapses."""

    active = "active"
    closed = "closed"
    escalated = "escalated"


class WhatsAppConversationEndReason(str, enum.Enum):
    """Why a conversation closed — distinguishes healthy ends from drop-offs."""

    window_expired = "window_expired"   # 24h Meta window lapsed with no reply
    resolved = "resolved"               # bot answered and the contact stopped
    escalated = "escalated"             # handed to a human
    stop_optout = "stop_optout"         # contact sent STOP


class WhatsAppEntryStage(str, enum.Enum):
    """Which claim-chain stage opened the conversation (see routers/whatsapp.py)."""

    aria_faq = "aria_faq"
    booking = "booking"
    noshow = "noshow"
    identity = "identity"
    outbound = "outbound"


class WhatsAppSentiment(str, enum.Enum):
    """``frustrated`` is deliberately separate from ``negative``.

    A contact can be negative about their *health* ("I'm in a lot of pain")
    while perfectly satisfied with the bot. Escalation should key on
    frustration with the service, not on clinical distress — collapsing the two
    would page the front desk for every unwell patient.
    """

    positive = "positive"
    neutral = "neutral"
    negative = "negative"
    frustrated = "frustrated"


class WhatsAppResolution(str, enum.Enum):
    resolved = "resolved"
    escalated = "escalated"
    abandoned = "abandoned"
    unknown = "unknown"


class WhatsAppFallbackReason(str, enum.Enum):
    """Why a turn counted as a fallback (bot could not substantively answer)."""

    no_kb_match = "no_kb_match"
    off_scope = "off_scope"
    unparseable = "unparseable"
    llm_error = "llm_error"


class WhatsAppAnalyticsStatus(str, enum.Enum):
    """Pipeline state. ``pending`` is written first so a conversation is always
    recorded even with every analysis model offline (offline-first)."""

    pending = "pending"
    processing = "processing"
    done = "done"
    failed = "failed"


class WhatsAppAnalyticsEventType(str, enum.Enum):
    """Discrete funnel steps the message log alone cannot express.

    Drop-off analysis needs to know a contact reached "picked a doctor" and
    never reached "confirmed" — a fact no individual message row states.
    """

    conversation_started = "conversation_started"
    booking_started = "booking_started"
    doctor_selected = "doctor_selected"
    session_picked = "session_picked"
    booking_confirmed = "booking_confirmed"
    booking_abandoned = "booking_abandoned"
    fallback_triggered = "fallback_triggered"
    escalation_requested = "escalation_requested"
    optout = "optout"


class WhatsAppLifecycleStage(str, enum.Enum):
    new = "new"
    active = "active"
    dormant = "dormant"
    churned = "churned"


# ── Tables ───────────────────────────────────────────────────────────────────


class WhatsAppConversation(Base, TimestampMixin):
    """One WhatsApp conversation — the spine every analytics row hangs off.

    Grain is Meta's 24h customer-service window (see module docstring), which
    makes the row directly comparable to a Meta-billed conversation.

    ``patient_id`` is nullable on purpose: a contact who has never been resolved
    to a ``Patient`` (or a shared family number before disambiguation) still has
    perfectly valid conversations, and the dashboard must not hide them.
    """

    __tablename__ = "whatsapp_conversations"
    __table_args__ = (
        # The stitcher's hot lookup on every inbound message: "is there an open
        # conversation for this wa_id?" Declared here (not as column index=True)
        # because it is composite.
        Index("ix_whatsapp_conversations_wa_id_last_message_at", "wa_id", "last_message_at"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )

    wa_id: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    patient_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("patients.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )

    status: Mapped[str] = mapped_column(
        String(16), default=WhatsAppConversationStatus.active.value, nullable=False, index=True
    )
    entry_stage: Mapped[Optional[str]] = mapped_column(String(24), nullable=True)
    end_reason: Mapped[Optional[str]] = mapped_column(String(24), nullable=True)

    # ── Timing ───────────────────────────────────────────────────────────
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )
    last_message_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    ended_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    duration_seconds: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # ── Volume ───────────────────────────────────────────────────────────
    message_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    inbound_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    outbound_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # User→bot exchanges (not raw message count) — the engagement-depth metric.
    turn_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    language: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)

    # ── Quality ──────────────────────────────────────────────────────────
    escalated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    escalation_reason: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    fallback_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    resolution: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)

    # ── Cost (rolled up from whatsapp_message_analytics) ─────────────────
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # Integer micro-rupees (₹1 = 1_000_000). Money never goes in a Float —
    # summing thousands of Float costs accumulates representation error.
    cost_micro_inr: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    # Which prompt/graph revision served this conversation. Stamped at write
    # time because it cannot be reconstructed later: without it, "did last
    # week's prompt change help or hurt containment?" is unanswerable forever.
    prompt_version: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)

    analytics: Mapped[Optional[WhatsAppConversationAnalytics]] = relationship(
        "WhatsAppConversationAnalytics",
        back_populates="conversation",
        uselist=False,
        cascade="all, delete-orphan",
        lazy="noload",
    )


class WhatsAppMessageAnalytics(Base, TimestampMixin):
    """Per-message AI telemetry — sentiment, intent, tokens, latency.

    One row per analysed message (``message_id`` unique). Written only by the
    background pipeline, never by the webhook.

    This is observability telemetry over a *channel transport* log, not a
    patient-record mutation, so it is auto-persisted with no HITL gate — the
    same stance ``voice_call_analytics`` documents. Root ``CLAUDE.md`` rule #2
    would apply the moment any of this is written back into a patient record or
    surfaced as a suggested reply; it must not be, without an accept/reject gate.
    """

    __tablename__ = "whatsapp_message_analytics"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    message_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("whatsapp_messages.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )
    conversation_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("whatsapp_conversations.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )

    # ── Sentiment ────────────────────────────────────────────────────────
    sentiment: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    # Normalised −1.0 (negative) … +1.0 (positive).
    sentiment_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    # 0.0 … 1.0 — frustration with the *service*, tracked separately from
    # clinical distress (see WhatsAppSentiment docstring).
    frustration_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # ── Intent / topic ───────────────────────────────────────────────────
    intent: Mapped[Optional[str]] = mapped_column(String(60), nullable=True, index=True)
    intent_confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    topic: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)

    # ── Quality signals ──────────────────────────────────────────────────
    is_fallback: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    fallback_reason: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    escalation_requested: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )

    # ── LLM telemetry ────────────────────────────────────────────────────
    llm_provider: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    llm_model: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    prompt_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    completion_tokens: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    cost_micro_inr: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # Inbound-received → outbound-sent, the number a patient actually feels.
    latency_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # The LLM's share of that latency, for isolating where time goes.
    llm_latency_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # Which Aria graph nodes fired — the "why did it answer that" trace, the
    # WhatsApp analogue of VoiceTurnRole.grounding rows.
    graph_path: Mapped[list[Any]] = mapped_column(
        JSON, server_default="[]", nullable=False
    )

    # Which analyser produced the sentiment/intent above ("rules" | "ollama").
    analyzer: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    processing_status: Mapped[str] = mapped_column(
        String(16), default=WhatsAppAnalyticsStatus.pending.value, nullable=False, index=True
    )
    processed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class WhatsAppConversationAnalytics(Base, TimestampMixin):
    """Derived intelligence for one conversation — the dashboard's read model.

    Created ``pending`` as soon as the conversation exists so it is always
    listed, then upgraded in place by the pipeline (offline-first: the
    rule-based analyser always yields a complete result, so a row never stays
    empty just because Ollama is down).
    """

    __tablename__ = "whatsapp_conversation_analytics"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("whatsapp_conversations.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )

    primary_intent: Mapped[Optional[str]] = mapped_column(String(60), nullable=True, index=True)
    # Ordered intents across the conversation, e.g. ["faq","appointment"].
    intent_path: Mapped[list[Any]] = mapped_column(JSON, server_default="[]", nullable=False)

    overall_sentiment: Mapped[Optional[str]] = mapped_column(String(16), nullable=True, index=True)
    sentiment_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    # Per-turn scores in order — powers the drill-down sparkline and answers
    # "did this conversation get worse?", which a single average hides entirely.
    sentiment_trajectory: Mapped[list[Any]] = mapped_column(
        JSON, server_default="[]", nullable=False
    )

    resolution: Mapped[Optional[str]] = mapped_column(String(16), nullable=True, index=True)

    # ── Free text (DPDP: purged on the message retention clock) ──────────
    summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # The question the bot could not answer — feeds the knowledge-gap queue,
    # the panel that actually makes the bot better week over week.
    unresolved_query: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    entities: Mapped[dict[str, Any]] = mapped_column(JSON, server_default="{}", nullable=False)

    # ["repeat_contact", "distress", "system_failure", "abandoned_booking"]
    topics: Mapped[list[Any]] = mapped_column(JSON, server_default="[]", nullable=False)
    flags: Mapped[list[Any]] = mapped_column(JSON, server_default="[]", nullable=False)

    # Ground truth from the 2-tap CSAT micro-survey (1–5), when the contact
    # answered. Without it, inferred sentiment is unfalsifiable.
    csat_score: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    provider: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    model_used: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)

    processing_status: Mapped[str] = mapped_column(
        String(16), default=WhatsAppAnalyticsStatus.pending.value, nullable=False, index=True
    )
    processed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    conversation: Mapped[WhatsAppConversation] = relationship(
        "WhatsAppConversation", back_populates="analytics"
    )


class WhatsAppAnalyticsEvent(Base):
    """Append-only funnel event — one row per discrete step a contact reached.

    Deliberately append-only and never updated: a funnel is a record of what
    happened, and mutating history would silently rewrite past conversion
    numbers. ``TimestampMixin`` is intentionally omitted — ``occurred_at`` is
    the only time that means anything here.
    """

    __tablename__ = "whatsapp_analytics_events"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    event_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    wa_id: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    conversation_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("whatsapp_conversations.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    # Ordinal position in its funnel, so drop-off is a simple max(step) per
    # conversation rather than a join against a hard-coded step list.
    step: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # Non-PII context only (doctor id, specialty, template name…), never
    # message bodies — this table is not on the free-text purge path.
    event_metadata: Mapped[dict[str, Any]] = mapped_column(
        JSON, server_default="{}", nullable=False
    )
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False, index=True
    )


class WhatsAppContactProfile(Base, TimestampMixin):
    """Per-``wa_id`` rollup — engagement, lifecycle, and aggregate sentiment.

    Entirely derived from the tables above, so it can be dropped and rebuilt at
    any time; it exists because the Overview tab would otherwise aggregate the
    full message history on every page load.

    ``display_name`` is Meta's contact profile name, which the webhook already
    extracts (``routers/whatsapp.py``) and passes downstream but never stored.
    It is personal data, so it is nulled on the free-text purge clock.
    """

    __tablename__ = "whatsapp_contact_profiles"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    wa_id: Mapped[str] = mapped_column(String(24), unique=True, nullable=False, index=True)
    patient_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("patients.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    display_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)

    first_seen_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    last_seen_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )

    conversation_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    message_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    escalation_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    booking_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    negative_conversation_count: Mapped[int] = mapped_column(
        Integer, default=0, nullable=False
    )

    preferred_language: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    avg_sentiment_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    opted_in: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    opted_out_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    lifecycle_stage: Mapped[str] = mapped_column(
        String(24), default=WhatsAppLifecycleStage.new.value, nullable=False, index=True
    )
