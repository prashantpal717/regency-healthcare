"""Tests for opd_booking_service — OPD session listing + token booking
(M19.9 Phase 2B).

Covers list_doctor_sessions (OPD + Teleconsult availability window),
book_opd_token's happy path (authenticated + guest patient), and its
error branches (session not found / closed / full).
"""

from __future__ import annotations

from datetime import date, time, timedelta

import pytest
from sqlalchemy import select

from app.models.appointment import Appointment
from app.models.doctor_availability import AvailabilityMode
from app.models.opd_session import OpdSession, OpdSessionStatus
from app.models.slot import Slot
from app.services import opd_booking_service


@pytest.fixture
async def opd_session(db, doctor):
    session = OpdSession(
        doctor_id=doctor.id, session_date=date.today(),
        start_time=time(9, 0), end_time=time(13, 0),
        max_capacity=2, tokens_issued=0, tokens_completed=0,
        status=OpdSessionStatus.SCHEDULED,
    )
    db.add(session)
    await db.commit()
    return session


@pytest.mark.asyncio
async def test_list_doctor_sessions_includes_opd_and_teleconsult(db, doctor, opd_session):
    tomorrow = date.today() + timedelta(days=1)
    db.add(Slot(
        doctor_id=doctor.id, date=tomorrow, start_time=time(16, 0), end_time=time(16, 15),
        is_booked=False, mode=AvailabilityMode.TELECONSULT,
    ))
    await db.commit()

    result = await opd_booking_service.list_doctor_sessions(
        doctor.id, date.today(), tomorrow, db
    )
    assert len(result["opd_sessions"]) == 1
    assert result["opd_sessions"][0]["tokens_remaining"] == 2
    assert result["opd_sessions"][0]["is_full"] is False
    assert len(result["teleconsult_days"]) == 1
    assert result["teleconsult_days"][0]["free_slots"] == 1


@pytest.mark.asyncio
async def test_list_doctor_sessions_excludes_closed_sessions(db, doctor, opd_session):
    opd_session.status = OpdSessionStatus.CLOSED
    await db.commit()

    result = await opd_booking_service.list_doctor_sessions(
        doctor.id, date.today(), date.today(), db
    )
    assert result["opd_sessions"] == []


@pytest.mark.asyncio
async def test_book_opd_token_for_authenticated_patient(db, patient_with_consent, opd_session):
    patient, _user = patient_with_consent
    result = await opd_booking_service.book_opd_token(
        db, opd_session.id, patient_id=patient.id, chief_complaint="fever",
    )
    assert result["token_number"] == 1
    assert result["overlap_warning"] is False

    await db.refresh(opd_session)
    assert opd_session.tokens_issued == 1

    appt = (
        await db.execute(select(Appointment).where(Appointment.patient_id == patient.id))
    ).scalar_one()
    assert appt.token_number == 1
    assert appt.status.value == "waiting"


@pytest.mark.asyncio
async def test_book_opd_token_creates_guest_patient_by_phone(db, doctor, opd_session):
    result = await opd_booking_service.book_opd_token(
        db, opd_session.id,
        patient_name="Guest Patient", patient_phone="9876543210",
    )
    assert result["token_number"] == 1
    first_appt = (
        await db.execute(select(Appointment).where(Appointment.id == result["appointment_id"]))
    ).scalar_one()

    # A second, non-overlapping session — same phone should resolve to the
    # SAME guest patient rather than creating a second one.
    other_session = OpdSession(
        doctor_id=doctor.id, session_date=date.today(),
        start_time=time(14, 0), end_time=time(16, 0),
        max_capacity=2, tokens_issued=0, tokens_completed=0,
        status=OpdSessionStatus.SCHEDULED,
    )
    db.add(other_session)
    await db.commit()

    result2 = await opd_booking_service.book_opd_token(
        db, other_session.id,
        patient_name="Guest Patient", patient_phone="9876543210",
    )
    second_appt = (
        await db.execute(select(Appointment).where(Appointment.id == result2["appointment_id"]))
    ).scalar_one()
    assert second_appt.patient_id == first_appt.patient_id


@pytest.mark.asyncio
async def test_book_opd_token_raises_without_guest_name_or_phone(db, opd_session):
    with pytest.raises(ValueError, match="Guest booking requires"):
        await opd_booking_service.book_opd_token(db, opd_session.id)


@pytest.mark.asyncio
async def test_book_opd_token_raises_for_missing_session(db):
    import uuid

    with pytest.raises(LookupError):
        await opd_booking_service.book_opd_token(
            db, uuid.uuid4(), patient_name="X", patient_phone="9000000000",
        )


@pytest.mark.asyncio
async def test_book_opd_token_raises_for_closed_session(db, opd_session):
    opd_session.status = OpdSessionStatus.CLOSED
    await db.commit()

    with pytest.raises(ValueError, match="closed for booking"):
        await opd_booking_service.book_opd_token(
            db, opd_session.id, patient_name="X", patient_phone="9000000001",
        )


async def _fill_session(db, session_id, *, count, phone_prefix="90000001"):
    """Book real tokens (not a mutated counter) so capacity checks — which
    now count active appointments, not ``tokens_issued`` — see a genuinely
    full session."""
    for i in range(count):
        await opd_booking_service.book_opd_token(
            db, session_id, patient_name=f"Filler {i}", patient_phone=f"{phone_prefix}{i}",
        )


@pytest.mark.asyncio
async def test_book_opd_token_raises_permission_error_when_full(db, opd_session):
    await _fill_session(db, opd_session.id, count=opd_session.max_capacity)

    with pytest.raises(PermissionError):
        await opd_booking_service.book_opd_token(
            db, opd_session.id, patient_name="X", patient_phone="9000000002",
        )


@pytest.mark.asyncio
async def test_book_opd_token_walk_in_bypasses_full_capacity(db, opd_session):
    await _fill_session(db, opd_session.id, count=opd_session.max_capacity)
    await db.refresh(opd_session)

    result = await opd_booking_service.book_opd_token(
        db, opd_session.id, patient_name="Walk In", patient_phone="9000000003",
        is_walk_in=True,
    )
    assert result["token_number"] == opd_session.max_capacity + 1


@pytest.mark.asyncio
async def test_book_opd_token_reopens_capacity_after_cancellation(db, opd_session):
    """The real-world bug report: cancelling a token must free the slot for
    the next patient, not leave the session permanently "full"."""
    from app.services import appointment_service

    await _fill_session(db, opd_session.id, count=opd_session.max_capacity)

    with pytest.raises(PermissionError):
        await opd_booking_service.book_opd_token(
            db, opd_session.id, patient_name="Blocked", patient_phone="9000000009",
        )

    first_active = (
        await db.execute(
            select(Appointment).where(Appointment.session_id == opd_session.id)
        )
    ).scalars().first()
    await appointment_service.cancel_appointment(first_active.id, "patient request", db)

    result = await opd_booking_service.book_opd_token(
        db, opd_session.id, patient_name="Next In Line", patient_phone="9000000010",
    )
    assert result["appointment_id"]
