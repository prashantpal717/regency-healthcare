"""HR programme S3 — Payroll engine tests.

Covers salary structure creation, a payroll run that consumes attendance for
LOP, finalisation gating ESS visibility, payslip detail, duplicate-run
rejection, and role gating. Staff JWTs minted directly; the payroll
``created_by`` needs a real user (FK), so a payroll_admin user is seeded.
"""

from __future__ import annotations

import calendar
import uuid
from datetime import date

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
async def payroll_user(db: AsyncSession):
    from app.models.user import User, UserRole

    u = User(
        mobile=None,
        email=f"pay-{uuid.uuid4().hex[:6]}@e.com",
        role=UserRole.payroll_admin,
        is_active=True,
    )
    db.add(u)
    await db.flush()
    return u.id


@pytest.fixture
async def linked_employee(db: AsyncSession):
    from app.models.employee import Employee, EmployeeStatus, EmploymentType
    from app.models.hospital import Hospital
    from app.models.user import User, UserRole

    h = Hospital(
        name_en="S3 Hospital",
        name_hi="x",
        slug=f"s3-{uuid.uuid4().hex[:8]}",
        city="Kanpur",
        phone="1",
        emergency_phone="8127248127",
        total_beds=10,
        icu_beds=1,
        nabh_accredited=True,
        established_year=2010,
    )
    db.add(h)
    await db.flush()
    u = User(
        mobile=None, email=f"{uuid.uuid4().hex[:6]}@e.com", role=UserRole.employee, is_active=True
    )
    db.add(u)
    await db.flush()
    emp = Employee(
        employee_code=f"S3-{uuid.uuid4().hex[:6]}",
        user_id=u.id,
        full_name="Payroll Nurse",
        hospital_id=h.id,
        employment_type=EmploymentType.full_time,
        status=EmployeeStatus.active,
    )
    db.add(emp)
    await db.flush()
    return u.id, emp.id, h.id


def _structure_payload(employee_id: uuid.UUID) -> dict:
    return {
        "employee_id": str(employee_id),
        "name": "Default",
        "ctc_monthly_paise": 3500000,
        "components": [
            {
                "code": "BASIC",
                "name_en": "Basic",
                "component_type": "earning",
                "calc_type": "fixed",
                "amount_paise": 2000000,
                "sequence": 1,
            },
            {
                "code": "HRA",
                "name_en": "HRA",
                "component_type": "earning",
                "calc_type": "percent_of_basic",
                "percent": 40,
                "sequence": 2,
            },
            {
                "code": "PF",
                "name_en": "PF",
                "component_type": "deduction",
                "calc_type": "percent_of_basic",
                "percent": 12,
                "sequence": 3,
            },
        ],
    }


async def test_create_structure(client: httpx.AsyncClient, linked_employee, payroll_user) -> None:
    _, emp_id, _ = linked_employee
    r = await client.post(
        "/api/hr/payroll/structures",
        json=_structure_payload(emp_id),
        headers=_auth("payroll_admin", payroll_user),
    )
    assert r.status_code == 201, r.text
    body = r.json()
    assert len(body["components"]) == 3
    assert {c["code"] for c in body["components"]} == {"BASIC", "HRA", "PF"}


async def test_run_payroll_consumes_lop_and_finalise_gates_ess(
    client: httpx.AsyncClient, linked_employee, payroll_user, db: AsyncSession
) -> None:
    user_id, emp_id, _ = linked_employee
    await client.post(
        "/api/hr/payroll/structures",
        json=_structure_payload(emp_id),
        headers=_auth("payroll_admin", payroll_user),
    )

    # Two absent days this month → LOP = 2.
    from app.models.attendance import AttendanceRecord, AttendanceStatus

    today = date.today()
    for day in (1, 2):
        db.add(
            AttendanceRecord(
                employee_id=emp_id,
                date=date(today.year, today.month, day),
                status=AttendanceStatus.absent,
            )
        )
    await db.flush()

    # Run payroll for this month.
    r = await client.post(
        "/api/hr/payroll/runs",
        json={"period_month": today.month, "period_year": today.year},
        headers=_auth("payroll_admin", payroll_user),
    )
    assert r.status_code == 201, r.text
    run = r.json()
    assert run["employee_count"] >= 1
    run_id = run["id"]

    # ESS sees nothing until the run is finalised.
    pre = await client.get("/api/employee/me/payslips", headers=_auth("employee", user_id))
    assert pre.status_code == 200
    assert pre.json() == []

    # Payslip in the run reflects LOP.
    slips = await client.get(
        f"/api/hr/payroll/runs/{run_id}/payslips", headers=_auth("payroll_admin", payroll_user)
    )
    mine = next(s for s in slips.json() if s["employee_id"] == str(emp_id))
    total_days = calendar.monthrange(today.year, today.month)[1]
    assert mine["lop_days"] == 2
    assert mine["paid_days"] == total_days - 2
    assert mine["net_paise"] == mine["gross_paise"] - mine["deductions_paise"]

    # Finalise → ESS now sees it.
    fin = await client.post(
        f"/api/hr/payroll/runs/{run_id}/finalise", headers=_auth("payroll_admin", payroll_user)
    )
    assert fin.status_code == 200
    assert fin.json()["status"] == "finalised"

    post = await client.get("/api/employee/me/payslips", headers=_auth("employee", user_id))
    assert len(post.json()) == 1

    # Detail carries line items.
    detail = await client.get(
        f"/api/employee/me/payslips/{mine['id']}", headers=_auth("employee", user_id)
    )
    assert detail.status_code == 200
    assert len(detail.json()["earnings"]) >= 2
    assert len(detail.json()["deductions"]) >= 1


async def test_duplicate_run_rejected(
    client: httpx.AsyncClient, linked_employee, payroll_user
) -> None:
    _, emp_id, _ = linked_employee
    await client.post(
        "/api/hr/payroll/structures",
        json=_structure_payload(emp_id),
        headers=_auth("payroll_admin", payroll_user),
    )
    body = {"period_month": 3, "period_year": 2099}
    r1 = await client.post(
        "/api/hr/payroll/runs", json=body, headers=_auth("payroll_admin", payroll_user)
    )
    assert r1.status_code == 201
    r2 = await client.post(
        "/api/hr/payroll/runs", json=body, headers=_auth("payroll_admin", payroll_user)
    )
    assert r2.status_code == 400


async def test_role_gating(client: httpx.AsyncClient) -> None:
    # hr_manager is NOT a payroll role.
    r = await client.get("/api/hr/payroll/ping", headers=_auth("hr_manager"))
    assert r.status_code == 403
    r = await client.get("/api/hr/payroll/ping", headers=_auth("payroll_admin"))
    assert r.status_code == 200
