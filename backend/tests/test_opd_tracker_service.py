"""Tests for opd_tracker_service's one-shot tracker snapshot (M19.9 Phase 2D).

Covers the four branches the REST snapshot endpoint must get right: missing
appointment, non-OPD (teleconsult/slot) appointments, a waiting OPD token
with people ahead + a live ETA, and a non-waiting OPD token (no queue math).
"""

from __future__ import annotations

import datetime as dt
import uuid

import pytest

from app.models.appointment import Appointment, AppointmentStatus, AppointmentType
from app.models.opd_session import OpdSession, OpdSessionStatus
from app.services import opd_tracker_service


async def _make_session(db, doctor, *, max_capacity=20, current_serving_token=None):
    session = OpdSession(
        doctor_id=doctor.id,
        session_date=dt.date.today(),
        start_time=dt.time(9, 0),
        end_time=dt.time(13, 0),
        max_capacity=max_capacity,
        current_serving_token=current_serving_token,
        status=OpdSessionStatus.ACTIVE,
    )
    db.add(session)
    await db.flush()
    return session


@pytest.mark.asyncio
async def test_get_tracker_snapshot_raises_for_missing_appointment(db):
    with pytest.raises(LookupError):
        await opd_tracker_service.get_tracker_snapshot(uuid.uuid4(), db)


@pytest.mark.asyncio
async def test_get_tracker_snapshot_non_opd_appointment(db, patient_with_consent, doctor, slot):
    patient, _user = patient_with_consent
    appt = Appointment(
        patient_id=patient.id, doctor_id=doctor.id, slot_id=slot.id, hospital_id=doctor.hospital_id,
        type=AppointmentType.teleconsult, status=AppointmentStatus.confirmed,
        appointment_date=slot.date, appointment_time=slot.start_time,
    )
    db.add(appt)
    await db.commit()

    snapshot = await opd_tracker_service.get_tracker_snapshot(appt.id, db)
    assert snapshot["is_opd"] is False
    assert snapshot["token_number"] is None
    assert snapshot["session_id"] is None


@pytest.mark.asyncio
async def test_get_tracker_snapshot_waiting_token_counts_ahead_and_eta(
    db, patient_with_consent, doctor
):
    patient, _user = patient_with_consent
    session = await _make_session(db, doctor, current_serving_token=1)

    ahead_of_you = Appointment(
        patient_id=patient.id, doctor_id=doctor.id, session_id=session.id,
        hospital_id=doctor.hospital_id, type=AppointmentType.opd, status=AppointmentStatus.waiting,
        appointment_date=dt.date.today(), appointment_time=dt.time(9, 0), token_number=2,
    )
    you = Appointment(
        patient_id=patient.id, doctor_id=doctor.id, session_id=session.id,
        hospital_id=doctor.hospital_id, type=AppointmentType.opd, status=AppointmentStatus.waiting,
        appointment_date=dt.date.today(), appointment_time=dt.time(9, 10), token_number=3,
        estimated_visit_time=dt.datetime.now(dt.timezone.utc) + dt.timedelta(minutes=15),
    )
    db.add_all([ahead_of_you, you])
    await db.commit()

    snapshot = await opd_tracker_service.get_tracker_snapshot(you.id, db)
    assert snapshot["is_opd"] is True
    assert snapshot["token_number"] == 3
    assert snapshot["current_serving_token"] == 1
    assert snapshot["position_in_queue"] == 1
    assert snapshot["eta_minutes_remaining"] is not None
    assert snapshot["eta_minutes_remaining"] > 0
    assert snapshot["session_status"] == "ACTIVE"


@pytest.mark.asyncio
async def test_get_tracker_snapshot_in_consultation_has_no_queue_math(
    db, patient_with_consent, doctor
):
    patient, _user = patient_with_consent
    session = await _make_session(db, doctor, current_serving_token=5)

    appt = Appointment(
        patient_id=patient.id, doctor_id=doctor.id, session_id=session.id,
        hospital_id=doctor.hospital_id, type=AppointmentType.opd,
        status=AppointmentStatus.in_consultation,
        appointment_date=dt.date.today(), appointment_time=dt.time(9, 0), token_number=5,
    )
    db.add(appt)
    await db.commit()

    snapshot = await opd_tracker_service.get_tracker_snapshot(appt.id, db)
    assert snapshot["position_in_queue"] == 0
    assert snapshot["eta_minutes_remaining"] is None
