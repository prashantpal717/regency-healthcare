"""Intelligent voice-booking primitives (Phase 5).

Live testing of the Phase 3 voice flow surfaced a real complaint: the
one-field-per-turn state machine in ``booking_voice.py`` feels like "step 1,
step 2, step 3" because each extractor only listens for whatever field the
current FSM step happens to be on. "I need a cardiologist in Kanpur between
9 and 10 tomorrow" is a completely natural thing to say and gets thrown away
except for whichever single field the step was listening for.

This module is deliberately narrow: it extracts structured slots from one
utterance and matches a stated time preference against real availability.
It does **not** decide what to book, drive a state transition, or auto-
confirm anything — that stays deterministic orchestration in
``aria_service.converse_for_aria`` (mirroring how ``confirm``/``booking``
already work) and the frontend's ``gathering`` step. Consent, OTP identity,
and the final read-back-and-confirm are completely untouched by this module.

Three primitives:

* :func:`extract_booking_intent` — one GPT-5-nano call (or a deterministic
  offline fallback) that pulls whichever of specialty/city/mode/date/
  time-range/complaint/doctor-name a free-form utterance volunteers.
  Canonical values (specialty name, city, ISO date) are re-resolved through
  the existing single-field extractors in ``booking_voice.py`` rather than
  trusted verbatim from the model — the LLM's job is understanding intent,
  not being the source of truth for a fuzzy-matched catalogue value or date
  arithmetic.
* :func:`resolve_time_preference` — a deterministic DB query. "Book the
  first available slot in that window, or say plainly none is available"
  is a ``WHERE`` clause against real ``OpdSession``/``Slot`` rows, not
  something an LLM should be guessing.
* :func:`get_patient_booking_history` — small lookup powering the
  personalization step (`greeting_repeat`): "book with Dr. Gupta again?".
"""

from __future__ import annotations

import json
from datetime import date as date_cls
from datetime import time as time_cls
from typing import Optional
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.openai_params import chat_output_kwargs
from app.aria import booking_voice, nodes, prompts
from app.config import settings
from app.models.doctor_availability import AvailabilityMode
from app.models.opd_session import OpdSession, OpdSessionStatus
from app.models.slot import Slot
from app.services import opd_booking_service

log = structlog.get_logger()


# ── LLM-driven slot extraction ────────────────────────────────────────────


_CONVERSE_SYSTEM = """You are Aria, Regency Healthcare's booking assistant. A patient is \
speaking naturally while booking an appointment — extract ANY of the following \
they mention in this one utterance, understanding intent from context (e.g. \
"heart doctor" means cardiology, "video call" means teleconsult mode).

Already known this conversation: {known}

Return ONLY a JSON object with these keys (omit or null for anything not \
mentioned in THIS utterance):
- "specialty": medical specialty mentioned, in plain English (e.g. "cardiology")
- "city": city mentioned (Kanpur / Lucknow / Gorakhpur)
- "mode": "opd" if they want an in-person / walk-in visit, "teleconsult" if \
they want a video/phone consultation, else null
- "date_phrase": the raw date phrase as they said it (e.g. "tomorrow", "next Monday") — \
do NOT convert it to a calendar date yourself
- "start_time": start of a stated time preference as 24-hour "HH:MM", else null
- "end_time": end of a stated time preference as 24-hour "HH:MM", else null (if they \
said one time only, not a range, leave this null)
- "doctor_name_mentioned": a doctor's name if they said one, else null
- "complaint": their symptom/reason for the visit if they said one, else null
- "reply_text": ONE short warm sentence in {language_name} acknowledging what you \
understood and/or asking for the next missing thing — never robotic, never a list.

Write "reply_text" ENTIRELY in {language_name}. Every other field stays in English \
(these are catalogue lookups, not shown to the patient verbatim)."""


def _offline_reply(locale: str) -> str:
    return "ठीक है, समझ गई।" if locale == "hi" else "Got it."


async def _resolve_canonical_fields(raw: dict, locale: str, db: AsyncSession) -> dict:
    """Re-resolve whatever the LLM (or the offline fallback) pulled out
    through the same deterministic catalogue matchers the single-field
    voice flow already trusts — never take a free-text specialty/city/date
    verbatim, for the same reason ``extract_specialty``/``extract_city``
    exist at all: catalogue drift, typos, and Hindi/English synonyms.
    """
    out: dict = {}

    specialty_raw = (raw.get("specialty") or "").strip()
    if specialty_raw:
        value, _conf, _alts = await booking_voice.extract_specialty(specialty_raw, locale, db)
        if value:
            out["specialty"] = value

    city_raw = (raw.get("city") or "").strip()
    if city_raw:
        value, _conf, _alts = await booking_voice.extract_city(city_raw, locale, db)
        if value:
            out["city"] = value

    mode_raw = (raw.get("mode") or "").strip().lower()
    if mode_raw in ("opd", "teleconsult"):
        out["mode"] = mode_raw

    date_phrase = (raw.get("date_phrase") or "").strip()
    if date_phrase:
        value, _conf, _alts = booking_voice.extract_date(date_phrase, locale)
        if value:
            out["date"] = value

    for key in ("start_time", "end_time"):
        v = (raw.get(key) or "").strip()
        if v:
            try:
                time_cls.fromisoformat(v if len(v) == 5 else f"{v}:00")
                out[key] = v[:5]
            except ValueError:
                pass

    complaint_raw = (raw.get("complaint") or "").strip()
    if complaint_raw:
        value, _conf, _alts = booking_voice.extract_complaint(complaint_raw, locale)
        if value:
            out["complaint"] = value

    doctor_name = (raw.get("doctor_name_mentioned") or "").strip()
    if doctor_name:
        out["doctor_name_mentioned"] = doctor_name

    return out


async def _offline_extract(text: str, locale: str, state: dict, db: AsyncSession) -> dict:
    """Deterministic fallback when no ``OPENAI_API_KEY`` is configured.

    Runs every single-field extractor against the whole utterance and keeps
    whichever ones found something — a coarser approximation of the LLM
    turn (it can't understand "heart doctor" → cardiology synonyms it
    doesn't already have, and it can't split a compound sentence as
    gracefully), but it keeps dev/demo mode fully functional without a key,
    matching the offline-stub discipline in ``aria/nodes.py``.
    """
    out: dict = {}

    specialty, _c, _a = await booking_voice.extract_specialty(text, locale, db)
    if specialty:
        out["specialty"] = specialty

    city, _c, _a = await booking_voice.extract_city(text, locale, db)
    if city:
        out["city"] = city

    date_value, _c, _a = booking_voice.extract_date(text, locale)
    if date_value:
        out["date"] = date_value

    lower = text.lower()
    if any(w in lower for w in ("video", "teleconsult", "online", "phone call", "वीडियो", "ऑनलाइन")):
        out["mode"] = "teleconsult"
    elif any(w in lower for w in ("in person", "in-person", "walk in", "walk-in", "opd", "व्यक्तिगत")):
        out["mode"] = "opd"

    # "between 9 and 10" / "9 to 10" / "9am-10am" — light regex, English digits only.
    # This is intentionally cruder than the LLM path; the offline mode is a
    # dev/demo fallback, not a feature-parity guarantee.
    import re
    m = re.search(
        r"\b(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\s*(?:-|to|and|se|तक)\s*(\d{1,2})(?::(\d{2}))?\s*(am|pm)?\b",
        lower,
    )
    if m:
        def _fmt(h: str, mi: str | None, ap: str | None) -> str:
            hour = int(h)
            if ap == "pm" and hour < 12:
                hour += 12
            if ap == "am" and hour == 12:
                hour = 0
            return f"{hour:02d}:{(mi or '00'):>02s}"
        out["start_time"] = _fmt(m.group(1), m.group(2), m.group(3) or m.group(6))
        out["end_time"] = _fmt(m.group(4), m.group(5), m.group(6))

    return out


async def extract_booking_intent(text: str, locale: str, state: dict, db: AsyncSession) -> dict:
    """One conversational turn → whatever slots it volunteers + a spoken reply.

    ``state`` is the caller's current known slots (``AriaBookingConverseSlots``
    as a dict) — passed to the model as context so "and in the morning"
    resolves against an already-known city/specialty instead of restarting
    the conversation. Returns a dict of any of
    ``{specialty, city, mode, date, start_time, end_time, complaint,
    doctor_name_mentioned, reply_text}`` — never all of them, only what was
    said. Orchestration (what's still missing, DB availability, doctor
    resolution) lives in ``aria_service.converse_for_aria``, not here.
    """
    client = nodes._openai_client()
    if client is None:
        raw = await _offline_extract(text, locale, state, db)
        resolved = await _resolve_canonical_fields(raw, locale, db)
        resolved["reply_text"] = _offline_reply(locale)
        return resolved

    known = {k: v for k, v in state.items() if v}
    system = _CONVERSE_SYSTEM.format(
        known=json.dumps(known, ensure_ascii=False) if known else "(nothing yet)",
        language_name=prompts.language_name(locale),
    )
    try:
        completion = client.chat.completions.create(
            model=settings.OPENAI_MODEL,
            messages=[
                {"role": "system", "content": system},
                {"role": "user", "content": text[:500]},
            ],
            response_format={"type": "json_object"},
            # Reasoning models spend part of the budget on hidden reasoning
            # tokens before the JSON — generous enough that the object isn't
            # truncated; classic models keep a leaner cap.
            **chat_output_kwargs(reasoning_cap=500, classic_cap=250, classic_temp=0.2),
        )
        raw_json = completion.choices[0].message.content or "{}"
        raw = json.loads(raw_json)
    except Exception as exc:
        log.warning("aria_converse_llm_failed", error=str(exc))
        raw = await _offline_extract(text, locale, state, db)
        resolved = await _resolve_canonical_fields(raw, locale, db)
        resolved["reply_text"] = _offline_reply(locale)
        return resolved

    resolved = await _resolve_canonical_fields(raw, locale, db)
    reply_text = (raw.get("reply_text") or "").strip()[:300]
    resolved["reply_text"] = reply_text or _offline_reply(locale)
    return resolved


# ── Deterministic time-preference matching ────────────────────────────────


def _in_window(t: time_cls, start_time: Optional[str], end_time: Optional[str]) -> bool:
    if not start_time or not end_time:
        return True
    try:
        lo, hi = time_cls.fromisoformat(start_time), time_cls.fromisoformat(end_time)
    except ValueError:
        return True
    return lo <= t <= hi


def _distance_minutes(day_offset: int, t: time_cls, start_time: Optional[str]) -> int:
    """Ranking distance for "closest alternative" — day offset dominates
    (a session tomorrow beats one today at a worse time only if today has
    nothing at all), time-of-day is the tie-breaker within a day."""
    time_part = 0
    if start_time:
        try:
            lo = time_cls.fromisoformat(start_time)
            time_part = abs((t.hour * 60 + t.minute) - (lo.hour * 60 + lo.minute))
        except ValueError:
            pass
    return abs(day_offset) * 1440 + time_part


# How many days ahead of the stated (or default-today) date to search for
# alternatives when nothing matches exactly that day — mirrors the 14-day
# horizon `list_doctor_sessions` / `bookingAvailableDates` already use
# elsewhere, so "closest alternative" means something a patient could
# plausibly want, not a session 6 months out.
_ALTERNATIVES_WINDOW_DAYS = 14


async def resolve_time_preference(
    db: AsyncSession,
    doctor_id: UUID,
    mode: str,
    date_iso: Optional[str],
    start_time: Optional[str],
    end_time: Optional[str],
) -> dict:
    """Match a stated time preference against real availability.

    Returns ``{"matched": {...} | None, "alternatives": [...]}`` — a
    session dict (OPD, same shape as ``opd_booking_service.list_doctor_sessions``)
    or a slot dict (Teleconsult, same shape as ``aria_service.list_slots_for_aria``)
    depending on ``mode``.

    Searches a rolling window (not just the single stated day) so "the
    doctor simply doesn't work that day" doesn't collapse to an empty,
    unexplained dead end — up to 3 of the closest real alternatives (by
    day, then time-of-day, distance) are returned whenever nothing in the
    stated window is free, so Aria can say "nothing on Friday, but Dr. X
    has a session Monday at 9" instead of just "nothing available."
    """
    target_date = date_cls.fromisoformat(date_iso) if date_iso else date_cls.today()
    horizon = date_cls.fromordinal(target_date.toordinal() + _ALTERNATIVES_WINDOW_DAYS)

    if mode == "opd":
        rows = (
            await db.execute(
                select(OpdSession)
                .where(
                    OpdSession.doctor_id == doctor_id,
                    OpdSession.session_date >= target_date,
                    OpdSession.session_date <= horizon,
                    OpdSession.status != OpdSessionStatus.CLOSED,
                )
                .order_by(OpdSession.session_date.asc(), OpdSession.start_time.asc())
            )
        ).scalars().all()
        # ``tokens_issued`` is a monotonic counter (never reused, so it never
        # decreases on cancel) — active-appointment counts are the correct
        # "is this session actually full" signal. See
        # ``opd_booking_service.count_active_tokens`` for why.
        active_counts = await opd_booking_service.count_active_tokens(
            db, [s.id for s in rows]
        )
        candidates = [
            {
                "id": str(s.id),
                "session_date": s.session_date.isoformat(),
                "weekday": s.session_date.strftime("%a"),
                "start_time": s.start_time.strftime("%H:%M"),
                "end_time": s.end_time.strftime("%H:%M"),
                "max_capacity": s.max_capacity,
                "tokens_issued": s.tokens_issued,
                "tokens_remaining": max(0, s.max_capacity - active_counts.get(s.id, 0)),
                "is_full": active_counts.get(s.id, 0) >= s.max_capacity,
                "status": s.status.value,
                "_date": s.session_date,
            }
            for s in rows
            if active_counts.get(s.id, 0) < s.max_capacity  # full sessions are never a candidate
        ]
    else:
        rows = (
            await db.execute(
                select(Slot)
                .where(
                    Slot.doctor_id == doctor_id,
                    Slot.date >= target_date,
                    Slot.date <= horizon,
                    Slot.mode == AvailabilityMode.TELECONSULT,
                    Slot.is_booked.is_(False),
                    Slot.is_blocked.is_(False),
                )
                .order_by(Slot.date.asc(), Slot.start_time.asc())
            )
        ).scalars().all()
        candidates = [
            {
                "id": str(s.id),
                "date": s.date.isoformat(),
                "start_time": s.start_time.strftime("%H:%M"),
                "end_time": s.end_time.strftime("%H:%M"),
                "_date": s.date,
            }
            for s in rows
        ]

    same_day_in_window = [
        c for c in candidates
        if c["_date"] == target_date and _in_window(time_cls.fromisoformat(c["start_time"]), start_time, end_time)
    ]
    if same_day_in_window:
        return {"matched": _strip(same_day_in_window[0]), "alternatives": []}

    ranked = sorted(
        candidates,
        key=lambda c: _distance_minutes(
            (c["_date"] - target_date).days, time_cls.fromisoformat(c["start_time"]), start_time,
        ),
    )
    return {"matched": None, "alternatives": [_strip(c) for c in ranked[:3]]}


def _strip(candidate: dict) -> dict:
    """Drop the internal `_date` sort key before returning to the caller."""
    return {k: v for k, v in candidate.items() if k != "_date"}


# ── Personalization ────────────────────────────────────────────────────────


# Mirrors aria_service._ACTIVE_STATUSES — kept local rather than imported to
# avoid a reverse dependency from app.aria (extractor/agent layer) back onto
# app.services (orchestration layer).
_ACTIVE_APPT_STATUSES = ("confirmed", "waiting", "in_consultation")


async def get_patient_booking_history(db: AsyncSession, patient_id: UUID) -> Optional[dict]:
    """Most recent appointment's doctor + specialty, and whether an
    upcoming appointment already exists.

    Powers the `greeting_repeat` personalization step — "book with Dr.
    Gupta again?" — once identity resolves. Returns ``None`` when the
    patient has no appointment history at all (first-time caller), which
    the frontend treats as "skip straight to gathering, nothing to offer".
    """
    from app.models.appointment import Appointment, AppointmentStatus
    from app.models.doctor import Doctor
    from app.models.hospital import Hospital
    from app.models.specialty import Specialty

    row = (
        await db.execute(
            select(Appointment, Doctor, Specialty, Hospital)
            .join(Doctor, Appointment.doctor_id == Doctor.id)
            .join(Specialty, Specialty.id == Doctor.specialty_id)
            .join(Hospital, Hospital.id == Doctor.hospital_id)
            .where(Appointment.patient_id == patient_id)
            .order_by(Appointment.appointment_date.desc(), Appointment.appointment_time.desc())
            .limit(1)
        )
    ).first()
    if row is None:
        return None
    appt, doctor, specialty, hospital = row

    upcoming = (
        await db.execute(
            select(Appointment.id)
            .where(
                Appointment.patient_id == patient_id,
                Appointment.status.in_([AppointmentStatus(s) for s in _ACTIVE_APPT_STATUSES]),
            )
            .limit(1)
        )
    ).scalar_one_or_none()

    last_mode = appt.type.value if appt.type.value in ("opd", "teleconsult") else None

    return {
        "last_doctor_id": doctor.id,
        "last_doctor_name": doctor.full_name,
        "last_specialty": specialty.name_en,
        "last_mode": last_mode,
        "last_city": hospital.city,
        "has_upcoming_appointment": upcoming is not None,
    }
