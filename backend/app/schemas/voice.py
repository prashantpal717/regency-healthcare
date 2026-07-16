"""Pydantic transport contracts for the Aria-Voice Command Centre.

Two audiences:
    1. **Ingest** (``*In`` models) — what the Aria-Voice sidecar POSTs to the
       internal ``/api/voice/calls/*`` + ``/api/voice/health/*`` endpoints. The
       sidecar may send a raw caller number on call start; it is masked +
       salted-hashed server-side and the raw value is never persisted (DPDP).
    2. **Read** (``*Out`` / overview models) — what the dashboard reads back.
       Read models set ``from_attributes=True`` so they serialise ORM rows
       directly; enum-typed columns are stored as plain strings, so output
       fields are plain ``str``.
"""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.voice_call import (
    VoiceCallOutcome,
    VoiceCallStatus,
    VoiceGroundingSource,
    VoiceTurnRole,
)


# ── Ingest (sidecar → portal) ────────────────────────────────────────────────


class VoiceCallStartIn(BaseModel):
    """Body for ``POST /api/voice/calls/start`` — a call leg has begun.

    ``caller_number`` is optional and raw; it is masked + hashed server-side
    and discarded. Pass ``consent_captured=True`` only once the caller has
    actually consented to recording/processing.
    """

    call_sid: str = Field(min_length=1, max_length=64)
    stream_sid: str | None = Field(default=None, max_length=64)
    exotel_account_sid: str | None = Field(default=None, max_length=64)
    caller_number: str | None = Field(default=None, max_length=24)
    direction: str = Field(default="inbound", max_length=12)
    language: str | None = Field(default=None, max_length=16)
    consent_captured: bool = False
    started_at: datetime | None = None

    model_config = ConfigDict(str_strip_whitespace=True)


class VoiceTurnIn(BaseModel):
    """Body for ``POST /api/voice/calls/{call_sid}/turn`` — one transcript turn.

    ``seq`` is optional; when omitted the server assigns the next sequence
    number for the call. Latency fields are best-effort and may be absent.
    """

    role: VoiceTurnRole
    text: str = Field(min_length=1)
    seq: int | None = Field(default=None, ge=1)
    language: str | None = Field(default=None, max_length=16)
    stt_confidence: float | None = None
    llm_ttft_ms: int | None = Field(default=None, ge=0)
    tts_ttfb_ms: int | None = Field(default=None, ge=0)
    grounding_source: VoiceGroundingSource | None = None

    model_config = ConfigDict(str_strip_whitespace=True)


class VoiceCallEndIn(BaseModel):
    """Body for ``POST /api/voice/calls/{call_sid}/end`` — the call has ended."""

    status: VoiceCallStatus = VoiceCallStatus.completed
    outcome: VoiceCallOutcome | None = None
    duration_seconds: int | None = Field(default=None, ge=0)
    ended_at: datetime | None = None
    escalated: bool = False
    escalation_reason: str | None = Field(default=None, max_length=120)
    department: str | None = Field(default=None, max_length=64)
    hospital: str | None = Field(default=None, max_length=64)

    model_config = ConfigDict(str_strip_whitespace=True)


class VoiceAgentHealthIn(BaseModel):
    """Body for ``POST /api/voice/health/heartbeat`` — an agent health snapshot."""

    sarvam_stt_latency_ms: int | None = Field(default=None, ge=0)
    sarvam_llm_ttft_ms: int | None = Field(default=None, ge=0)
    sarvam_tts_ttfb_ms: int | None = Field(default=None, ge=0)
    sarvam_error_rate: float | None = Field(default=None, ge=0, le=1)
    sarvam_status: str | None = Field(default=None, max_length=16)
    exotel_webhook_ok: bool | None = None
    active_calls: int | None = Field(default=None, ge=0)
    uptime_seconds: int | None = Field(default=None, ge=0)
    rss_mb: float | None = Field(default=None, ge=0)
    tunnel_url: str | None = Field(default=None, max_length=200)
    source: str = Field(default="voicebot", max_length=20)


class IngestAck(BaseModel):
    """Standard ack for ingest writes."""

    ok: bool = True
    id: UUID
    call_sid: str | None = None


class VoiceOpdBookIn(BaseModel):
    """Body for ``POST /api/voice/booking/opd`` — issue an OPD queue token.

    Internal sidecar hop (shared-secret). Mirrors the WhatsApp booking flow's
    trust model: the caller's own phone number is the identity (they are
    calling from it), so no OTP step — the patient row is found-or-created by
    phone exactly like ``whatsapp_booking_service._book_opd_token``. The
    caller's spoken "हाँ" at the sidecar's confirm step is the HITL/consent
    gate before this endpoint is hit.
    """

    session_id: UUID
    patient_name: str = Field(min_length=2, max_length=120)
    patient_phone: str = Field(min_length=10, max_length=15)
    chief_complaint: str = Field(default="Aria voice booking", min_length=2, max_length=500)
    # Family-member booking: a Patient id from this phone's roster (as
    # returned by /api/voice/patient-lookup ``members``). Ownership is
    # re-verified server-side before booking; None keeps the guest
    # find-or-create-by-phone behaviour.
    patient_id: UUID | None = None

    model_config = ConfigDict(str_strip_whitespace=True)


class VoiceAppointmentOut(BaseModel):
    """One upcoming appointment, projected for speech (no clinical fields)."""

    id: UUID
    type: str
    status: str
    doctor_id: UUID | None = None
    doctor_name: str
    patient_name: str | None = None
    date: str | None = None          # YYYY-MM-DD
    time: str | None = None          # HH:MM (tele slots; None for OPD tokens)
    token_number: int | None = None  # OPD queue token (None for tele)


class VoiceAppointmentsOut(BaseModel):
    appointments: list[VoiceAppointmentOut] = Field(default_factory=list)


class VoiceCancelIn(BaseModel):
    """Body for ``POST /api/voice/appointments/{id}/cancel`` — the caller's
    phone must own the appointment (verified server-side)."""

    phone: str = Field(min_length=10, max_length=15)

    model_config = ConfigDict(str_strip_whitespace=True)


class VoiceMemberOut(BaseModel):
    """One bookable family member on the caller's number (roster entry)."""

    id: UUID
    name: str


class VoicePatientLookupOut(BaseModel):
    """Registered-caller check for the voice booking flow.

    Deliberately PII-minimal: the sidecar only needs to know whether the
    caller's number belongs to a registered patient, what to call them
    (first name), and — for family accounts — which members an appointment
    can be booked for (``members``, main account holder first, so the agent
    can ask "whom is this booking for?"). Nothing else about the patients
    ever crosses this boundary.
    """

    registered: bool = False
    first_name: str | None = None
    members: list[VoiceMemberOut] = Field(default_factory=list)


# ── Read (portal → dashboard) ────────────────────────────────────────────────


class VoiceTurnOut(BaseModel):
    seq: int
    role: str
    text: str
    language: str | None = None
    stt_confidence: float | None = None
    llm_ttft_ms: int | None = None
    tts_ttfb_ms: int | None = None
    grounding_source: str | None = None
    at: datetime

    model_config = ConfigDict(from_attributes=True)


class VoiceCallAnalyticsOut(BaseModel):
    intent: str | None = None
    intent_confidence: float | None = None
    sentiment: str | None = None
    sentiment_score: float | None = None
    resolution: str | None = None
    entities: dict = Field(default_factory=dict)
    flags: list = Field(default_factory=list)
    summary: str | None = None
    unresolved_query: str | None = None
    provider: str | None = None
    model_used: str | None = None
    processing_status: str
    processed_at: datetime | None = None

    model_config = ConfigDict(from_attributes=True)


class VoiceCallSummary(BaseModel):
    """Row shape for the call-history table."""

    id: UUID
    call_sid: str
    caller_msisdn_masked: str | None = None
    language: str | None = None
    status: str
    outcome: str | None = None
    department: str | None = None
    hospital: str | None = None
    turn_count: int
    escalated: bool
    started_at: datetime
    ended_at: datetime | None = None
    duration_seconds: int | None = None

    model_config = ConfigDict(from_attributes=True)


class VoiceCallDetail(VoiceCallSummary):
    """Per-call drill-down: summary + transcript + post-call analytics."""

    consent_captured: bool = False
    consent_policy_version: str | None = None
    escalation_reason: str | None = None
    turns: list[VoiceTurnOut] = Field(default_factory=list)
    analytics: VoiceCallAnalyticsOut | None = None


class VoiceCallListOut(BaseModel):
    items: list[VoiceCallSummary]
    total: int
    page: int
    page_size: int


class LabeledCount(BaseModel):
    """Generic ``{label, value}`` series point for the dashboard charts."""

    label: str
    value: float


class VoiceKpis(BaseModel):
    total_calls: int = 0
    resolved: int = 0
    escalated: int = 0
    dropped: int = 0
    resolution_rate: float = 0.0       # resolved / total
    escalation_rate: float = 0.0
    avg_handle_time_seconds: float = 0.0
    active_calls: int = 0


class VoiceAnalyticsOverview(BaseModel):
    """Payload for the Analytics Overview tab.

    Every number is computed from real ``voice_*`` rows over the requested
    window — no mocked/demo data (Command Centre requirement).
    """

    window_days: int
    kpis: VoiceKpis
    today: VoiceKpis
    volume_by_day: list[LabeledCount] = Field(default_factory=list)
    peak_hours: list[LabeledCount] = Field(default_factory=list)
    language_distribution: list[LabeledCount] = Field(default_factory=list)
    top_intents: list[LabeledCount] = Field(default_factory=list)
    sentiment_distribution: list[LabeledCount] = Field(default_factory=list)


class VoiceHealthAlert(BaseModel):
    level: str          # "warning" | "critical"
    metric: str
    message: str


class VoiceAgentHealthOut(BaseModel):
    ts: datetime | None = None
    sarvam_llm_ttft_ms: int | None = None
    sarvam_stt_latency_ms: int | None = None
    sarvam_tts_ttfb_ms: int | None = None
    sarvam_error_rate: float | None = None
    sarvam_status: str | None = None
    exotel_webhook_ok: bool | None = None
    active_calls: int | None = None
    uptime_seconds: int | None = None
    rss_mb: float | None = None
    tunnel_url: str | None = None

    model_config = ConfigDict(from_attributes=True)


class VoiceHealthOut(BaseModel):
    """Current agent health plus derived alerts for the Health Monitor."""

    status: str                         # "ok" | "degraded" | "down" | "unknown"
    latest: VoiceAgentHealthOut | None = None
    alerts: list[VoiceHealthAlert] = Field(default_factory=list)
