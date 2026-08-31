"""HR programme S2 — Attendance & Leave tests.

Covers the leave apply → approve workflow (balance deduction), attendance
recording, ESS reads, and role gating. Staff JWTs minted directly; each test
makes its own uniquely-slugged hospital + a user-linked employee.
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
    """A real hr_manager User — required because leave_requests.approver_id
    carries an FK to users.id (a random JWT sub would violate it)."""
    from app.models.user import User, UserRole

    u = User(mobile=None, email=f"hr-{uuid.uuid4().hex[:6]}@e.com", role=UserRole.hr_manager, is_active=True)
    db.add(u)
    await db.flush()
    return u.id


@pytest.fixture
async def linked_employee(db: AsyncSession):
    """A hospital + a User-linked Employee, returned as (user_id, employee_id, hospital_id)."""
    from app.models.employee import Employee, EmployeeStatus, EmploymentType
    from app.models.hospital import Hospital
    from app.models.user import User, UserRole

    h = Hospital(
        name_en="S2 Hospital", name_hi="x", slug=f"s2-{uuid.uuid4().hex[:8]}",
        city="Gorakhpur", phone="0551-0", emergency_phone="8127248127",
        total_beds=20, icu_beds=2, nabh_accredited=True, established_year=2012,
    )
    db.add(h)
    await db.flush()
    u = User(
        mobile=None, email=f"{uuid.uuid4().hex[:6]}@e.com",
        role=UserRole.employee, is_active=True,
    )
    db.add(u)
    await db.flush()
    emp = Employee(
        employee_code=f"S2-{uuid.uuid4().hex[:6]}", user_id=u.id, full_name="S2 Nurse",
        hospital_id=h.id, employment_type=EmploymentType.full_time, status=EmployeeStatus.active,
    )
    db.add(emp)
    await db.flush()
    return u.id, emp.id, h.id


async def _make_leave_type(client: httpx.AsyncClient, code: str = "CL") -> str:
    r = await client.post(
        "/api/hr/leave-types",
        json={"code": code, "name_en": "Casual Leave", "annual_quota": 12},
        headers=_auth("hr_manager"),
    )
    assert r.status_code in (201, 400)  # 400 if already exists in this session
    if r.status_code == 201:
        return r.json()["id"]
    # Already exists → fetch it.
    rl = await client.get("/api/hr/leave-types", headers=_auth("hr_manager"))
    return next(t["id"] for t in rl.json() if t["code"] == code)


async def test_leave_apply_approve_deducts_balance(
    client: httpx.AsyncClient, linked_employee, hr_user
) -> None:
    user_id, emp_id, _ = linked_employee
    lt_id = await _make_leave_type(client, f"C{uuid.uuid4().hex[:3].upper()}")

    # ESS: balances materialise from quota.
    rb = await client.get("/api/employee/me/leave/balances", headers=_auth("employee", user_id))
    assert rb.status_code == 200
    bal = next(b for b in rb.json() if b["leave_type_id"] == lt_id)
    assert bal["allocated"] == 12
    assert bal["used"] == 0

    # ESS: apply for 2 days.
    start = (date.today() + timedelta(days=5)).isoformat()
    end = (date.today() + timedelta(days=6)).isoformat()
    ra = await client.post(
        "/api/employee/me/leave/requests",
        json={"leave_type_id": lt_id, "start_date": start, "end_date": end, "reason": "trip"},
        headers=_auth("employee", user_id),
    )
    assert ra.status_code == 201, ra.text
    req = ra.json()
    assert req["days"] == 2
    assert req["status"] == "pending"

    # HR: appears in the pending queue.
    rq = await client.get("/api/hr/leave/requests?status=pending", headers=_auth("hr_manager"))
    assert any(r["id"] == req["id"] for r in rq.json())

    # HR: approve → balance used += 2.
    rd = await client.post(
        f"/api/hr/leave/requests/{req['id']}/decision",
        json={"action": "approve"},
        headers=_auth("hr_manager", hr_user),
    )
    assert rd.status_code == 200
    assert rd.json()["status"] == "approved"

    rb2 = await client.get("/api/employee/me/leave/balances", headers=_auth("employee", user_id))
    bal2 = next(b for b in rb2.json() if b["leave_type_id"] == lt_id)
    assert bal2["used"] == 2
    assert bal2["balance"] == 10


async def test_leave_insufficient_balance_blocks_approval(
    client: httpx.AsyncClient, linked_employee, hr_user
) -> None:
    user_id, _, _ = linked_employee
    # Tiny-quota leave type.
    r = await client.post(
        "/api/hr/leave-types",
        json={"code": f"X{uuid.uuid4().hex[:3].upper()}", "name_en": "Tiny", "annual_quota": 1},
        headers=_auth("hr_manager"),
    )
    lt_id = r.json()["id"]
    start = (date.today() + timedelta(days=3)).isoformat()
    end = (date.today() + timedelta(days=5)).isoformat()  # 3 days > quota 1
    ra = await client.post(
        "/api/employee/me/leave/requests",
        json={"leave_type_id": lt_id, "start_date": start, "end_date": end},
        headers=_auth("employee", user_id),
    )
    req_id = ra.json()["id"]
    rd = await client.post(
        f"/api/hr/leave/requests/{req_id}/decision",
        json={"action": "approve"},
        headers=_auth("hr_manager", hr_user),
    )
    assert rd.status_code == 400


async def test_attendance_record_and_ess_read(
    client: httpx.AsyncClient, linked_employee, hr_user
) -> None:
    user_id, emp_id, _ = linked_employee
    # marked_by is an FK to users.id, so the recorder must be a real user.
    r = await client.post(
        "/api/hr/attendance",
        json={"employee_id": str(emp_id), "date": date.today().isoformat(), "status": "present"},
        headers=_auth("hr_manager", hr_user),
    )
    assert r.status_code == 201, r.text

    re = await client.get("/api/employee/me/attendance", headers=_auth("employee", user_id))
    assert re.status_code == 200
    body = re.json()
    assert body["present"] >= 1
    assert any(rec["status"] == "present" for rec in body["records"])


async def test_attendance_invalid_status_rejected(
    client: httpx.AsyncClient, linked_employee
) -> None:
    _, emp_id, _ = linked_employee
    r = await client.post(
        "/api/hr/attendance",
        json={"employee_id": str(emp_id), "date": date.today().isoformat(), "status": "bogus"},
        headers=_auth("hr_manager"),
    )
    assert r.status_code == 400


async def test_role_gating(client: httpx.AsyncClient) -> None:
    # Non-HR cannot reach the approval queue.
    r = await client.get("/api/hr/leave/requests", headers=_auth("nurse"))
    assert r.status_code == 403
    # A patient cannot reach ESS leave.
    r = await client.get("/api/employee/me/leave/balances", headers=_auth("patient"))
    assert r.status_code == 403


async def test_shift_assign_and_roster(client: httpx.AsyncClient, linked_employee) -> None:
    user_id, emp_id, _ = linked_employee
    rs = await client.post(
        "/api/hr/shifts",
        json={"name_en": "Morning", "start_time": "08:00:00", "end_time": "16:00:00"},
        headers=_auth("hr_manager"),
    )
    assert rs.status_code == 201
    shift_id = rs.json()["id"]

    ra = await client.post(
        "/api/hr/shift-assignments",
        json={"employee_id": str(emp_id), "shift_id": shift_id, "date": date.today().isoformat()},
        headers=_auth("hr_manager"),
    )
    assert ra.status_code == 201

    rr = await client.get("/api/employee/me/roster", headers=_auth("employee", user_id))
    assert rr.status_code == 200
    assert any(a["shift_id"] == shift_id for a in rr.json())
