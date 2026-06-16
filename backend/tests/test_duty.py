"""HR programme P3.S3 — On-call duty & CME/CPD tests.

Covers the on-call rota (assign + reassign + ESS read) and CME tracking
(log + credit summary crossing the renewal threshold, eligible flip).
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
async def setup(db: AsyncSession):
    """Hospital + ICU department + a User-linked clinician.

    Returns (user_id, employee_id, department_id)."""
    from app.models.employee import Department, Employee, EmployeeStatus, EmploymentType
    from app.models.hospital import Hospital
    from app.models.user import User, UserRole

    h = Hospital(
        name_en="Duty Hospital", name_hi="x", slug=f"dh-{uuid.uuid4().hex[:8]}",
        city="Lucknow", phone="0522-0", emergency_phone="9228052805",
        total_beds=30, icu_beds=4, nabh_accredited=True, established_year=2011,
    )
    db.add(h)
    await db.flush()
    dept = Department(hospital_id=h.id, name_en="ICU")
    db.add(dept)
    u = User(mobile=None, email=f"{uuid.uuid4().hex[:6]}@e.com", role=UserRole.employee, is_active=True)
    db.add(u)
    await db.flush()
    emp = Employee(
        employee_code=f"DT-{uuid.uuid4().hex[:6]}", user_id=u.id, full_name="Dr Duty",
        hospital_id=h.id, employment_type=EmploymentType.consultant, status=EmployeeStatus.active,
    )
    db.add(emp)
    await db.flush()
    return u.id, emp.id, dept.id


async def test_oncall_assign_reassign_and_ess(client: httpx.AsyncClient, setup, hr_user) -> None:
    user_id, emp_id, dept_id = setup
    today = date.today().isoformat()
    r = await client.post(
        "/api/hr/oncall",
        json={"department_id": str(dept_id), "employee_id": str(emp_id), "date": today,
              "role": "primary", "contact_phone": "9000000000"},
        headers=_auth("hr_manager", hr_user),
    )
    assert r.status_code == 201, r.text
    assert r.json()["role"] == "primary"

    # Re-posting the same dept+date+role reassigns in place (unique constraint).
    r2 = await client.post(
        "/api/hr/oncall",
        json={"department_id": str(dept_id), "employee_id": str(emp_id), "date": today,
              "role": "primary", "contact_phone": "9111111111"},
        headers=_auth("hr_manager", hr_user),
    )
    assert r2.status_code == 201
    rl = await client.get(
        f"/api/hr/oncall?department_id={dept_id}&date={today}", headers=_auth("hr_manager", hr_user)
    )
    assert len(rl.json()) == 1
    assert rl.json()[0]["contact_phone"] == "9111111111"

    # ESS: the clinician sees their own on-call slot.
    me = await client.get("/api/employee/me/oncall", headers=_auth("employee", user_id))
    assert me.status_code == 200
    assert any(o["department_id"] == str(dept_id) for o in me.json())


async def test_oncall_invalid_role_rejected(client: httpx.AsyncClient, setup, hr_user) -> None:
    _, emp_id, dept_id = setup
    r = await client.post(
        "/api/hr/oncall",
        json={"department_id": str(dept_id), "employee_id": str(emp_id),
              "date": date.today().isoformat(), "role": "bogus"},
        headers=_auth("hr_manager", hr_user),
    )
    assert r.status_code == 400


async def test_cme_log_and_summary_eligibility(client: httpx.AsyncClient, setup, hr_user) -> None:
    user_id, emp_id, _ = setup
    # Two activities below the default 30-credit target → not eligible.
    for title, credits in (("Cardiology Update", 10), ("Sepsis Workshop", 8)):
        rc = await client.post(
            "/api/hr/cme",
            json={"employee_id": str(emp_id), "title": title, "category": "conference",
                  "credits": credits, "activity_date": date.today().isoformat()},
            headers=_auth("hr_manager", hr_user),
        )
        assert rc.status_code == 201, rc.text

    s1 = await client.get(f"/api/hr/cme/summary/{emp_id}", headers=_auth("hr_manager", hr_user))
    assert s1.status_code == 200
    body = s1.json()
    assert body["total_credits"] == 18
    assert body["eligible"] is False
    assert body["shortfall"] == 12

    # Add enough to clear the target → eligible.
    await client.post(
        "/api/hr/cme",
        json={"employee_id": str(emp_id), "title": "Ethics Online", "category": "online",
              "credits": 15, "activity_date": date.today().isoformat()},
        headers=_auth("hr_manager", hr_user),
    )
    s2 = await client.get(f"/api/hr/cme/summary/{emp_id}", headers=_auth("hr_manager", hr_user))
    assert s2.json()["total_credits"] == 33
    assert s2.json()["eligible"] is True
    assert s2.json()["shortfall"] == 0

    # ESS summary for the clinician.
    me = await client.get("/api/employee/me/cme", headers=_auth("employee", user_id))
    assert me.status_code == 200
    assert me.json()["eligible"] is True


async def test_cme_window_excludes_old_activity(client: httpx.AsyncClient, setup, hr_user) -> None:
    _, emp_id, _ = setup
    old = (date.today() - timedelta(days=400)).isoformat()  # outside 365-day window
    await client.post(
        "/api/hr/cme",
        json={"employee_id": str(emp_id), "title": "Old Course", "category": "online",
              "credits": 50, "activity_date": old},
        headers=_auth("hr_manager", hr_user),
    )
    s = await client.get(f"/api/hr/cme/summary/{emp_id}", headers=_auth("hr_manager", hr_user))
    assert s.json()["total_credits"] == 0  # the stale activity does not count


async def test_role_gating(client: httpx.AsyncClient) -> None:
    assert (await client.get("/api/hr/oncall", headers=_auth("nurse"))).status_code == 403
    assert (await client.get("/api/hr/cme", headers=_auth("patient"))).status_code == 403
    assert (await client.get("/api/employee/me/cme", headers=_auth("patient"))).status_code == 403
