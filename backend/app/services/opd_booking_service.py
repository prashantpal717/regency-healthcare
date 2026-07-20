"""OPD token booking + session listing service (M19.9 Phase 2B).

The OPD half of dual-mode scheduling: patients don't pick a clock time,
they take a sequential **token** for a session and get a predicted
visit time. The Teleconsult half stays slot-based (existing
``appointment_service`` / ``slots`` path).

Two responsibilities:

1. :func:`list_doctor_sessions` — what a patient sees when choosing when
   to come: the doctor's upcoming OPD sessions (date, window, capacity,
   tokens issued so far, whether full) **and** their Teleconsult slot
   availability per day, within a date window.

2. :func:`book_opd_token` — issue the next token for a session. This is
   the concurrency-critical bit: two patients tapping "Book" at the same
   instant must get distinct token numbers and must not exceed the
   doctor's ``max_capacity``. We take a row lock on the ``opd_session``
   (``SELECT … FOR UPDATE``) for the whole read-increment-insert, so the
   capacity check and the counter bump are atomic.

ETA
---
A freshly-issued token's ``estimated_visit_time`` is:

    session.start_time + (token_number - 1) × avg_consultation_minutes

where ``avg_consultation_minutes`` comes from ``doctor_analytics`` once
the doctor has ``settings.ETA_MIN_SAMPLES`` completions, else the
``settings.ETA_DEFAULT_MINUTES`` cold-start default. The ETA is
recomputed live by the queue orchestrator (P2C/P2D) as the doctor works
through the queue — this is just the booking-time estimate.

Guest patients
--------------
Mirrors ``aria_service.book_via_aria``: an unauthenticated booking with
a name + phone finds-or-creates a lightweight ``User`` + ``Patient`` so
the booking can later be claimed by the same mobile on the portal. An
authenticated patient booking passes ``patient_id`` directly (caregiver
context resolved by the router).
"""

from __future__ import annotations

from datetime import date as date_cls, datetime, timedelta, timezone
from uuid import UUID

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.appointment import Appointment, AppointmentStatus, AppointmentType
from app.models.doctor import Doctor
from app.models.doctor_analytics import DoctorAnalytics
from app.models.doctor_availability import AvailabilityMode
from app.models.opd_session import OpdSession, OpdSessionStatus
from app.models.slot import Slot
from app.services.demo_profile_guard import assert_mobile_not_protected
from app.utils.validators import normalize_mobile_for_matching

log = structlog.get_logger()


# ── ETA ─────────────────────────────────────────────────────────────


async def _avg_consultation_minutes(doctor_id: UUID, db: AsyncSession) -> float:
    """Doctor's rolling-average consultation time, or the cold-start
    default until they have enough completed samples."""
    row = (
        await db.execute(
            select(DoctorAnalytics).where(DoctorAnalytics.doctor_id == doctor_id)
        )
    ).scalar_one_or_none()
    if row is None or row.sample_size < settings.ETA_MIN_SAMPLES:
        return settings.ETA_DEFAULT_MINUTES
    return float(row.avg_consultation_minutes)


def _eta_for_token(
    session: OpdSession, token_number: int, avg_minutes: float
) -> datetime:
    """Estimated visit time for a token at booking.

    Anchor = the session's scheduled start on its date. Offset =
    (position-in-queue) × avg consult time. ``token_number`` is 1-based,
    so token #1's offset is 0.
    """
    anchor = datetime.combine(
        session.session_date, session.start_time, tzinfo=timezone.utc
    )
    return anchor + timedelta(minutes=(token_number - 1) * avg_minutes)


# ── Capacity — active (non-cancelled) tokens, not the monotonic counter ──


async def count_active_tokens(
    db: AsyncSession, session_ids: list[UUID]
) -> dict[UUID, int]:
    """Live count of non-cancelled appointments per OPD session.

    ``OpdSession.tokens_issued`` is a monotonic "last token number assigned"
    counter — it must never decrease, since token numbers are never reused
    (a doctor's queue display would otherwise show two patients holding the
    same number). That makes it the wrong source for "is this session full,"
    because a cancellation never lowers it: once ``tokens_issued`` reaches
    ``max_capacity`` the session stays permanently full even after patients
    cancel. Capacity checks (``is_full`` / ``tokens_remaining`` / the booking
    guard below) count active appointments instead, so a cancellation — which
    just flips ``Appointment.status`` to ``cancelled`` — immediately reopens
    a slot with no counter to maintain.
    """
    if not session_ids:
        return {}
    rows = (
        await db.execute(
            select(Appointment.session_id, func.count(Appointment.id))
            .where(
                Appointment.session_id.in_(session_ids),
                Appointment.status != AppointmentStatus.cancelled,
            )
            .group_by(Appointment.session_id)
        )
    ).all()
    return {row[0]: row[1] for row in rows}


# ── Reads — what the patient picks from ─────────────────────────────


async def list_doctor_sessions(
    doctor_id: UUID,
    from_date: date_cls,
    to_date: date_cls,
    db: AsyncSession,
) -> dict:
    """OPD sessions + Teleconsult slot availability for a doctor in a window.

    Returns ``{opd_sessions: [...], teleconsult_days: [...]}``:
      - ``opd_sessions`` — one entry per bookable OPD session (status
        SCHEDULED/ACTIVE, not in the past), with capacity + tokens issued
        + remaining + ``is_full``.
      - ``teleconsult_days`` — per-day count of free Teleconsult slots so
        the UI can show the existing slot picker for those days.
    """
    sessions = (
        await db.execute(
            select(OpdSession)
            .where(
                OpdSession.doctor_id == doctor_id,
                OpdSession.session_date >= from_date,
                OpdSession.session_date <= to_date,
                OpdSession.status != OpdSessionStatus.CLOSED,
            )
            .order_by(OpdSession.session_date.asc(), OpdSession.start_time.asc())
        )
    ).scalars().all()

    active_counts = await count_active_tokens(db, [s.id for s in sessions])

    opd_sessions = [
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
        }
        for s in sessions
    ]

    # Teleconsult slot availability per day (mode=TELECONSULT, free).
    tele_rows = (
        await db.execute(
            select(Slot.date, func.count(Slot.id).label("free"))
            .where(
                Slot.doctor_id == doctor_id,
                Slot.mode == AvailabilityMode.TELECONSULT,
                Slot.is_booked == False,  # noqa: E712
                Slot.is_blocked == False,  # noqa: E712
                Slot.date >= from_date,
                Slot.date <= to_date,
            )
            .group_by(Slot.date)
            .order_by(Slot.date.asc())
        )
    ).all()
    teleconsult_days = [
        {
            "date": r.date.isoformat(),
            "weekday": r.date.strftime("%a"),
            "free_slots": int(r.free),
        }
        for r in tele_rows
    ]

    return {"opd_sessions": opd_sessions, "teleconsult_days": teleconsult_days}


# ── Guest patient resolution (mirrors aria_service) ─────────────────


async def _resolve_patient(
    db: AsyncSession,
    patient_id: UUID | None,
    patient_name: str | None,
    patient_phone: str | None,
):
    """Return the Patient to book under.

    - ``patient_id`` set (authenticated / caregiver context) → load it.
    - else find-or-create a guest User + Patient by phone (same pattern
      as ``aria_service.book_via_aria``).
    """
    from app.models.patient import Patient
    from app.models.user import User, UserRole

    if patient_id is not None:
        patient = (
            await db.execute(select(Patient).where(Patient.id == patient_id))
        ).scalar_one_or_none()
        if patient is None:
            raise LookupError("Patient not found")
        return patient

    if not patient_phone or not patient_name:
        raise ValueError("Guest booking requires patient_name + patient_phone")

    # Normalize before matching — callers pass phones in inconsistent
    # formats (country-code-prefixed, WhatsApp's 12-digit wa_id, etc.) that
    # otherwise fail to match the bare-10-digit format stored on
    # ``User.mobile`` at portal registration, creating an orphan Patient
    # instead of linking the existing account (M19.9 sync bug).
    phone = normalize_mobile_for_matching(patient_phone)
    user = (
        await db.execute(select(User).where(User.mobile == phone))
    ).scalar_one_or_none()
    if user is None:
        assert_mobile_not_protected(phone)
        user = User(mobile=phone, role=UserRole.patient, is_active=True)
        db.add(user)
        await db.flush()

    # Oldest-Patient-wins (caregiver subsystem makes user↔patient 1:N).
    patient = (
        await db.execute(
            select(Patient)
            .where(Patient.user_id == user.id)
            .order_by(Patient.created_at.asc())
            .limit(1)
        )
    ).scalars().first()
    if patient is None:
        patient = Patient(
            user_id=user.id, full_name=patient_name.strip(),
            ai_health_score=75, ai_score_delta=0,
        )
        db.add(patient)
        await db.flush()
    elif patient.full_name.startswith("Patient ") and patient_name.strip():
        patient.full_name = patient_name.strip()
    return patient


# ── Write — issue a token ───────────────────────────────────────────


async def book_opd_token(
    db: AsyncSession,
    session_id: UUID,
    *,
    patient_id: UUID | None = None,
    patient_name: str | None = None,
    patient_phone: str | None = None,
    chief_complaint: str | None = None,
    is_walk_in: bool = False,
) -> dict:
    """Issue the next OPD token for a session, atomically.

    Concurrency: the session row is locked with ``SELECT … FOR UPDATE``
    for the whole capacity-check → counter-increment → appointment-insert,
    so simultaneous bookings serialise and can't exceed ``max_capacity``
    or collide on a token number.

    Walk-ins (``is_walk_in=True``, issued by front-desk in P2C) are the
    ONLY path allowed to exceed capacity — for them the capacity guard is
    skipped (the front desk made a conscious override).

    Raises:
        LookupError: session not found.
        ValueError:  session closed / guest data missing.
        PermissionError: session full (online booking) → router maps 409.
    """
    # Lock the session row. with_for_update() → Postgres row lock; on
    # SQLite it's a no-op but the single-writer model still serialises.
    session = (
        await db.execute(
            select(OpdSession).where(OpdSession.id == session_id).with_for_update()
        )
    ).scalar_one_or_none()
    if session is None:
        raise LookupError("OPD session not found")
    if session.status == OpdSessionStatus.CLOSED:
        raise ValueError("This session is closed for booking.")

    if not is_walk_in:
        active = (await count_active_tokens(db, [session.id])).get(session.id, 0)
        if active >= session.max_capacity:
            # PermissionError → 409 Conflict ("session full") at the router.
            raise PermissionError("This session is full. Please pick another day.")

    patient = await _resolve_patient(db, patient_id, patient_name, patient_phone)

    # Anti-fake / no-show guard (M19.9-FIX6): overlap + no-show + active cap.
    # Walk-ins bypass (front-desk override) but report an overlap_warning.
    from app.services import booking_guard
    guard = await booking_guard.assert_can_book(
        patient.id, session.session_date, session.start_time, session.end_time,
        db, is_walk_in=is_walk_in,
    )

    # Issue the next token.
    token_number = session.tokens_issued + 1
    session.tokens_issued = token_number

    doctor = (
        await db.execute(select(Doctor).where(Doctor.id == session.doctor_id))
    ).scalar_one()
    avg_minutes = await _avg_consultation_minutes(session.doctor_id, db)
    eta = _eta_for_token(session, token_number, avg_minutes)

    appt = Appointment(
        patient_id=patient.id,
        doctor_id=session.doctor_id,
        slot_id=None,                 # OPD → no slot (XOR with session_id)
        session_id=session.id,
        hospital_id=doctor.hospital_id,
        type=AppointmentType.opd,
        status=AppointmentStatus.waiting,
        chief_complaint=chief_complaint,
        appointment_date=session.session_date,
        appointment_time=session.start_time,
        token_number=token_number,
        estimated_visit_time=eta,
        is_walk_in=is_walk_in,
    )
    db.add(appt)
    await db.commit()
    await db.refresh(appt)

    log.info(
        "opd_token_issued",
        session_id=str(session.id), doctor_id=str(session.doctor_id),
        token_number=token_number, is_walk_in=is_walk_in,
    )

    return {
        "appointment_id": str(appt.id),
        "token_number": token_number,
        "estimated_visit_time": eta.isoformat(),
        "queue_position": token_number - (session.current_serving_token or 0),
        "session_date": session.session_date.isoformat(),
        "start_time": session.start_time.strftime("%H:%M"),
        "doctor_name": doctor.full_name,
        "avg_consultation_minutes": round(avg_minutes, 1),
        "overlap_warning": guard["overlap_warning"],
    }
