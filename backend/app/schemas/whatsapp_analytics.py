"""Pydantic schemas for the WhatsApp Command Centre (Aria-on-WhatsApp Phase 7).

Read-side only — the analytics pipeline writes through ORM models, and nothing
in this module is ever accepted as request input beyond query filters.

PII posture
-----------
``wa_id`` is a patient's phone number. Every conversation payload therefore
carries ``wa_id_masked`` (last-4 only) as the default display value, and the
raw number appears *only* in :class:`WhatsAppConversationDetail`, which the
router serves through an explicitly audited reveal. A list endpoint never
returns a full number, so an accidental screenshot of the conversations table
cannot leak one — the same minimisation the rest of the WhatsApp phases apply
to logs.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class LabeledCount(BaseModel):
    """A single (label, count) pair — the shape every chart series consumes."""

    label: str
    count: int


class LabeledValue(BaseModel):
    """A single (label, float) pair for averages and rates."""

    label: str
    value: float


class WhatsAppKpis(BaseModel):
    """Headline numbers for the Overview tab.

    ``containment_rate`` is the metric hospital leadership actually acts on:
    the share of conversations the bot resolved with no human involvement.
    """

    conversations: int = 0
    messages: int = 0
    active_contacts: int = 0
    daily_active_users: int = 0
    avg_turns_per_conversation: float = 0.0
    avg_session_seconds: float = 0.0
    containment_rate: float = 0.0
    fallback_rate: float = 0.0
    escalation_rate: float = 0.0
    negative_rate: float = 0.0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    # Rupees, derived from the micro-rupee integer store for display only.
    est_cost_inr: float = 0.0
    p50_latency_ms: int = 0
    p95_latency_ms: int = 0


class WhatsAppOverview(BaseModel):
    """Payload for the Overview tab.

    Every number is computed from real ``whatsapp_*`` rows over the requested
    window — no mocked or demo data (Command Centre requirement).
    """

    window_days: int
    kpis: WhatsAppKpis
    today: WhatsAppKpis
    volume_by_day: list[LabeledCount] = Field(default_factory=list)
    peak_hours: list[LabeledCount] = Field(default_factory=list)
    language_distribution: list[LabeledCount] = Field(default_factory=list)
    top_intents: list[LabeledCount] = Field(default_factory=list)
    sentiment_distribution: list[LabeledCount] = Field(default_factory=list)
    resolution_distribution: list[LabeledCount] = Field(default_factory=list)


class WhatsAppConversationSummary(BaseModel):
    """One row in the Conversations table. Never carries a full phone number."""

    id: UUID
    wa_id_masked: str
    patient_id: UUID | None = None
    display_name: str | None = None
    status: str
    entry_stage: str | None = None
    end_reason: str | None = None
    language: str | None = None
    started_at: datetime
    last_message_at: datetime
    duration_seconds: int | None = None
    message_count: int = 0
    turn_count: int = 0
    fallback_count: int = 0
    escalated: bool = False
    resolution: str | None = None
    sentiment: str | None = None
    sentiment_score: float | None = None
    primary_intent: str | None = None
    est_cost_inr: float = 0.0


class WhatsAppConversationList(BaseModel):
    items: list[WhatsAppConversationSummary] = Field(default_factory=list)
    total: int = 0
    page: int = 1
    page_size: int = 25


class WhatsAppMessageOut(BaseModel):
    """One message in the thread view, with its delivery state and telemetry."""

    id: UUID
    seq: int | None = None
    direction: str
    message_type: str
    status: str
    body_text: str | None = None
    template_name: str | None = None
    error_detail: str | None = None
    created_at: datetime
    sent_at: datetime | None = None
    delivered_at: datetime | None = None
    read_at: datetime | None = None
    # Per-turn analytics (absent for messages the pipeline hasn't reached).
    sentiment: str | None = None
    sentiment_score: float | None = None
    intent: str | None = None
    is_fallback: bool = False
    escalation_requested: bool = False
    latency_ms: int | None = None
    llm_latency_ms: int | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0

    model_config = ConfigDict(from_attributes=True)


class WhatsAppConversationDetail(BaseModel):
    """Drill-down payload: the conversation, its thread, and derived analytics.

    This is the only schema exposing an unmasked ``wa_id``, and the router
    writes an ``audit_logs`` row before returning it.
    """

    conversation: WhatsAppConversationSummary
    wa_id: str
    messages: list[WhatsAppMessageOut] = Field(default_factory=list)
    summary: str | None = None
    unresolved_query: str | None = None
    intent_path: list[str] = Field(default_factory=list)
    sentiment_trajectory: list[float] = Field(default_factory=list)
    topics: list[str] = Field(default_factory=list)
    flags: list[str] = Field(default_factory=list)
    csat_score: int | None = None
    analyzer: str | None = None


class SentimentTrendPoint(BaseModel):
    date: str
    positive: int = 0
    neutral: int = 0
    negative: int = 0
    frustrated: int = 0
    avg_score: float = 0.0


class HeatmapCell(BaseModel):
    """One day-of-week × hour bucket for the sentiment/volume heatmap."""

    weekday: int  # 0 = Monday
    hour: int
    count: int = 0
    avg_score: float = 0.0


class WhatsAppSentimentTrends(BaseModel):
    window_days: int
    trend: list[SentimentTrendPoint] = Field(default_factory=list)
    heatmap: list[HeatmapCell] = Field(default_factory=list)
    flagged: list[WhatsAppConversationSummary] = Field(default_factory=list)


class UnansweredQuestion(BaseModel):
    """A question the bot failed to answer, with how often it recurred.

    The knowledge-gap queue this feeds is the loop that actually makes the bot
    better — every other panel only describes what already happened.
    """

    question: str
    occurrences: int
    last_seen_at: datetime
    example_conversation_id: UUID | None = None


class WhatsAppIntentInsights(BaseModel):
    window_days: int
    top_intents: list[LabeledCount] = Field(default_factory=list)
    top_topics: list[LabeledCount] = Field(default_factory=list)
    unanswered: list[UnansweredQuestion] = Field(default_factory=list)


class FunnelStep(BaseModel):
    step: int
    event_type: str
    label: str
    count: int
    # Share of the funnel's entry cohort still present at this step.
    conversion: float = 0.0
    drop_off: float = 0.0


class WhatsAppFunnels(BaseModel):
    window_days: int
    booking_funnel: list[FunnelStep] = Field(default_factory=list)


class WhatsAppHealthAlert(BaseModel):
    level: str  # "warning" | "critical"
    metric: str
    message: str


class TemplatePerformance(BaseModel):
    """Delivery quality per outbound template.

    Meta can pause a template whose quality rating degrades, which is invisible
    from inside the app today — a template silently ceasing to deliver is a real
    operational risk, so read/delivery rates are surfaced per template.
    """

    template_name: str
    sent: int = 0
    delivered: int = 0
    read: int = 0
    failed: int = 0
    delivery_rate: float = 0.0
    read_rate: float = 0.0


class WhatsAppBotHealth(BaseModel):
    window_days: int
    p50_latency_ms: int = 0
    p95_latency_ms: int = 0
    p99_latency_ms: int = 0
    fallback_rate: float = 0.0
    failed_send_rate: float = 0.0
    pending_analytics: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    est_cost_inr: float = 0.0
    cost_by_day: list[LabeledValue] = Field(default_factory=list)
    templates: list[TemplatePerformance] = Field(default_factory=list)
    alerts: list[WhatsAppHealthAlert] = Field(default_factory=list)
