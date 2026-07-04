"""Tests for the EDD (expected discharge date) queue + reminder job, and
the Phase-3 additions to the IPD command-centre analytics (census, ALOS).
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import pytest
from jose import jwt
from sqlalchemy import select

from app.config import settings
from app.models.ipd import Bed, Ward, WardType
from app.models.notification import Notification, NotificationEventType
from app.services import ipd_analytics_service, ipd_service
from app.tasks.ipd_edd_reminder import _remind


def _doctor_auth(doctor_id: uuid.UUID) -> dict[str, str]:
    token = jwt.encode(
        {"sub": str(uuid.uuid4()), "role": "doctor", "doctor_id": str(doctor_id)},
        settings.JWT_SECRET,
        algorithm=settings.JWT_ALGORITHM,
    )
    return {"Authorization": f"Bearer {token}"}


def _auth(role: str) -> dict[str, str]:
    token = jwt.encode(
        {"sub": str(uuid.uuid4()), "role": role},
        settings.JWT_SECRET,
        algorithm=settings.JWT_ALGORITHM,
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
async def ward_with_bed(db, hospital):
    ward = Ward(
        hospital_id=hospital.id, code="EDD", name_en="EDD Ward", ward_type=WardType.general,
    )
    db.add(ward)
    await db.flush()
    bed = Bed(ward_id=ward.id, bed_number="E01")
    db.add(bed)
    await db.flush()
    return ward, bed


@pytest.fixture
async def admitted(db, patient_with_consent, hospital, ward_with_bed):
    patient, _user = patient_with_consent
    _ward, bed = ward_with_bed
    return await ipd_service.create_admission(
        db, patient_id=patient.id, bed_id=bed.id, hospital_id=hospital.id,
    )


@pytest.mark.asyncio
async def test_doctor_sets_edd(client, db, doctor, admitted):
    edd = (datetime.now(timezone.utc) + timedelta(days=3)).isoformat()
    resp = await client.patch(
        f"/api/ipd/admissions/{admitted['id']}/edd",
        json={"expected_discharge_at": edd},
        headers=_doctor_auth(doctor.id),
    )
    assert resp.status_code == 200, resp.text
    assert resp.json()["expected_discharge_at"] is not None


@pytest.mark.asyncio
async def test_set_edd_requires_doctor_role(client, admitted):
    resp = await client.patch(
        f"/api/ipd/admissions/{admitted['id']}/edd",
        json={"expected_discharge_at": datetime.now(timezone.utc).isoformat()},
        headers=_auth("nurse"),
    )
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_dashboard_reports_census_and_alos(db, patient_with_consent, hospital, ward_with_bed):
    patient, _user = patient_with_consent
    _ward, bed = ward_with_bed
    adm = await ipd_service.create_admission(
        db, patient_id=patient.id, bed_id=bed.id, hospital_id=hospital.id,
    )
    board = await ipd_analytics_service.dashboard(db, hospital_id=hospital.id)
    assert board["census"] == 1
    assert board["alos_days"] == 0.0

    await ipd_service.discharge_admission(db, adm["id"])
    board = await ipd_analytics_service.dashboard(db, hospital_id=hospital.id)
    assert board["census"] == 0
    assert board["alos_days"] >= 0.0


@pytest.mark.asyncio
async def test_edd_reminder_notifies_coordinators_once_per_day(db, admitted):
    from app.models.user import User, UserRole

    coordinator = User(
        mobile=None, email=f"coord-{uuid.uuid4().hex[:6]}@e.com",
        role=UserRole.ipd_coordinator, is_active=True,
    )
    db.add(coordinator)
    await db.flush()

    await ipd_service.set_expected_discharge(
        db, admitted["id"], datetime.now(timezone.utc)
    )
    await db.commit()

    await _remind()
    notifs = (
        await db.execute(
            select(Notification).where(
                Notification.event_type == NotificationEventType.ipd_edd_reminder,
                Notification.user_id == coordinator.id,
            )
        )
    ).scalars().all()
    assert len(notifs) == 1

    await _remind()  # re-run — must not double-notify for the same day
    notifs_again = (
        await db.execute(
            select(Notification).where(
                Notification.event_type == NotificationEventType.ipd_edd_reminder,
                Notification.user_id == coordinator.id,
            )
        )
    ).scalars().all()
    assert len(notifs_again) == 1
