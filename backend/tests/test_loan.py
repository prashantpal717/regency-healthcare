"""HR programme Phase 2 — Loan tests.

Covers the lifecycle (request → approve → disburse → repay → close), the
flat-interest EMI math + schedule generation, the cancel-ownership guard, state
guards, and the ESS / HR role gates.
"""
from __future__ import annotations

import uuid
from types import SimpleNamespace

import httpx
import pytest
from jose import jwt
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.services import loan_service as svc


def _auth(role: str, user_id: uuid.UUID | None = None) -> dict[str, str]:
    token = jwt.encode(
        {"sub": str(user_id or uuid.uuid4()), "role": role},
        settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM,
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
async def org(db: AsyncSession):
    from app.models.employee import Employee, EmployeeStatus, EmploymentType
    from app.models.hospital import Hospital
    from app.models.user import User, UserRole

    h = Hospital(
        name_en="Loan Hospital", name_hi="x", slug=f"loan-{uuid.uuid4().hex[:8]}",
        city="Kanpur", phone="0512-0", emergency_phone="9228052805",
        total_beds=20, icu_beds=2, nabh_accredited=True, established_year=2014,
    )
    db.add(h)
    await db.flush()
    eu = User(
        mobile=None, email=f"e-{uuid.uuid4().hex[:6]}@e.com",
        role=UserRole.employee, is_active=True,
    )
    hr = User(
        mobile=None, email=f"hr-{uuid.uuid4().hex[:6]}@e.com",
        role=UserRole.hr_manager, is_active=True,
    )
    db.add_all([eu, hr])
    await db.flush()
    emp = Employee(
        employee_code=f"LO-{uuid.uuid4().hex[:6]}", user_id=eu.id, full_name="Kiran Das",
        hospital_id=h.id, employment_type=EmploymentType.full_time, status=EmployeeStatus.active,
    )
    db.add(emp)
    await db.flush()
    return SimpleNamespace(emp_id=emp.id, emp_user=eu.id, hr_user=hr.id)


def _req(**over):
    base = {
        "loan_type": "salary_advance", "principal_paise": 1200000,
        "tenure_months": 6, "reason": "Advance",
    }
    base.update(over)
    return SimpleNamespace(**base)


def test_emi_math() -> None:
    # Zero-interest advance: 12,000 over 6 months → 2,000 EMI, no interest.
    total, emi = svc._compute_emi(1200000, 0.0, 6)
    assert total == 1200000
    assert emi == 200000
    # Flat 12% p.a. on 12,000 for 12 months → interest 1,440 → total 13,440 → EMI 1,120.
    total2, emi2 = svc._compute_emi(1200000, 12.0, 12)
    assert total2 == 1344000
    assert emi2 == 112000


async def test_full_lifecycle_zero_interest(db: AsyncSession, org) -> None:
    loan = await svc.request_loan(db, org.emp_user, _req())
    assert loan["status"] == "requested"

    approved = await svc.approve_loan(
        db, loan["id"],
        SimpleNamespace(interest_rate=None, tenure_months=None, note="OK"), org.hr_user,
    )
    assert approved["status"] == "approved"
    assert approved["emi_paise"] == 200000
    assert approved["total_payable_paise"] == 1200000

    disbursed = await svc.disburse_loan(db, loan["id"], org.hr_user)
    assert disbursed["status"] == "active"
    assert disbursed["outstanding_paise"] == 1200000
    assert len(disbursed["repayments"]) == 6
    # Schedule sums exactly to the total payable.
    assert sum(r["amount_paise"] for r in disbursed["repayments"]) == 1200000

    # Pay every instalment → loan closes, outstanding hits zero.
    state = disbursed
    for rep in disbursed["repayments"]:
        state = await svc.record_repayment(db, rep["id"], org.hr_user)
    assert state["status"] == "closed"
    assert state["outstanding_paise"] == 0


async def test_approve_with_interest_and_remainder(db: AsyncSession, org) -> None:
    # 10,000 @ 10% over 3 months → interest 250 → total 10,250 → EMI floor 3,416,
    # final instalment absorbs the remainder so the schedule still sums to total.
    loan = await svc.request_loan(db, org.emp_user, _req(principal_paise=1000000, tenure_months=3))
    approved = await svc.approve_loan(
        db, loan["id"],
        SimpleNamespace(interest_rate=10.0, tenure_months=None, note=None), org.hr_user,
    )
    assert approved["total_payable_paise"] == 1025000
    disbursed = await svc.disburse_loan(db, loan["id"], org.hr_user)
    amounts = [r["amount_paise"] for r in disbursed["repayments"]]
    assert sum(amounts) == 1025000
    assert amounts[-1] != amounts[0]  # final instalment carries the rounding remainder


async def test_cancel_ownership_guard(db: AsyncSession, org) -> None:
    from app.models.employee import Employee, EmployeeStatus, EmploymentType
    from app.models.user import User, UserRole

    loan = await svc.request_loan(db, org.emp_user, _req())
    other_u = User(
        mobile=None, email=f"o-{uuid.uuid4().hex[:6]}@e.com",
        role=UserRole.employee, is_active=True,
    )
    db.add(other_u)
    await db.flush()
    emp = await db.get(Employee, org.emp_id)
    db.add(Employee(
        employee_code=f"OT-{uuid.uuid4().hex[:6]}", user_id=other_u.id, full_name="Other",
        hospital_id=emp.hospital_id, employment_type=EmploymentType.full_time,
        status=EmployeeStatus.active,
    ))
    await db.flush()
    with pytest.raises(PermissionError):
        await svc.cancel_loan(db, other_u.id, loan["id"])


async def test_state_guards(db: AsyncSession, org) -> None:
    loan = await svc.request_loan(db, org.emp_user, _req())
    # Cannot disburse before approval.
    with pytest.raises(ValueError, match="not approved"):
        await svc.disburse_loan(db, loan["id"], org.hr_user)
    # Reject, then approving the rejected loan is blocked.
    await svc.reject_loan(db, loan["id"], "Not eligible", org.hr_user)
    with pytest.raises(ValueError, match="not awaiting approval"):
        await svc.approve_loan(
            db, loan["id"],
            SimpleNamespace(interest_rate=None, tenure_months=None, note=None), org.hr_user,
        )


async def test_role_gates(client: httpx.AsyncClient, org) -> None:
    assert (await client.get("/api/hr/loans", headers=_auth("patient"))).status_code == 403
    assert (await client.get(
        "/api/hr/loans", headers=_auth("hr_manager", org.hr_user)
    )).status_code == 200
    created = await client.post(
        "/api/employee/me/loans",
        json={"loan_type": "emergency", "principal_paise": 500000, "tenure_months": 5},
        headers=_auth("employee", org.emp_user),
    )
    assert created.status_code == 201
    assert created.json()["status"] == "requested"
