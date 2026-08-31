"""HR programme P3.S4 — Locum / contract clinician tests.

Covers the engagement lifecycle (propose → activate → complete), the credential
gate that blocks activation of an un-credentialed locum, per-session pay
compute (rate × units, and the fixed-fee case), and role gating.
"""
from __future__ import annotations

import uuid
from datetime import date, timedelta

import httpx
import pytest
from jose import jwt
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings


def _auth(role: str, user_id: uuid.UUID | None = None) -> dict[str, str]:
    token = jwt.encode(
        {"sub": str(user_id or uuid.uuid4()), "role": role},
        settings.JWT_SECRET,
        algorithm=settings.JWT_ALGORITHM,
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
async def hr_user(db: AsyncSession):
    from app.models.user import User, UserRole

    u = User(mobile=None, email=f"hr-{uuid.uuid4().hex[:6]}@e.com", role=UserRole.hr_manager, is_active=True)
    db.add(u)
    await db.flush()
    return u.id


@pytest.fixture
async def locum_emp(db: AsyncSession):
    """A hospital + a locum-type Employee. Returns (employee_id, hospital_id)."""
    from app.models.employee import Employee, EmployeeStatus, EmploymentType
    from app.models.hospital import Hospital

    h = Hospital(
        name_en="Locum Hospital", name_hi="x", slug=f"lh-{uuid.uuid4().hex[:8]}",
        city="Gorakhpur", phone="0551-0", emergency_phone="8127248127",
        total_beds=20, icu_beds=2, nabh_accredited=True, established_year=2013,
    )
    db.add(h)
    await db.flush()
    emp = Employee(
        employee_code=f"LOC-{uuid.uuid4().hex[:6]}", full_name="Dr Locum",
        hospital_id=h.id, employment_type=EmploymentType.locum, status=EmployeeStatus.active,
    )
    db.add(emp)
    await db.flush()
    return emp.id, h.id


async def _credential(client: httpx.AsyncClient, emp_id, hr_user) -> None:
    """Open + verify a credentialing dossier for the locum (HITL)."""
    ro = await client.post(
        "/api/hr/credentialing/records",
        json={"employee_id": str(emp_id)},
        headers=_auth("hr_manager", hr_user),
    )
    await client.post(
        f"/api/hr/credentialing/records/{ro.json()['id']}/decision",
        json={"action": "verify"},
        headers=_auth("hr_manager", hr_user),
    )


async def test_engagement_activation_gated_on_credentialing(
    client: httpx.AsyncClient, locum_emp, hr_user
) -> None:
    emp_id, _ = locum_emp
    today = date.today().isoformat()
    r = await client.post(
        "/api/hr/locum/engagements",
        json={"employee_id": str(emp_id), "agency": "MedStaff", "start_date": today,
              "rate_basis": "per_shift", "rate_paise": 800000},
        headers=_auth("hr_manager", hr_user),
    )
    assert r.status_code == 201, r.text
    eng_id = r.json()["id"]
    assert r.json()["status"] == "proposed"
    assert r.json()["credentialed"] is False

    # Activation blocked without a verified credentialing record.
    blocked = await client.post(
        f"/api/hr/locum/engagements/{eng_id}/decision",
        json={"action": "activate"},
        headers=_auth("hr_manager", hr_user),
    )
    assert blocked.status_code == 400

    # Credential the locum → activation succeeds.
    await _credential(client, emp_id, hr_user)
    ok = await client.post(
        f"/api/hr/locum/engagements/{eng_id}/decision",
        json={"action": "activate"},
        headers=_auth("hr_manager", hr_user),
    )
    assert ok.status_code == 200, ok.text
    assert ok.json()["status"] == "active"
    assert ok.json()["credentialed"] is True
    assert ok.json()["activated_at"] is not None


async def test_sessions_pay_compute_and_complete(
    client: httpx.AsyncClient, locum_emp, hr_user
) -> None:
    emp_id, _ = locum_emp
    today = date.today()
    await _credential(client, emp_id, hr_user)
    r = await client.post(
        "/api/hr/locum/engagements",
        json={"employee_id": str(emp_id), "start_date": today.isoformat(),
              "rate_basis": "per_hour", "rate_paise": 50000},  # ₹500/hr
        headers=_auth("hr_manager", hr_user),
    )
    eng_id = r.json()["id"]
    await client.post(
        f"/api/hr/locum/engagements/{eng_id}/decision",
        json={"action": "activate"}, headers=_auth("hr_manager", hr_user),
    )

    # Log two sessions: 6h and 8h → 300000 + 400000 = 700000 paise.
    for d, hours in ((today, 6.0), (today - timedelta(days=1), 8.0)):
        rs = await client.post(
            f"/api/hr/locum/engagements/{eng_id}/sessions",
            json={"date": d.isoformat(), "units": hours},
            headers=_auth("hr_manager", hr_user),
        )
        assert rs.status_code == 201, rs.text
    s6 = 50000 * 6
    detail = await client.get(
        f"/api/hr/locum/engagements/{eng_id}", headers=_auth("hr_manager", hr_user)
    )
    body = detail.json()
    assert body["sessions_count"] == 2
    assert body["total_payable_paise"] == 50000 * 6 + 50000 * 8
    assert body["unpaid_paise"] == body["total_payable_paise"]

    # Pay one session → unpaid drops.
    sess_id = next(s["id"] for s in body["sessions"] if s["amount_paise"] == s6)
    await client.post(f"/api/hr/locum/sessions/{sess_id}/pay", headers=_auth("hr_manager", hr_user))
    detail2 = await client.get(
        f"/api/hr/locum/engagements/{eng_id}", headers=_auth("hr_manager", hr_user)
    )
    assert detail2.json()["unpaid_paise"] == 50000 * 8

    # Complete the engagement → no more sessions accepted.
    await client.post(
        f"/api/hr/locum/engagements/{eng_id}/decision",
        json={"action": "complete"}, headers=_auth("hr_manager", hr_user),
    )
    late = await client.post(
        f"/api/hr/locum/engagements/{eng_id}/sessions",
        json={"date": today.isoformat(), "units": 1},
        headers=_auth("hr_manager", hr_user),
    )
    assert late.status_code == 400


async def test_fixed_fee_books_flat_amount(client: httpx.AsyncClient, locum_emp, hr_user) -> None:
    emp_id, _ = locum_emp
    today = date.today().isoformat()
    await _credential(client, emp_id, hr_user)
    r = await client.post(
        "/api/hr/locum/engagements",
        json={"employee_id": str(emp_id), "start_date": today,
              "rate_basis": "fixed", "rate_paise": 2500000},
        headers=_auth("hr_manager", hr_user),
    )
    eng_id = r.json()["id"]
    await client.post(
        f"/api/hr/locum/engagements/{eng_id}/decision",
        json={"action": "activate"}, headers=_auth("hr_manager", hr_user),
    )
    rs = await client.post(
        f"/api/hr/locum/engagements/{eng_id}/sessions",
        json={"date": today, "units": 3},  # units ignored for fixed
        headers=_auth("hr_manager", hr_user),
    )
    assert rs.json()["amount_paise"] == 2500000


async def test_role_gating(client: httpx.AsyncClient) -> None:
    assert (await client.get("/api/hr/locum/engagements", headers=_auth("nurse"))).status_code == 403
    assert (await client.get("/api/employee/me/locum", headers=_auth("patient"))).status_code == 403
