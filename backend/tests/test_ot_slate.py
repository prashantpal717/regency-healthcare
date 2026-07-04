"""Tests for the slim OT (operation theatre) slate (IPD portal Phase 3, D8).

Covers: booking a theatre slot for an admitted patient, the double-booking
guard rail, the status state machine (scheduled → in_progress → completed
| cancelled), and the doctor rounding-list scoping (a surgeon may only
filter bookings by their own doctor_id).
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from jose import jwt

from app.config import settings
from app.models.ipd import Bed, Ward, WardType
from app.models.ot import OtTheatre
from app.services import ipd_service, ot_service


def _auth(role: str, user_id: uuid.UUID | None = None, **claims) -> dict[str, str]:
    payload = {"sub": str(user_id or uuid.uuid4()), "role": role, **claims}
    token = jwt.encode(payload, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
async def ipd_user(db):
    """A real ``ipd_coordinator`` User so ``created_by`` stays a valid FK."""
    from app.models.user import User, UserRole

    u = User(
        mobile=None, email=f"ot-{uuid.uuid4().hex[:6]}@e.com",
        role=UserRole.ipd_coordinator, is_active=True,
    )
    db.add(u)
    await db.flush()
    return u


@pytest.fixture
async def theatre(db, hospital):
    t = OtTheatre(hospital_id=hospital.id, code="OT-1", name_en="Theatre 1")
    db.add(t)
    await db.flush()
    return t


@pytest.fixture
async def admitted(db, patient_with_consent, hospital):
    patient, _user = patient_with_consent
    ward = Ward(hospital_id=hospital.id, code="OTW", name_en="OT Ward", ward_type=WardType.general)
    db.add(ward)
    await db.flush()
    bed = Bed(ward_id=ward.id, bed_number="O01")
    db.add(bed)
    await db.flush()
    return await ipd_service.create_admission(
        db, patient_id=patient.id, bed_id=bed.id, hospital_id=hospital.id,
    )


@pytest.mark.asyncio
async def test_create_booking_and_transition_lifecycle(client, admitted, theatre, doctor, ipd_user):
    start = datetime.now(timezone.utc) + timedelta(days=1)
    resp = await client.post(
        "/api/ot/bookings",
        json={
            "admission_id": str(admitted["id"]),
            "theatre_id": str(theatre.id),
            "surgeon_id": str(doctor.id),
            "procedure_name": "Appendectomy",
            "scheduled_start": start.isoformat(),
            "scheduled_end": (start + timedelta(hours=2)).isoformat(),
        },
        headers=_auth("ipd_coordinator", ipd_user.id),
    )
    assert resp.status_code == 201, resp.text
    booking_id = resp.json()["id"]
    assert resp.json()["status"] == "scheduled"

    started = await client.patch(
        f"/api/ot/bookings/{booking_id}/status",
        json={"status": "in_progress"},
        headers=_auth("ipd_coordinator", ipd_user.id),
    )
    assert started.json()["status"] == "in_progress"

    done = await client.patch(
        f"/api/ot/bookings/{booking_id}/status",
        json={"status": "completed"},
        headers=_auth("ipd_coordinator", ipd_user.id),
    )
    assert done.json()["status"] == "completed"

    # Terminal — cannot move a completed booking anywhere.
    blocked = await client.patch(
        f"/api/ot/bookings/{booking_id}/status",
        json={"status": "cancelled"},
        headers=_auth("ipd_coordinator", ipd_user.id),
    )
    assert blocked.status_code == 400


@pytest.mark.asyncio
async def test_overlapping_booking_rejected(db, admitted, theatre, doctor):
    start = datetime.now(timezone.utc) + timedelta(days=1)
    await ot_service.create_booking(
        db, admission_id=admitted["id"], theatre_id=theatre.id, surgeon_id=doctor.id,
        procedure_name="Appendectomy", scheduled_start=start,
        scheduled_end=start + timedelta(hours=2),
    )
    with pytest.raises(ValueError, match="overlapping"):
        await ot_service.create_booking(
            db, admission_id=admitted["id"], theatre_id=theatre.id, surgeon_id=doctor.id,
            procedure_name="Hernia repair", scheduled_start=start + timedelta(hours=1),
            scheduled_end=start + timedelta(hours=3),
        )


@pytest.mark.asyncio
async def test_doctor_can_only_filter_own_bookings(client, admitted, theatre, doctor):
    other_doctor_id = uuid.uuid4()
    resp = await client.get(
        f"/api/ot/bookings?surgeon_id={other_doctor_id}",
        headers=_auth("doctor", doctor_id=str(doctor.id)),
    )
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_doctor_can_view_own_rounding_list(client, admitted, theatre, doctor, ipd_user):
    start = datetime.now(timezone.utc) + timedelta(days=1)
    await client.post(
        "/api/ot/bookings",
        json={
            "admission_id": str(admitted["id"]),
            "theatre_id": str(theatre.id),
            "surgeon_id": str(doctor.id),
            "procedure_name": "Appendectomy",
            "scheduled_start": start.isoformat(),
            "scheduled_end": (start + timedelta(hours=2)).isoformat(),
        },
        headers=_auth("ipd_coordinator", ipd_user.id),
    )
    resp = await client.get(
        f"/api/ot/bookings?surgeon_id={doctor.id}",
        headers=_auth("doctor", doctor_id=str(doctor.id)),
    )
    assert resp.status_code == 200, resp.text
    assert len(resp.json()) == 1
