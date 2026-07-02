"""Voice-call records for the Aria-Voice telephony agent (Command Centre).

These tables are the persistence layer the standalone voicebot never had.
The Aria-Voice sidecar (Pipecat + Exotel + Sarvam, see ``voice/`` at the repo
root) reports each call's lifecycle here over HTTP; the Command Centre
dashboard and the post-call analytics pipeline read from them.

Four tables, one per concern:
    - ``voice_calls``           — one row per inbound call leg (the spine).
    - ``voice_call_turns``      — the running transcript + per-turn latency.
    - ``voice_call_analytics``  — one post-call intelligence row per call.
    - ``voice_agent_health``    — periodic agent/infra health snapshots.

DPDP Act 2023 notes (root ``CLAUDE.md`` rule #4):
    The raw caller MSISDN is NEVER stored. ``caller_msisdn_masked`` keeps only
    a display-safe masked form (e.g. ``+9198XXXXXX10``) and ``caller_hash`` is
    a salted SHA-256 of the full number — enough to detect a repeat caller
    without retaining the identifier itself. Consent to record/process the
    call is captured with a timestamp + policy version on the call row, the
    same shape the patient-consent flow uses.

Naming:
    The portal already ships a web chatbot called "Aria" (``app/aria/``,
    OpenAI-backed). This telephony agent is the *separate* Sarvam-only phone
    bot — referred to as **Aria-Voice** in code/UI to avoid the collision.

Portable types only (``sa.Uuid``, ``sa.JSON``, ``sa.String``, ``sa.Text``,
``sa.Integer``, ``sa.Float``, ``sa.Boolean``) so the same models work on
SQLite (dev/tests) and Postgres (prod). Enum *values* are validated at the
Pydantic-schema layer; the columns themselves are plain ``String`` so adding
a new status never needs a migration.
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
    Integer,
    JSON,
    String,
    Text,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin


# ── Enums (stored as VARCHAR; values validated in app/schemas/voice.py) ──────


class VoiceCallStatus(str, enum.Enum):
    """Live state of a call leg. ``active`` until the call ends."""

    active = "active"
    completed = "completed"
    dropped = "dropped"        # caller hung up / line lost mid-conversation
    failed = "failed"          # pipeline/STT/LLM/TTS error ended the call
    escalated = "escalated"    # handed to a human (flag + callback in MVP)


class VoiceCallOutcome(str, enum.Enum):
    """Business outcome, set at call end (and confirmed by analytics)."""

    resolved = "resolved"
    escalated = "escalated"
    dropped = "dropped"
    failed = "failed"
    unknown = "unknown"


class VoiceTurnRole(str, enum.Enum):
    """Author of a transcript turn.

    ``grounding`` rows record the KB/doctor-search facts injected before an
    LLM call, so the dashboard can show *why* the agent answered as it did.
    """

    caller = "caller"
    agent = "agent"
    grounding = "grounding"
    system = "system"


class VoiceGroundingSource(str, enum.Enum):
    """Where a turn's grounding came from (Aria-Voice ``knowledge.py``)."""

    kb = "kb"
    doctor_search = "doctor_search"
    both = "both"
    none = "none"


class VoiceSentiment(str, enum.Enum):
    positive = "positive"
    neutral = "neutral"
    negative = "negative"


class VoiceResolution(str, enum.Enum):
    resolved = "resolved"
    escalated = "escalated"
    dropped = "dropped"
    failed = "failed"


class VoiceAnalyticsStatus(str, enum.Enum):
    """Post-call pipeline state. ``pending`` is written at call end so a call
    is always recorded even if every analysis model is offline (offline-first).
    """

    pending = "pending"
    processing = "processing"
    done = "done"
    failed = "failed"


# ── Tables ───────────────────────────────────────────────────────────────────


class VoiceCall(Base, TimestampMixin):
    """One inbound Aria-Voice call leg — the spine every other row hangs off.

    Lifecycle:
        active → completed | dropped | failed | escalated

    Identity:
        ``call_sid`` is Exotel's call identifier and is unique — the ingest
        endpoints are idempotent on it so a retried webhook never double-inserts.

    DPDP:
        No raw caller number is stored (see module docstring). Consent fields
        mirror the patient-consent shape: a grant is a (flag, policy_version,
        timestamp) triple.
    """

    __tablename__ = "voice_calls"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )

    # ── Telephony identity ───────────────────────────────────────────────
    call_sid: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    stream_sid: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    exotel_account_sid: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    # ── Caller (DPDP-minimised) ──────────────────────────────────────────
    # Masked display form only; never the raw MSISDN.
    caller_msisdn_masked: Mapped[Optional[str]] = mapped_column(String(24), nullable=True)
    # Salted SHA-256 of the full number — repeat-caller detection without PII.
    caller_hash: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    direction: Mapped[str] = mapped_column(String(12), default="inbound", nullable=False)
    # Detected conversation language (hi / en / hinglish); set from turns.
    language: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)

    status: Mapped[str] = mapped_column(
        String(16), default=VoiceCallStatus.active.value, nullable=False
    )
    outcome: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    department: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    hospital: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    turn_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    escalated: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    escalation_reason: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)

    # ── Consent (DPDP Act 2023) ──────────────────────────────────────────
    consent_captured: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    consent_policy_version: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    consent_captured_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # ── Timing ───────────────────────────────────────────────────────────
    started_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    ended_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    duration_seconds: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    turns: Mapped[list[VoiceCallTurn]] = relationship(
        "VoiceCallTurn",
        back_populates="call",
        cascade="all, delete-orphan",
        order_by="VoiceCallTurn.seq",
        lazy="noload",
    )
    analytics: Mapped[Optional[VoiceCallAnalytics]] = relationship(
        "VoiceCallAnalytics",
        back_populates="call",
        uselist=False,
        cascade="all, delete-orphan",
        lazy="noload",
    )


class VoiceCallTurn(Base):
    """One transcript turn plus the per-turn latency metrics.

    Latency columns (``llm_ttft_ms``/``tts_ttfb_ms``) feed the Agent Health
    Monitor — the voicebot's known bottleneck is Sarvam LLM time-to-first-token,
    so it is recorded per turn rather than only aggregated.
    """

    __tablename__ = "voice_call_turns"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    call_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("voice_calls.id", ondelete="CASCADE"),
        nullable=False,
    )
    # Monotonic per-call ordering (1-based). Unique per (call_id, seq).
    seq: Mapped[int] = mapped_column(Integer, nullable=False)
    role: Mapped[str] = mapped_column(String(16), nullable=False)
    text: Mapped[str] = mapped_column(Text, nullable=False)
    language: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)

    stt_confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    llm_ttft_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    tts_ttfb_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    grounding_source: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)

    at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    call: Mapped[VoiceCall] = relationship("VoiceCall", back_populates="turns")


class VoiceCallAnalytics(Base, TimestampMixin):
    """Post-call intelligence — one row per call (Phase 3 pipeline fills it).

    Created at call end with ``processing_status='pending'`` so the call is
    recorded immediately; the offline-first pipeline updates it once analysis
    completes. This is observability telemetry over a *call* transcript, not a
    patient-record mutation, so it is auto-persisted (no HITL gate). It must
    never be written back into a patient record without an HITL accept/reject.
    """

    __tablename__ = "voice_call_analytics"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    call_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("voice_calls.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
    )

    intent: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    intent_confidence: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    sentiment: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    # Normalised −1.0 (negative) … +1.0 (positive).
    sentiment_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    resolution: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)

    # {name, date, department, specialty, city, query_type, appointment...}
    entities: Mapped[dict[str, Any]] = mapped_column(JSON, server_default="{}", nullable=False)
    # ["distress", "repeat_caller", "system_failure", "out_of_scope"]
    flags: Mapped[list[Any]] = mapped_column(JSON, server_default="[]", nullable=False)

    summary: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    unresolved_query: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    provider: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    model_used: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)

    processing_status: Mapped[str] = mapped_column(
        String(16), default=VoiceAnalyticsStatus.pending.value, nullable=False
    )
    processed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    call: Mapped[VoiceCall] = relationship("VoiceCall", back_populates="analytics")


class VoiceAgentHealth(Base):
    """Periodic health/latency snapshot reported by the Aria-Voice sidecar.

    Append-only time-series powering the Agent Health Monitor: Sarvam latency
    + error rate, Exotel webhook reachability, and local-process telemetry
    (uptime, RSS, active calls, current tunnel URL).
    """

    __tablename__ = "voice_agent_health"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    ts: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    sarvam_stt_latency_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    sarvam_llm_ttft_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    sarvam_tts_ttfb_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    sarvam_error_rate: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    sarvam_status: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)

    exotel_webhook_ok: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)

    active_calls: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    uptime_seconds: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    rss_mb: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    tunnel_url: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    # Which process emitted the snapshot ("voicebot" | "portal").
    source: Mapped[str] = mapped_column(String(20), default="voicebot", nullable=False)
