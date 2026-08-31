"""Business logic for the Aria-Voice Command Centre.

Owns everything the ``/api/voice`` router delegates to:
    - ingest writes from the voicebot sidecar (call start / turn / end / health),
    - DPDP-safe caller-number handling (mask + salted hash, never raw),
    - live fan-out to the dashboard over the in-process SSE broker, and
    - read-side aggregates for the history table, analytics overview, and the
      agent-health monitor.

Vendor-agnostic by the services convention: no FastAPI imports here. Callers
in the router translate ``LookupError`` → 404 etc. Live updates are published
on a single broker channel (:data:`LIVE_CHANNEL`); only PII-safe fields (masked
caller, language, status) ever go onto the wire.
"""

from __future__ import annotations

import hashlib
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from uuid import UUID

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.config import settings
from app.models.voice_call import (
    VoiceAgentHealth,
    VoiceAnalyticsStatus,
    VoiceCall,
    VoiceCallAnalytics,
    VoiceCallOutcome,
    VoiceCallStatus,
    VoiceCallTurn,
)
from app.services import queue_events

log = structlog.get_logger()

#: Single SSE broker channel the Live Call Monitor subscribes to. The voicebot
#: never has more than a handful of concurrent calls locally, so one shared
#: channel (rather than per-call) keeps the dashboard's EventSource simple.
LIVE_CHANNEL = "voice:live"

#: Agent-health alert thresholds (LLM TTFT is the known bottleneck — ~3.9s
#: measured on the old Sarvam brain; <1.2s is the target, so warn early and
#: hard. The brain is OpenAI since 2026-07-05; the column keeps its legacy
#: ``sarvam_`` prefix, the alert text does not.)
_LLM_TTFT_WARN_MS = 1500
_LLM_TTFT_CRIT_MS = 3000
_ERROR_RATE_WARN = 0.05
_ERROR_RATE_CRIT = 0.20
#: A health snapshot older than this means the agent is probably not running.
_HEALTH_STALE_SECONDS = 120


# ── DPDP-safe caller handling ────────────────────────────────────────────────


def _mask_msisdn(raw: Optional[str]) -> Optional[str]:
    """Return a display-safe masked number, keeping only the head and last 2.

    ``+919812345610`` → ``+9198XXXXXX10``. Short/empty inputs are fully masked.
    The raw value is never stored — only this masked form (DPDP minimisation).
    """
    if not raw:
        return None
    digits = raw.strip()
    if len(digits) <= 6:
        return "X" * len(digits)
    head, tail = digits[:4], digits[-2:]
    return f"{head}{'X' * (len(digits) - 6)}{tail}"


def _hash_msisdn(raw: Optional[str]) -> Optional[str]:
    """Salted SHA-256 of the full number for repeat-caller detection only.

    Salted with ``settings.VOICE_CALLER_HASH_SALT`` so the digest is not
    reversible via a rainbow table of Indian mobile numbers.
    """
    if not raw:
        return None
    salted = f"{settings.VOICE_CALLER_HASH_SALT}:{raw.strip()}"
    return hashlib.sha256(salted.encode("utf-8")).hexdigest()


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: Optional[datetime]) -> Optional[datetime]:
    """Normalise a DB datetime to timezone-aware UTC for safe comparison.

    SQLite (dev/tests) returns ``DateTime(timezone=True)`` columns as *naive*
    while Postgres (prod) returns them tz-aware. Stored values are UTC in both,
    so a naive value is simply stamped UTC — this keeps ``started_at``/``ts``
    arithmetic identical across backends.
    """
    if dt is None:
        return None
    return dt if dt.tzinfo is not None else dt.replace(tzinfo=timezone.utc)


def _live_call_payload(call: VoiceCall) -> dict[str, Any]:
    """PII-safe projection of a call for the live wire / dashboard list."""
    return {
        "id": str(call.id),
        "call_sid": call.call_sid,
        "caller_msisdn_masked": call.caller_msisdn_masked,
        "language": call.language,
        "status": call.status,
        "department": call.department,
        "turn_count": call.turn_count,
        "escalated": call.escalated,
        "started_at": call.started_at.isoformat() if call.started_at else None,
    }


# ── Ingest (sidecar → portal) ────────────────────────────────────────────────


async def record_call_start(db: AsyncSession, payload: Any) -> VoiceCall:
    """Create (or return) the call row for ``call_sid``. Idempotent.

    A retried Exotel/voicebot webhook with the same ``call_sid`` must not
    create a duplicate, so an existing row is returned unchanged. Publishes a
    ``call_started`` event to the live channel for the Command Centre.
    """
    existing = (
        await db.execute(select(VoiceCall).where(VoiceCall.call_sid == payload.call_sid))
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    consent_at = _now() if payload.consent_captured else None
    call = VoiceCall(
        call_sid=payload.call_sid,
        stream_sid=payload.stream_sid,
        exotel_account_sid=payload.exotel_account_sid,
        caller_msisdn_masked=_mask_msisdn(payload.caller_number),
        caller_hash=_hash_msisdn(payload.caller_number),
        direction=payload.direction or "inbound",
        language=payload.language,
        status=VoiceCallStatus.active.value,
        started_at=payload.started_at or _now(),
        consent_captured=bool(payload.consent_captured),
        consent_policy_version=(
            settings.VOICE_CONSENT_POLICY_VERSION if payload.consent_captured else None
        ),
        consent_captured_at=consent_at,
    )
    db.add(call)
    await db.commit()
    await db.refresh(call)

    log.info("voice_call_started", call_sid=call.call_sid, language=call.language)
    await queue_events.publish(
        LIVE_CHANNEL, {"type": "call_started", "call": _live_call_payload(call)}
    )
    return call


async def _load_call(db: AsyncSession, call_sid: str) -> VoiceCall:
    call = (
        await db.execute(select(VoiceCall).where(VoiceCall.call_sid == call_sid))
    ).scalar_one_or_none()
    if call is None:
        raise LookupError(f"Unknown call_sid: {call_sid}")
    return call


async def record_turn(db: AsyncSession, call_sid: str, payload: Any) -> VoiceCallTurn:
    """Append one transcript turn and bump the call's turn counter.

    ``turn_count`` doubles as the monotonic sequence source: a turn with no
    explicit ``seq`` is assigned ``turn_count + 1``. The detected language of a
    caller turn back-fills the call's language when not yet set. Publishes a
    ``turn`` event (text included — the live transcript needs it; the stream is
    role-gated to the Command Centre).
    """
    call = await _load_call(db, call_sid)

    seq = payload.seq if payload.seq is not None else call.turn_count + 1
    role_value = payload.role.value if hasattr(payload.role, "value") else str(payload.role)
    grounding = payload.grounding_source
    grounding_value = grounding.value if hasattr(grounding, "value") else grounding

    turn = VoiceCallTurn(
        call_id=call.id,
        seq=seq,
        role=role_value,
        text=payload.text,
        language=payload.language,
        stt_confidence=payload.stt_confidence,
        llm_ttft_ms=payload.llm_ttft_ms,
        tts_ttfb_ms=payload.tts_ttfb_ms,
        grounding_source=grounding_value,
    )
    db.add(turn)
    call.turn_count = seq
    if payload.language and not call.language:
        call.language = payload.language
    await db.commit()
    await db.refresh(turn)

    await queue_events.publish(
        LIVE_CHANNEL,
        {
            "type": "turn",
            "call_sid": call_sid,
            "turn": {
                "seq": turn.seq,
                "role": turn.role,
                "text": turn.text,
                "language": turn.language,
                "grounding_source": turn.grounding_source,
                "llm_ttft_ms": turn.llm_ttft_ms,
                "at": turn.at.isoformat() if turn.at else None,
            },
        },
    )
    return turn


async def record_call_end(db: AsyncSession, call_sid: str, payload: Any) -> VoiceCall:
    """Close the call, derive duration if absent, and queue post-call analysis.

    Writes a ``voice_call_analytics`` row with ``processing_status='pending'``
    so the call is fully recorded even if the Phase-3 analysis pipeline is
    offline (offline-first). Publishes ``call_ended`` to the live channel.
    """
    call = await _load_call(db, call_sid)

    status_value = payload.status.value if hasattr(payload.status, "value") else str(payload.status)
    call.status = status_value
    call.ended_at = payload.ended_at or _now()
    if payload.duration_seconds is not None:
        call.duration_seconds = payload.duration_seconds
    elif call.started_at and call.ended_at:
        call.duration_seconds = max(0, int((call.ended_at - call.started_at).total_seconds()))
    if payload.escalated:
        call.escalated = True
        call.escalation_reason = payload.escalation_reason
    if payload.department:
        call.department = payload.department
    if payload.hospital:
        call.hospital = payload.hospital

    # Outcome: explicit wins; else derive a sensible default from the status.
    if payload.outcome is not None:
        call.outcome = (
            payload.outcome.value if hasattr(payload.outcome, "value") else str(payload.outcome)
        )
    else:
        call.outcome = _default_outcome(status_value, call.escalated)

    # Seed the pending analytics row (one per call) if not already present.
    existing_analytics = (
        await db.execute(
            select(VoiceCallAnalytics).where(VoiceCallAnalytics.call_id == call.id)
        )
    ).scalar_one_or_none()
    if existing_analytics is None:
        db.add(
            VoiceCallAnalytics(
                call_id=call.id,
                processing_status=VoiceAnalyticsStatus.pending.value,
            )
        )

    await db.commit()
    await db.refresh(call)

    log.info(
        "voice_call_ended",
        call_sid=call.call_sid,
        status=call.status,
        outcome=call.outcome,
        duration_seconds=call.duration_seconds,
    )
    await queue_events.publish(
        LIVE_CHANNEL,
        {
            "type": "call_ended",
            "call_sid": call.call_sid,
            "status": call.status,
            "outcome": call.outcome,
            "duration_seconds": call.duration_seconds,
        },
    )
    # Phase 3 — kick off immediate, fire-and-forget post-call analysis for a
    # near-real-time dashboard update. Runs in its own session; the periodic
    # sweeper (tasks/voice_analytics_drain) is the safety net if this misses.
    # Local import avoids a circular import at module load.
    from app.services import voice_analytics_service

    voice_analytics_service.schedule_analysis(call.id)
    return call


def _default_outcome(status_value: str, escalated: bool) -> str:
    if escalated or status_value == VoiceCallStatus.escalated.value:
        return VoiceCallOutcome.escalated.value
    if status_value == VoiceCallStatus.completed.value:
        return VoiceCallOutcome.resolved.value
    if status_value == VoiceCallStatus.dropped.value:
        return VoiceCallOutcome.dropped.value
    if status_value == VoiceCallStatus.failed.value:
        return VoiceCallOutcome.failed.value
    return VoiceCallOutcome.unknown.value


async def lookup_patient_by_phone(db: AsyncSession, phone: str) -> dict[str, Any]:
    """Registered-caller check for the voice booking flow (PII-minimal).

    Normalises the caller id Exotel provides (may carry +91 / leading 0) to
    the 10-digit form ``users.mobile`` stores, then resolves the *oldest*
    Patient row on that User — the caregiver subsystem can attach dependents
    to the same User, and oldest-wins picks the self-patient (same pattern as
    ``auth_service`` / ``book_via_aria``). Returns a registered flag, a first
    name, and the bookable family roster (``members``, main account holder
    first — same source the web booking picker uses) so the voice agent can
    ask whom a booking is for; never the full records.
    """
    from app.models.patient import Patient
    from app.models.user import User
    from app.services import booking_identity

    empty = {"registered": False, "first_name": None, "members": []}
    digits = "".join(ch for ch in (phone or "") if ch.isdigit())[-10:]
    if len(digits) != 10:
        return empty

    user = (
        await db.execute(select(User).where(User.mobile == digits))
    ).scalar_one_or_none()
    if user is None:
        return empty

    patient = (
        await db.execute(
            select(Patient)
            .where(Patient.user_id == user.id)
            .order_by(Patient.created_at.asc())
            .limit(1)
        )
    ).scalars().first()
    if patient is None or not patient.full_name:
        return empty

    # "Patient 0001" placeholder names (guest bookings) aren't real names —
    # treat them as unregistered so the flow still asks politely. The same
    # filter applies to roster members: a placeholder can't be offered as
    # someone to book for.
    first = patient.full_name.strip().split()[0]
    if first.lower() == "patient":
        return empty
    roster = await booking_identity.roster(digits, db)
    members = [
        {"id": m["id"], "name": m["name"]}
        for m in roster
        if m.get("name") and not m["name"].strip().lower().startswith("patient ")
    ]
    return {"registered": True, "first_name": first, "members": members}


async def _patients_for_phone(db: AsyncSession, phone: str) -> list:
    """All Patient rows bookable from the caller's number — their own plus
    active caregiver-linked dependents.

    Uses ``booking_identity.roster`` (the same source booking uses) instead
    of a bare ``Patient.user_id`` query: dependents added via the caregiver
    wizard have ``user_id IS NULL`` and only resolve through the relationship
    table — a live replay booked an OPD token for a dependent and then
    couldn't list or cancel it because this helper couldn't see them.
    """
    from app.models.patient import Patient
    from app.services import booking_identity

    digits = "".join(ch for ch in (phone or "") if ch.isdigit())[-10:]
    if len(digits) != 10:
        return []
    roster = await booking_identity.roster(digits, db)
    if not roster:
        return []
    ids = [UUID(m["id"]) for m in roster]
    return list(
        (
            await db.execute(select(Patient).where(Patient.id.in_(ids)))
        ).scalars().all()
    )


async def list_appointments_by_phone(db: AsyncSession, phone: str) -> list[dict[str, Any]]:
    """Upcoming appointments for the caller's own number (voice self-service).

    The caller's phone IS the identity (same trust model as booking): only
    appointments belonging to Patient rows on that number's User are visible.
    Projection is what the agent needs to SPEAK — no clinical fields.
    """
    from datetime import date as date_cls

    from app.models.appointment import Appointment, AppointmentStatus
    from app.models.doctor import Doctor

    patients = await _patients_for_phone(db, phone)
    if not patients:
        return []
    rows = (
        await db.execute(
            select(Appointment, Doctor.full_name)
            .join(Doctor, Doctor.id == Appointment.doctor_id)
            .where(
                Appointment.patient_id.in_([p.id for p in patients]),
                Appointment.status.in_(
                    [AppointmentStatus.confirmed, AppointmentStatus.waiting]
                ),
                Appointment.appointment_date >= date_cls.today(),
            )
            .order_by(Appointment.appointment_date.asc())
            .limit(10)
        )
    ).all()
    name_by_id = {p.id: p.full_name for p in patients}
    return [
        {
            "id": appt.id,
            "type": appt.type.value if hasattr(appt.type, "value") else str(appt.type),
            "status": appt.status.value if hasattr(appt.status, "value") else str(appt.status),
            "doctor_id": appt.doctor_id,
            "doctor_name": doctor_name,
            "patient_name": name_by_id.get(appt.patient_id),
            "date": appt.appointment_date.isoformat() if appt.appointment_date else None,
            "time": appt.appointment_time.strftime("%H:%M") if appt.appointment_time else None,
            "token_number": appt.token_number,
        }
        for appt, doctor_name in rows
    ]


async def cancel_appointment_by_phone(
    db: AsyncSession, phone: str, appointment_id: UUID
) -> dict[str, Any]:
    """Cancel one of the caller's own appointments (ownership enforced).

    Raises LookupError both for unknown ids and for appointments that belong
    to someone else — indistinguishable on purpose, so the endpoint can't be
    used to probe other patients' bookings. Delegates the actual state change
    to appointment_service.cancel_appointment (frees the slot).
    """
    from app.models.appointment import Appointment
    from app.services import appointment_service

    patients = await _patients_for_phone(db, phone)
    appt = (
        await db.execute(select(Appointment).where(Appointment.id == appointment_id))
    ).scalar_one_or_none()
    if appt is None or appt.patient_id not in {p.id for p in patients}:
        raise LookupError("Appointment not found")
    await appointment_service.cancel_appointment(
        appointment_id, "Cancelled by patient via Aria-Voice", db
    )
    log.info("voice_appointment_cancelled", appointment_id=str(appointment_id))
    return {"cancelled": True, "id": appointment_id}


async def record_health(db: AsyncSession, payload: Any) -> VoiceAgentHealth:
    """Persist one agent-health snapshot (append-only time series)."""
    snap = VoiceAgentHealth(
        sarvam_stt_latency_ms=payload.sarvam_stt_latency_ms,
        sarvam_llm_ttft_ms=payload.sarvam_llm_ttft_ms,
        sarvam_tts_ttfb_ms=payload.sarvam_tts_ttfb_ms,
        sarvam_error_rate=payload.sarvam_error_rate,
        sarvam_status=payload.sarvam_status,
        exotel_webhook_ok=payload.exotel_webhook_ok,
        active_calls=payload.active_calls,
        uptime_seconds=payload.uptime_seconds,
        rss_mb=payload.rss_mb,
        tunnel_url=payload.tunnel_url,
        source=payload.source or "voicebot",
    )
    db.add(snap)
    await db.commit()
    await db.refresh(snap)
    return snap


# ── Read side (dashboard) ────────────────────────────────────────────────────


async def list_calls(
    db: AsyncSession,
    *,
    page: int = 1,
    page_size: int = 25,
    status: Optional[str] = None,
    outcome: Optional[str] = None,
    language: Optional[str] = None,
    department: Optional[str] = None,
    since: Optional[datetime] = None,
    until: Optional[datetime] = None,
) -> tuple[list[VoiceCall], int]:
    """Paginated, filtered call history (newest first)."""
    page = max(1, page)
    page_size = min(max(1, page_size), 200)

    filters = []
    if status:
        filters.append(VoiceCall.status == status)
    if outcome:
        filters.append(VoiceCall.outcome == outcome)
    if language:
        filters.append(VoiceCall.language == language)
    if department:
        filters.append(VoiceCall.department == department)
    if since:
        filters.append(VoiceCall.started_at >= since)
    if until:
        filters.append(VoiceCall.started_at <= until)

    base = select(VoiceCall)
    for f in filters:
        base = base.where(f)

    total = (
        await db.execute(select(func.count()).select_from(base.subquery()))
    ).scalar_one()
    rows = (
        await db.execute(
            base.order_by(VoiceCall.started_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()
    return list(rows), int(total)


async def get_call_detail(db: AsyncSession, call_id: UUID) -> VoiceCall:
    """Load one call with its transcript turns + post-call analytics eager-loaded."""
    call = (
        await db.execute(
            select(VoiceCall)
            .where(VoiceCall.id == call_id)
            .options(selectinload(VoiceCall.turns), selectinload(VoiceCall.analytics))
        )
    ).scalar_one_or_none()
    if call is None:
        raise LookupError(f"Unknown call: {call_id}")
    return call


async def live_calls(db: AsyncSession) -> list[VoiceCall]:
    """All currently-active calls (the Live Call Monitor's initial snapshot)."""
    return list(
        (
            await db.execute(
                select(VoiceCall)
                .where(VoiceCall.status == VoiceCallStatus.active.value)
                .order_by(VoiceCall.started_at.desc())
            )
        ).scalars().all()
    )


def _kpis(calls: list[VoiceCall]) -> dict[str, Any]:
    """Compute KPI counters from an in-memory list of calls (portable, no SQL
    date functions — keeps SQLite and Postgres identical)."""
    total = len(calls)
    resolved = sum(1 for c in calls if c.outcome == VoiceCallOutcome.resolved.value)
    escalated = sum(
        1 for c in calls if c.escalated or c.outcome == VoiceCallOutcome.escalated.value
    )
    dropped = sum(1 for c in calls if c.outcome == VoiceCallOutcome.dropped.value)
    active = sum(1 for c in calls if c.status == VoiceCallStatus.active.value)
    handled = [c.duration_seconds for c in calls if c.duration_seconds is not None]
    aht = round(sum(handled) / len(handled), 1) if handled else 0.0
    return {
        "total_calls": total,
        "resolved": resolved,
        "escalated": escalated,
        "dropped": dropped,
        "resolution_rate": round(resolved / total, 4) if total else 0.0,
        "escalation_rate": round(escalated / total, 4) if total else 0.0,
        "avg_handle_time_seconds": aht,
        "active_calls": active,
    }


async def analytics_overview(db: AsyncSession, window_days: int = 7) -> dict[str, Any]:
    """Aggregate the Analytics Overview payload from real rows over a window.

    Time-bucketing (per-day volume, per-hour peaks) is done in Python from
    ``started_at`` so the same code path works on SQLite and Postgres. Intent
    and sentiment series come from the post-call analytics rows.
    """
    window_days = min(max(1, window_days), 90)
    cutoff = _now() - timedelta(days=window_days)
    today_start = _now().replace(hour=0, minute=0, second=0, microsecond=0)

    calls = list(
        (
            await db.execute(select(VoiceCall).where(VoiceCall.started_at >= cutoff))
        ).scalars().all()
    )
    today_calls = [c for c in calls if c.started_at and _aware(c.started_at) >= today_start]

    # Per-day volume + per-hour peaks.
    by_day: dict[str, int] = {}
    by_hour: dict[int, int] = {}
    by_lang: dict[str, int] = {}
    for c in calls:
        if not c.started_at:
            continue
        day = c.started_at.date().isoformat()
        by_day[day] = by_day.get(day, 0) + 1
        by_hour[c.started_at.hour] = by_hour.get(c.started_at.hour, 0) + 1
        lang = c.language or "unknown"
        by_lang[lang] = by_lang.get(lang, 0) + 1

    # Intent + sentiment from analytics rows joined to in-window calls.
    arows = (
        await db.execute(
            select(VoiceCallAnalytics.intent, VoiceCallAnalytics.sentiment)
            .join(VoiceCall, VoiceCallAnalytics.call_id == VoiceCall.id)
            .where(VoiceCall.started_at >= cutoff)
        )
    ).all()
    by_intent: dict[str, int] = {}
    by_sentiment: dict[str, int] = {}
    for intent, sentiment in arows:
        if intent:
            by_intent[intent] = by_intent.get(intent, 0) + 1
        if sentiment:
            by_sentiment[sentiment] = by_sentiment.get(sentiment, 0) + 1

    def _series(d: dict, *, sort_by_value: bool = False, top: int | None = None) -> list[dict]:
        items = sorted(
            d.items(), key=lambda kv: kv[1] if sort_by_value else kv[0], reverse=sort_by_value
        )
        if top:
            items = items[:top]
        return [{"label": str(k), "value": float(v)} for k, v in items]

    return {
        "window_days": window_days,
        "kpis": _kpis(calls),
        "today": _kpis(today_calls),
        "volume_by_day": _series(by_day),
        "peak_hours": [
            {"label": f"{h:02d}:00", "value": float(by_hour.get(h, 0))} for h in range(24)
        ],
        "language_distribution": _series(by_lang, sort_by_value=True),
        "top_intents": _series(by_intent, sort_by_value=True, top=10),
        "sentiment_distribution": _series(by_sentiment, sort_by_value=True),
    }


async def current_health(db: AsyncSession) -> dict[str, Any]:
    """Latest health snapshot + derived alerts for the Agent Health Monitor."""
    latest = (
        await db.execute(select(VoiceAgentHealth).order_by(VoiceAgentHealth.ts.desc()).limit(1))
    ).scalar_one_or_none()

    if latest is None:
        return {"status": "unknown", "latest": None, "alerts": []}

    alerts: list[dict[str, str]] = []
    age = (_now() - _aware(latest.ts)).total_seconds() if latest.ts else None
    overall = latest.sarvam_status or "ok"

    if age is not None and age > _HEALTH_STALE_SECONDS:
        overall = "down"
        alerts.append(
            {
                "level": "critical",
                "metric": "heartbeat",
                "message": f"No agent heartbeat for {int(age)}s — voicebot may be offline",
            }
        )

    ttft = latest.sarvam_llm_ttft_ms
    if ttft is not None and ttft >= _LLM_TTFT_CRIT_MS:
        overall = "degraded" if overall == "ok" else overall
        alerts.append(
            {
                "level": "critical",
                "metric": "sarvam_llm_ttft_ms",
                "message": f"LLM time-to-first-token {ttft}ms (target <1200ms)",
            }
        )
    elif ttft is not None and ttft >= _LLM_TTFT_WARN_MS:
        overall = "degraded" if overall == "ok" else overall
        alerts.append(
            {
                "level": "warning",
                "metric": "sarvam_llm_ttft_ms",
                "message": f"LLM time-to-first-token elevated ({ttft}ms)",
            }
        )

    err = latest.sarvam_error_rate
    if err is not None and err >= _ERROR_RATE_CRIT:
        overall = "degraded" if overall == "ok" else overall
        alerts.append(
            {
                "level": "critical",
                "metric": "sarvam_error_rate",
                "message": f"Pipeline error rate {err:.0%}",
            }
        )
    elif err is not None and err >= _ERROR_RATE_WARN:
        alerts.append(
            {
                "level": "warning",
                "metric": "sarvam_error_rate",
                "message": f"Pipeline error rate {err:.0%}",
            }
        )

    if latest.exotel_webhook_ok is False:
        overall = "degraded" if overall == "ok" else overall
        alerts.append(
            {
                "level": "warning",
                "metric": "exotel_webhook_ok",
                "message": "Public tunnel unreachable — Exotel cannot reach the voicebot",
            }
        )

    return {"status": overall, "latest": latest, "alerts": alerts}
