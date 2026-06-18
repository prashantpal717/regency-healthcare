"""HR programme Phase 2 — Reimbursement tests.

Covers the claim lifecycle (draft → submit → approve/reject → pay), the
submit-ownership guard, approving at a reduced amount, state guards, and the
ESS / HR role gates.
"""
from __future__ import annotations

import uuid
from datetime import date
from types import SimpleNamespace

import httpx
import pytest
from jose import jwt
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.services import reimbursement_service as svc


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
        name_en="Reim Hospital", name_hi="x", slug=f"reim-{uuid.uuid4().hex[:8]}",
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
        employee_code=f"RM-{uuid.uuid4().hex[:6]}", user_id=eu.id, full_name="Sunil Rao",
        hospital_id=h.id, employment_type=EmploymentType.full_time, status=EmployeeStatus.active,
    )
    db.add(emp)
    await db.flush()
    return SimpleNamespace(emp_id=emp.id, emp_user=eu.id, hr_user=hr.id)


def _claim_payload(**over):
    base = {
        "title": "Client visit travel", "category": "travel", "description": None,
        "items": [
            SimpleNamespace(
                description="Taxi", amount_paise=45000,
                expense_date=date.today(), receipt_name="taxi.pdf",
            ),
            SimpleNamespace(
                description="Lunch", amount_paise=30000,
                expense_date=date.today(), receipt_name=None,
            ),
        ],
    }
    base.update(over)
    return SimpleNamespace(**base)


async def test_full_lifecycle(db: AsyncSession, org) -> None:
    created = await svc.create_claim(db, org.emp_user, _claim_payload())
    assert created["status"] == "draft"
    assert created["total_paise"] == 75000  # 450 + 300
    assert len(created["items"]) == 2

    submitted = await svc.submit_claim(db, org.emp_user, created["id"])
    assert submitted["status"] == "submitted"
    assert submitted["submitted_at"] is not None

    approved = await svc.approve_claim(
        db, created["id"], SimpleNamespace(approved_paise=None, note="OK"), org.hr_user
    )
    assert approved["status"] == "approved"
    assert approved["approved_paise"] == 75000  # defaults to claimed total

    paid = await svc.pay_claim(db, created["id"], "NEFT-123", org.hr_user)
    assert paid["status"] == "paid"
    assert paid["payment_ref"] == "NEFT-123"
    assert paid["paid_at"] is not None


async def test_approve_at_reduced_amount(db: AsyncSession, org) -> None:
    created = await svc.create_claim(db, org.emp_user, _claim_payload())
    await svc.submit_claim(db, org.emp_user, created["id"])
    approved = await svc.approve_claim(
        db, created["id"], SimpleNamespace(approved_paise=50000, note="Lunch capped"), org.hr_user
    )
    assert approved["approved_paise"] == 50000
    # Cannot approve above the claimed total.
    created2 = await svc.create_claim(db, org.emp_user, _claim_payload())
    await svc.submit_claim(db, org.emp_user, created2["id"])
    with pytest.raises(ValueError, match="between 0 and the claimed total"):
        await svc.approve_claim(
            db, created2["id"], SimpleNamespace(approved_paise=999999, note=None), org.hr_user
        )


async def test_submit_ownership_guard(db: AsyncSession, org) -> None:
    from app.models.employee import Employee, EmployeeStatus, EmploymentType
    from app.models.user import User, UserRole

    created = await svc.create_claim(db, org.emp_user, _claim_payload())
    other_u = User(
        mobile=None, email=f"o-{uuid.uuid4().hex[:6]}@e.com",
        role=UserRole.employee, is_active=True,
    )
    db.add(other_u)
    await db.flush()
    db.add(Employee(
        employee_code=f"OT-{uuid.uuid4().hex[:6]}", user_id=other_u.id, full_name="Other",
        hospital_id=org.emp_id and (await db.get(Employee, org.emp_id)).hospital_id,
        employment_type=EmploymentType.full_time, status=EmployeeStatus.active,
    ))
    await db.flush()
    with pytest.raises(PermissionError):
        await svc.submit_claim(db, other_u.id, created["id"])


async def test_state_guards(db: AsyncSession, org) -> None:
    created = await svc.create_claim(db, org.emp_user, _claim_payload())
    # Cannot pay before approval.
    with pytest.raises(ValueError, match="not approved"):
        await svc.pay_claim(db, created["id"], None, org.hr_user)
    # Cannot approve a draft (must be submitted).
    with pytest.raises(ValueError, match="not awaiting review"):
        await svc.approve_claim(
            db, created["id"], SimpleNamespace(approved_paise=None, note=None), org.hr_user
        )


async def test_cannot_submit_empty_claim(db: AsyncSession, org) -> None:
    empty = await svc.create_claim(db, org.emp_user, _claim_payload(items=[]))
    with pytest.raises(ValueError, match="no expenses"):
        await svc.submit_claim(db, org.emp_user, empty["id"])


async def test_role_gates(client: httpx.AsyncClient, org) -> None:
    # HR review surface is gated.
    assert (await client.get("/api/hr/reimbursements", headers=_auth("patient"))).status_code == 403
    assert (await client.get(
        "/api/hr/reimbursements", headers=_auth("hr_manager", org.hr_user)
    )).status_code == 200
    # ESS create works for the signed-in employee.
    created = await client.post(
        "/api/employee/me/reimbursements",
        json={"title": "Conf travel", "category": "travel",
              "items": [{"description": "Train", "amount_paise": 20000}]},
        headers=_auth("employee", org.emp_user),
    )
    assert created.status_code == 201
    assert created.json()["total_paise"] == 20000
