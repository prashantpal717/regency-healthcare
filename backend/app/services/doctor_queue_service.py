"""Doctor OPD queue orchestrator (M19.9 Phase 2C).

Drives the live token queue the doctor works through on
``/doctor/queue/today``. The booking half (P2B, ``opd_booking_service``)
issues tokens; this half *consumes* them — Call Next → Complete / Skip —
and keeps every waiting token's ETA fresh as the doctor's real pace
diverges from the booking-time estimate.

State machine
-------------
Appointment::

    waiting ──(call_next)──► in_consultation ──(complete_current)──► completed
                                              └──(skip_current)─────► no_show

Session (:class:`~app.models.opd_session.OpdSession`)::

    SCHEDULED ──(first call_next)──► ACTIVE ──(manual close / end)──► CLOSED

ETA recompute
-------------
After every state change we recompute ``estimated_visit_time`` for the
waiting tokens, anchored on the *live* clock rather than the original
booking estimate:

    anchor  = session_started_at (once ACTIVE) else session.start_time
    serving = current_serving_token (the token in the room) else 0
    eta(N)  = anchor + (N - serving) × avg_consultation_minutes

So when the doctor finishes early/late, everyone behind shifts with the
actual progress. A no-show shifts the queue down by one position for
free (the skipped token simply leaves the waiting set). This is O(N) over
<~50 waiting tokens — fine to run synchronously in-request. The SSE push
of these recomputed ETAs to patient trackers lands in P2D; **analytics
avg-recompute on complete lands in P2E** (this phase reads the existing
``doctor_analytics`` average).

All functions raise plain domain errors (``LookupError`` → 404,
``ValueError`` → 400, ``PermissionError`` → 409); the router maps them.
"""

from __future__ import annotations

from datetime import date as date_cls, datetime, timedelta, timezone
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.appointment import Appointment, AppointmentStatus
from app.models.doctor import Doctor
from app.models.opd_session import OpdSession, OpdSessionStatus
from app.models.patient import Patient
from app.services import doctor_analytics_service, queue_events
from app.services.opd_booking_service import (
    _avg_consultation_minutes,
    book_opd_token,
)

log = structlog.get_logger()

# OPD tokens still in play (not yet completed/cancelled/no-show).
_LIVE_STATUSES = (AppointmentStatus.waiting, AppointmentStatus.in_consultation)


# ── small projections (kept here so the service stays FastAPI-free) ──


def _compute_age(dob: date_cls | None) -> int:
    if dob is None:
        return 0
    today = date_cls.today()
    years = today.year - dob.year - ((today.month, today.day) < (dob.month, dob.day))
    return max(years, 0)


def _gender_letter(gender: object) -> str:
    if gender is None:
        return "O"
    val = getattr(gender, "value", str(gender)).lower()
    return {"male": "M", "female": "F"}.get(val, "O")


def _iso(dt: datetime | None) -> str | None:
    return dt.isoformat() if dt is not None else None


def _token_entry(appt: Appointment, patient: Patient) -> dict:
    return {
        "appointment_id": str(appt.id),
        "token_number": appt.token_number or 0,
        "patient_id": str(patient.id),
        "patient_name": patient.full_name,
        "patient_age": _compute_age(patient.date_of_birth),
        "patient_gender": _gender_letter(patient.gender),
        "chief_complaint": appt.chief_complaint or "—",
        "status": appt.status.value,
        "is_walk_in": bool(appt.is_walk_in),
        "estimated_visit_time": _iso(appt.estimated_visit_time),
        "actual_start_time": _iso(appt.actual_start_time),
    }


# ── session selection ───────────────────────────────────────────────


async def _pick_today_session(
    doctor_id: UUID, db: AsyncSession, *, lock: bool = False
) -> OpdSession | None:
    """The OPD session the doctor is working *right now*.

    Prefers the ACTIVE session (the doctor has already started one); else
    the earliest still-open (SCHEDULED) session for today. ``None`` when
    the doctor has no open OPD session today.
    """
    today = date_cls.today()
    stmt = (
        select(OpdSession)
        .where(
            OpdSession.doctor_id == doctor_id,
            OpdSession.session_date == today,
            OpdSession.status != OpdSessionStatus.CLOSED,
        )
        # ACTIVE (value "ACTIVE") sorts before SCHEDULED alphabetically — but
        # be explicit: order ACTIVE first, then by start_time.
        .order_by(OpdSession.start_time.asc())
    )
    if lock:
        stmt = stmt.with_for_update()
    sessions = (await db.execute(stmt)).scalars().all()
    if not sessions:
        return None
    active = [s for s in sessions if s.status == OpdSessionStatus.ACTIVE]
    return active[0] if active else sessions[0]


async def _live_appointments(session: OpdSession, db: AsyncSession) -> list[tuple[Appointment, Patient]]:
    """All not-yet-finished tokens for the session, joined to the patient,
    ordered by token number."""
    rows = (
        await db.execute(
            select(Appointment, Patient)
            .join(Patient, Appointment.patient_id == Patient.id)
            .where(
                Appointment.session_id == session.id,
                Appointment.status.in_(_LIVE_STATUSES),
            )
            .order_by(Appointment.token_number.asc())
        )
    ).all()
    return [(r.Appointment, r.Patient) for r in rows]


def _recompute_etas(
    session: OpdSession,
    live: list[tuple[Appointment, Patient]],
    avg_minutes: float,
    anchor: datetime | None = None,
) -> list[dict]:
    """Refresh ``estimated_visit_time`` on each *waiting* token in-place.

    Anchored on the live clock: the token in the room (serving) defines
    position 0; each waiting token is ``avg_minutes`` further out per
    position ahead of it. Pass ``anchor`` to override the default (the
    session start) — the keepalive tick uses this to push a late-running
    queue forward.

    Returns one ``eta_recomputed`` event per waiting token so the caller
    can fan them out to subscribed trackers after the commit.
    """
    if anchor is None:
        anchor = session.session_started_at or datetime.combine(
            session.session_date, session.start_time, tzinfo=timezone.utc
        )
    serving = session.current_serving_token or 0
    events: list[dict] = []
    for appt, _patient in live:
        if appt.status != AppointmentStatus.waiting or appt.token_number is None:
            continue
        positions_ahead = max(0, appt.token_number - serving)
        appt.estimated_visit_time = anchor + timedelta(
            minutes=positions_ahead * avg_minutes
        )
        events.append({
            "type": "eta_recomputed",
            "token_number": appt.token_number,
            "estimated_visit_time": appt.estimated_visit_time.isoformat(),
        })
    return events


# ── reads ────────────────────────────────────────────────────────────


async def get_today_queue(doctor_id: UUID, doctor_name: str, db: AsyncSession) -> dict:
    """Today's OPD session snapshot + live queue for the doctor portal."""
    today = date_cls.today()
    session = await _pick_today_session(doctor_id, db)
    if session is None:
        return {
            "doctor_id": str(doctor_id),
            "doctor_name": doctor_name,
            "date": today.isoformat(),
            "session_id": None,
            "waiting": [],
        }

    live = await _live_appointments(session, db)
    avg_minutes = await _avg_consultation_minutes(doctor_id, db)

    now_serving: dict | None = None
    waiting: list[dict] = []
    for appt, patient in live:
        entry = _token_entry(appt, patient)
        if appt.status == AppointmentStatus.in_consultation:
            now_serving = entry
        else:
            waiting.append(entry)

    walk_ins_beyond_cap = max(0, session.tokens_issued - session.max_capacity)

    return {
        "doctor_id": str(doctor_id),
        "doctor_name": doctor_name,
        "date": today.isoformat(),
        "session_id": str(session.id),
        "start_time": session.start_time.strftime("%H:%M"),
        "end_time": session.end_time.strftime("%H:%M"),
        "status": session.status.value,
        "max_capacity": session.max_capacity,
        "tokens_issued": session.tokens_issued,
        "tokens_completed": session.tokens_completed,
        "current_serving_token": session.current_serving_token,
        "walk_ins_beyond_cap": walk_ins_beyond_cap,
        "avg_consultation_minutes": round(avg_minutes, 1),
        "now_serving": now_serving,
        "waiting": waiting,
    }


# ── writes — the state machine ─────────────────────────────────────────


async def call_next(doctor_id: UUID, doctor_name: str, db: AsyncSession) -> dict:
    """Call the next waiting token into consultation.

    First call of the day flips the session SCHEDULED → ACTIVE and stamps
    ``session_started_at``. Rejects (409) if a token is already in the
    room — the doctor must Complete or Skip it first.
    """
    session = await _pick_today_session(doctor_id, db, lock=True)
    if session is None:
        raise LookupError("No open OPD session for today.")

    live = await _live_appointments(session, db)
    if any(a.status == AppointmentStatus.in_consultation for a, _ in live):
        raise PermissionError(
            "A patient is already in consultation. Complete or skip them first."
        )
    waiting = [(a, p) for a, p in live if a.status == AppointmentStatus.waiting]
    if not waiting:
        raise ValueError("No waiting patients in the queue.")

    now = datetime.now(timezone.utc)
    appt, _patient = waiting[0]  # lowest token number
    appt.status = AppointmentStatus.in_consultation
    appt.actual_start_time = now
    session.current_serving_token = appt.token_number
    started = False
    if session.status == OpdSessionStatus.SCHEDULED:
        session.status = OpdSessionStatus.ACTIVE
        session.session_started_at = now
        started = True

    avg_minutes = await _avg_consultation_minutes(doctor_id, db)
    eta_events = _recompute_etas(session, live, avg_minutes)

    await db.commit()
    log.info(
        "opd_queue_call_next",
        doctor_id=str(doctor_id), session_id=str(session.id),
        token=appt.token_number,
    )

    sid = str(session.id)
    if started:
        await queue_events.publish(sid, {
            "type": "session_started", "session_id": sid, "at": now.isoformat(),
        })
    await queue_events.publish(sid, {
        "type": "token_called",
        "calling_token": appt.token_number,
        "called_at": now.isoformat(),
    })
    await queue_events.publish_many(sid, eta_events)

    return await get_today_queue(doctor_id, doctor_name, db)


async def complete_current(
    doctor_id: UUID, doctor_name: str, db: AsyncSession, notes: str | None = None
) -> dict:
    """Complete the token currently in consultation.

    Stamps ``actual_end_time``, bumps ``tokens_completed``, clears the
    serving pointer, recomputes the doctor's rolling average (P2E), and
    recomputes downstream ETAs using that fresh average.
    """
    session = await _pick_today_session(doctor_id, db, lock=True)
    if session is None:
        raise LookupError("No open OPD session for today.")

    live = await _live_appointments(session, db)
    current = next(
        (a for a, _ in live if a.status == AppointmentStatus.in_consultation), None
    )
    if current is None:
        raise ValueError("No patient is currently in consultation.")

    now = datetime.now(timezone.utc)
    current.status = AppointmentStatus.completed
    current.actual_end_time = now
    if notes:
        current.notes = notes
    session.tokens_completed += 1
    session.current_serving_token = None

    duration_minutes = None
    if current.actual_start_time is not None:
        duration_minutes = round(
            (now - current.actual_start_time).total_seconds() / 60.0, 1
        )

    # P2E — fold this completion into the doctor's rolling average first (it's
    # flushed, so the query below sees it), then read the effective average
    # (cold-start rule applied by _avg_consultation_minutes) to drive ETAs.
    await db.flush()
    await doctor_analytics_service.recompute_for_doctor(doctor_id, db)
    avg_minutes = await _avg_consultation_minutes(doctor_id, db)

    # Drop the just-completed token from the live set before recompute.
    remaining = [(a, p) for a, p in live if a.id != current.id]
    eta_events = _recompute_etas(session, remaining, avg_minutes)

    await db.commit()
    log.info(
        "opd_queue_complete",
        doctor_id=str(doctor_id), session_id=str(session.id),
        token=current.token_number,
    )

    # Feedback ecosystem Phase 1 — best-effort post-visit survey trigger.
    # Runs after the clinical commit and never raises (local import keeps
    # the queue service free of a feedback dependency at module load).
    from app.services.feedback_service import fire_appointment_completed

    await fire_appointment_completed(db, current)

    sid = str(session.id)
    await queue_events.publish(sid, {
        "type": "token_completed",
        "completed_token": current.token_number,
        "duration_minutes": duration_minutes,
        "new_avg": round(avg_minutes, 1),
    })
    await queue_events.publish_many(sid, eta_events)

    return await get_today_queue(doctor_id, doctor_name, db)


async def skip_current(doctor_id: UUID, doctor_name: str, db: AsyncSession) -> dict:
    """Mark the in-consultation token as a no-show.

    Does NOT bump ``tokens_completed`` and does NOT feed the rolling
    average (a no-show isn't a real consultation). Everyone behind shifts
    down one position via the ETA recompute.
    """
    session = await _pick_today_session(doctor_id, db, lock=True)
    if session is None:
        raise LookupError("No open OPD session for today.")

    live = await _live_appointments(session, db)
    current = next(
        (a for a, _ in live if a.status == AppointmentStatus.in_consultation), None
    )
    if current is None:
        raise ValueError("No patient is currently in consultation to skip.")

    now = datetime.now(timezone.utc)
    current.status = AppointmentStatus.no_show
    current.no_show_at = now
    session.current_serving_token = None

    remaining = [(a, p) for a, p in live if a.id != current.id]
    avg_minutes = await _avg_consultation_minutes(doctor_id, db)
    eta_events = _recompute_etas(session, remaining, avg_minutes)

    await db.commit()
    log.info(
        "opd_queue_skip",
        doctor_id=str(doctor_id), session_id=str(session.id),
        token=current.token_number,
    )

    sid = str(session.id)
    await queue_events.publish(sid, {
        "type": "token_skipped", "skipped_token": current.token_number,
    })
    await queue_events.publish_many(sid, eta_events)

    return await get_today_queue(doctor_id, doctor_name, db)


async def add_walk_in(
    doctor_id: UUID,
    doctor_name: str,
    db: AsyncSession,
    *,
    patient_name: str,
    patient_phone: str | None = None,
    chief_complaint: str | None = None,
) -> dict:
    """Issue a walk-in token on today's session, appended to the queue.

    Delegates to ``opd_booking_service.book_opd_token`` with
    ``is_walk_in=True`` — the only path allowed to exceed ``max_capacity``
    (a conscious front-desk override).
    """
    session = await _pick_today_session(doctor_id, db)
    if session is None:
        raise LookupError("No open OPD session for today.")
    result = await book_opd_token(
        db,
        session.id,
        patient_name=patient_name,
        patient_phone=patient_phone,
        chief_complaint=chief_complaint,
        is_walk_in=True,
    )
    # If the session is already running, re-anchor the new walk-in token's
    # ETA on the live clock so it's consistent with the rest of the queue
    # (book_opd_token uses the booking-time anchor = session.start_time).
    await db.refresh(session)
    if session.status == OpdSessionStatus.ACTIVE:
        live = await _live_appointments(session, db)
        avg_minutes = await _avg_consultation_minutes(doctor_id, db)
        eta_events = _recompute_etas(session, live, avg_minutes)
        await db.commit()
        new_appt = next(
            (a for a, _ in live if str(a.id) == result["appointment_id"]), None
        )
        if new_appt is not None and new_appt.estimated_visit_time is not None:
            result["estimated_visit_time"] = new_appt.estimated_visit_time.isoformat()
        await queue_events.publish_many(str(session.id), eta_events)
    return result


async def update_capacity(
    doctor_id: UUID, session_id: UUID, new_capacity: int, db: AsyncSession
) -> dict:
    """Raise/lower the live session cap.

    Raising re-opens online booking for ``new_cap − tokens_issued`` more
    tokens. Lowering below ``tokens_issued`` is rejected (409) — issued
    tokens are never un-issued.
    """
    session = (
        await db.execute(
            select(OpdSession).where(OpdSession.id == session_id).with_for_update()
        )
    ).scalar_one_or_none()
    if session is None:
        raise LookupError("OPD session not found.")
    if session.doctor_id != doctor_id:
        raise LookupError("OPD session not found.")  # don't leak other doctors'
    if new_capacity < session.tokens_issued:
        raise PermissionError(
            f"Capacity can't drop below the {session.tokens_issued} tokens "
            "already issued."
        )
    session.max_capacity = new_capacity
    await db.commit()
    log.info(
        "opd_queue_capacity_update",
        doctor_id=str(doctor_id), session_id=str(session.id),
        new_capacity=new_capacity,
    )
    doctor = (
        await db.execute(select(Doctor).where(Doctor.id == doctor_id))
    ).scalar_one()
    return await get_today_queue(doctor_id, doctor.full_name, db)


# ── Keepalive recompute (periodic tick, P2D) ───────────────────────────


async def keepalive_recompute_active(db: AsyncSession) -> int:
    """Re-anchor waiting ETAs for ACTIVE sessions the doctor has gone quiet on.

    Called every few minutes by ``tasks/queue_keepalive``. If the earliest
    waiting token's ETA has slipped into the past (the doctor is running
    behind / hasn't clicked anything), push the whole waiting set forward so
    trackers stop showing stale "any minute now" estimates. Sessions that
    are on-time are left untouched (no needless SSE noise).

    Returns the number of sessions whose ETAs were shifted.
    """
    now = datetime.now(timezone.utc)
    sessions = (
        await db.execute(
            select(OpdSession).where(OpdSession.status == OpdSessionStatus.ACTIVE)
        )
    ).scalars().all()

    touched = 0
    for session in sessions:
        live = await _live_appointments(session, db)
        waiting = [(a, p) for a, p in live if a.status == AppointmentStatus.waiting]
        if not waiting:
            continue
        avg_minutes = await _avg_consultation_minutes(session.doctor_id, db)
        base_anchor = session.session_started_at or datetime.combine(
            session.session_date, session.start_time, tzinfo=timezone.utc
        )
        serving = session.current_serving_token or 0
        earliest_token = min(a.token_number for a, _ in waiting if a.token_number)
        earliest_eta = base_anchor + timedelta(
            minutes=(earliest_token - serving) * avg_minutes
        )
        if earliest_eta >= now:
            continue  # queue is on time — nothing to push

        # Shift the anchor so the earliest waiting token lands at "now".
        shifted_anchor = now - timedelta(
            minutes=(earliest_token - serving) * avg_minutes
        )
        eta_events = _recompute_etas(session, waiting, avg_minutes, anchor=shifted_anchor)
        await db.commit()
        await queue_events.publish_many(str(session.id), eta_events)
        touched += 1
        log.info("opd_queue_keepalive_shift", session_id=str(session.id),
                 tokens=len(eta_events))
    return touched
