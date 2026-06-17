"""HR programme P3.S5 — HR alerts & notifications tests.

Covers the daily scanner (`app/tasks/hr_alerts.py`) — licence-expiry status
transitions + notifications, credentialing/privilege expiry flips + notices,
CME-shortfall nudge with its repeat-guard — and the event-driven notifications
emitted on a leave decision and a payroll finalise.
"""
from __future__ import annotations

import uuid
from datetime import date, timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.notification import Notification, NotificationEventType


async def _notifs(db: AsyncSession, user_id, event_type=None) -> list[Notification]:
    q = select(Notification).where(Notification.user_id == user_id)
    if event_type:
        q = q.where(Notification.event_type == event_type)
    return list((await db.execute(q)).scalars().all())


@pytest.fixture
async def staff(db: AsyncSession):
    """A hospital + a User-linked Employee. Returns (user_id, employee_id, hospital_id)."""
    from app.models.employee import Employee, EmployeeStatus, EmploymentType
    from app.models.hospital import Hospital
    from app.models.user import User, UserRole

    h = Hospital(
        name_en="Alert Hospital", name_hi="x", slug=f"ah-{uuid.uuid4().hex[:8]}",
        city="Kanpur", phone="0512-0", emergency_phone="9228052805",
        total_beds=20, icu_beds=2, nabh_accredited=True, established_year=2014,
    )
    db.add(h)
    await db.flush()
    u = User(mobile=None, email=f"{uuid.uuid4().hex[:6]}@e.com", role=UserRole.employee, is_active=True)
    db.add(u)
    await db.flush()
    emp = Employee(
        employee_code=f"AL-{uuid.uuid4().hex[:6]}", user_id=u.id, full_name="Alert Clinician",
        hospital_id=h.id, employment_type=EmploymentType.consultant, status=EmployeeStatus.active,
    )
    db.add(emp)
    await db.flush()
    return u.id, emp.id, h.id


async def test_license_expiry_transition_and_notify(db: AsyncSession, staff) -> None:
    from app.models.employee import EmployeeLicense, LicenseStatus, LicenseType
    from app.tasks.hr_alerts import _scan_license_expiry

    user_id, emp_id, _ = staff
    # One expiring-soon (20d) + one already expired (-5d), both 'active'.
    soon = EmployeeLicense(
        employee_id=emp_id, license_type=LicenseType.nmc, status=LicenseStatus.active,
        expires_on=date.today() + timedelta(days=20),
    )
    past = EmployeeLicense(
        employee_id=emp_id, license_type=LicenseType.state_medical_council, status=LicenseStatus.active,
        expires_on=date.today() - timedelta(days=5),
    )
    db.add_all([soon, past])
    await db.flush()

    sent = await _scan_license_expiry(db)
    await db.commit()
    assert sent == 2
    await db.refresh(soon)
    await db.refresh(past)
    assert soon.status == LicenseStatus.expiring_soon
    assert past.status == LicenseStatus.expired
    events = {n.event_type for n in await _notifs(db, user_id)}
    assert NotificationEventType.license_expiring in events
    assert NotificationEventType.license_expired in events

    # Idempotent: a second scan makes no new transitions → no new notifications.
    sent2 = await _scan_license_expiry(db)
    await db.commit()
    assert sent2 == 0
    assert len(await _notifs(db, user_id)) == 2


async def test_credentialing_expiry_flip_and_notify(db: AsyncSession, staff) -> None:
    from app.models.credentialing import (
        ClinicalPrivilege,
        CredentialingRecord,
        CredentialingStatus,
        GrantStatus,
        PrivilegeCategory,
        PrivilegeGrant,
    )
    from app.tasks.hr_alerts import _scan_credentialing

    user_id, emp_id, _ = staff
    rec = CredentialingRecord(
        employee_id=emp_id, status=CredentialingStatus.verified,
        valid_until=date.today() - timedelta(days=1),
    )
    priv = ClinicalPrivilege(code=f"P-{uuid.uuid4().hex[:5].upper()}", name_en="X", category=PrivilegeCategory.surgical)
    db.add_all([rec, priv])
    await db.flush()
    grant = PrivilegeGrant(
        employee_id=emp_id, privilege_id=priv.id, status=GrantStatus.granted,
        expires_on=date.today() - timedelta(days=1),
    )
    db.add(grant)
    await db.flush()

    sent = await _scan_credentialing(db)
    await db.commit()
    assert sent == 2
    await db.refresh(rec)
    await db.refresh(grant)
    assert rec.status == CredentialingStatus.expired
    assert grant.status == GrantStatus.expired
    events = {n.event_type for n in await _notifs(db, user_id)}
    assert NotificationEventType.credentialing_due in events
    assert NotificationEventType.privilege_expiring in events


async def test_cme_shortfall_notify_with_repeat_guard(db: AsyncSession, staff) -> None:
    from app.models.employee import EmployeeLicense, LicenseType
    from app.tasks.hr_alerts import _scan_cme_shortfall

    user_id, emp_id, _ = staff
    # A clinician (has a licence) with no CME → below the target.
    db.add(EmployeeLicense(employee_id=emp_id, license_type=LicenseType.nmc))
    await db.flush()

    sent = await _scan_cme_shortfall(db)
    await db.commit()
    assert sent == 1
    assert len(await _notifs(db, user_id, NotificationEventType.cme_shortfall)) == 1

    # Repeat guard: a second scan within the window sends nothing more.
    sent2 = await _scan_cme_shortfall(db)
    await db.commit()
    assert sent2 == 0
    assert len(await _notifs(db, user_id, NotificationEventType.cme_shortfall)) == 1


async def test_leave_decision_notifies_employee(client, db: AsyncSession, staff) -> None:
    """End-to-end: HR approves leave → the employee gets a leave_decided notice."""
    import httpx
    from jose import jwt

    from app.config import settings
    from app.models.user import User, UserRole

    user_id, emp_id, _ = staff
    hr = User(mobile=None, email=f"hr-{uuid.uuid4().hex[:6]}@e.com", role=UserRole.hr_manager, is_active=True)
    db.add(hr)
    await db.flush()

    def auth(role, uid):
        return {"Authorization": f"Bearer {jwt.encode({'sub': str(uid), 'role': role}, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)}"}

    assert isinstance(client, httpx.AsyncClient)
    lt = await client.post(
        "/api/hr/leave-types",
        json={"code": f"L{uuid.uuid4().hex[:3].upper()}", "name_en": "Casual", "annual_quota": 12},
        headers=auth("hr_manager", hr.id),
    )
    lt_id = lt.json()["id"]
    apply = await client.post(
        "/api/employee/me/leave/requests",
        json={"leave_type_id": lt_id,
              "start_date": (date.today() + timedelta(days=5)).isoformat(),
              "end_date": (date.today() + timedelta(days=6)).isoformat()},
        headers=auth("employee", user_id),
    )
    req_id = apply.json()["id"]
    decided = await client.post(
        f"/api/hr/leave/requests/{req_id}/decision",
        json={"action": "approve"}, headers=auth("hr_manager", hr.id),
    )
    assert decided.status_code == 200
    notes = await _notifs(db, user_id, NotificationEventType.leave_decided)
    assert len(notes) == 1
    assert "approved" in notes[0].message_en


async def test_ess_notifications_list_and_mark_read(client, db: AsyncSession, staff) -> None:
    """The signed-in employee reads + clears their own notifications (no userId)."""
    from jose import jwt

    from app.config import settings
    from app.services.notification_service import enqueue_notification

    user_id, _, _ = staff
    enqueue_notification(
        db, user_id=user_id, event_type="payslip_ready",
        title_en="Payslip ready", message_en="Your payslip for 05/2026 is available.",
        action_url="/employee/payslips",
    )
    await db.commit()

    headers = {"Authorization": f"Bearer {jwt.encode({'sub': str(user_id), 'role': 'employee'}, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)}"}
    listed = await client.get("/api/employee/me/notifications", headers=headers)
    assert listed.status_code == 200
    body = listed.json()
    assert body["unread_count"] == 1
    notif_id = body["notifications"][0]["id"]

    marked = await client.post(f"/api/employee/me/notifications/{notif_id}/read", headers=headers)
    assert marked.status_code == 200
    after = await client.get("/api/employee/me/notifications", headers=headers)
    assert after.json()["unread_count"] == 0

    # A patient cannot reach the ESS notifications surface.
    patient_h = {"Authorization": f"Bearer {jwt.encode({'sub': str(user_id), 'role': 'patient'}, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)}"}
    assert (await client.get("/api/employee/me/notifications", headers=patient_h)).status_code == 403
