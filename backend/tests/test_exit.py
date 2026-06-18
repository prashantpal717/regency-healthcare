"""HR programme Phase 2 — Exit + auto-FnF tests.

Covers the exit flow (initiated → clearance → settlement → completed), the
**auto-pull** of active-loan recovery + approved-unpaid reimbursements into the
FnF, the clearance gate before settlement, the net-settlement math, the
employee → exited transition on payout, and the HR role gate.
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
from app.models.employee import Employee, EmployeeStatus
from app.services import exit_service as svc


def _auth(role: str, user_id: uuid.UUID | None = None) -> dict[str, str]:
    token = jwt.encode(
        {"sub": str(user_id or uuid.uuid4()), "role": role},
        settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM,
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
async def org(db: AsyncSession):
    from app.models.employee import EmploymentType
    from app.models.hospital import Hospital
    from app.models.user import User, UserRole

    h = Hospital(
        name_en="Exit Hospital", name_hi="x", slug=f"exit-{uuid.uuid4().hex[:8]}",
        city="Kanpur", phone="0512-0", emergency_phone="9228052805",
        total_beds=20, icu_beds=2, nabh_accredited=True, established_year=2014,
    )
    db.add(h)
    await db.flush()
    hr = User(
        mobile=None, email=f"hr-{uuid.uuid4().hex[:6]}@e.com",
        role=UserRole.hr_manager, is_active=True,
    )
    db.add(hr)
    await db.flush()
    emp = Employee(
        employee_code=f"EX-{uuid.uuid4().hex[:6]}", full_name="Vivek Shah",
        hospital_id=h.id, employment_type=EmploymentType.full_time, status=EmployeeStatus.active,
    )
    db.add(emp)
    await db.flush()
    return SimpleNamespace(hospital_id=h.id, emp_id=emp.id, hr_user=hr.id)


async def _add_active_loan(db: AsyncSession, emp_id, outstanding: int) -> None:
    from app.models.loan import EmployeeLoan, LoanStatus

    db.add(EmployeeLoan(
        employee_id=emp_id, employee_name="Vivek Shah", loan_type="salary_advance",
        principal_paise=outstanding, tenure_months=6, emi_paise=0,
        total_payable_paise=outstanding, outstanding_paise=outstanding, status=LoanStatus.active,
    ))
    await db.flush()


async def _add_approved_claim(db: AsyncSession, emp_id, approved: int) -> None:
    from app.models.reimbursement import ReimbursementClaim, ReimbursementStatus

    db.add(ReimbursementClaim(
        employee_id=emp_id, employee_name="Vivek Shah", title="Travel", total_paise=approved,
        approved_paise=approved, status=ReimbursementStatus.approved,
    ))
    await db.flush()


def _case_payload(org, **over):
    base = {
        "employee_id": org.emp_id, "exit_type": "resignation", "reason": "New role",
        "notice_date": date.today(), "last_working_day": date.today(), "seed_clearance": True,
    }
    base.update(over)
    return SimpleNamespace(**base)


def _settle_payload(**over):
    base = {
        "final_salary_paise": 5000000, "leave_encashment_paise": 1000000,
        "gratuity_paise": 0, "bonus_paise": 0, "notice_recovery_paise": 0,
        "other_deduction_paise": 0, "note": None,
    }
    base.update(over)
    return SimpleNamespace(**base)


async def _clear_all(db, case, hr_user):
    for item in case["clearance_items"]:
        case = await svc.update_clearance(
            db, item["id"], SimpleNamespace(status="cleared", note=None), hr_user
        )
    return case


async def test_create_seeds_clearance(db: AsyncSession, org) -> None:
    case = await svc.create_case(db, _case_payload(org), org.hr_user)
    assert case["status"] == "clearance"
    assert len(case["clearance_items"]) == len(svc.DEFAULT_CLEARANCE)
    assert case["clearance_complete"] is False


async def test_settlement_blocked_until_cleared(db: AsyncSession, org) -> None:
    case = await svc.create_case(db, _case_payload(org), org.hr_user)
    with pytest.raises(ValueError, match="clearance items must be cleared"):
        await svc.compute_settlement(db, case["id"], _settle_payload(), org.hr_user)


async def test_auto_pull_loan_and_reimbursement(db: AsyncSession, org) -> None:
    # Ledger: 8,000 outstanding loan + 3,000 approved-unpaid reimbursement.
    await _add_active_loan(db, org.emp_id, 800000)
    await _add_approved_claim(db, org.emp_id, 300000)

    case = await svc.create_case(db, _case_payload(org), org.hr_user)
    case = await _clear_all(db, case, org.hr_user)
    settled = await svc.compute_settlement(db, case["id"], _settle_payload(), org.hr_user)

    # Auto-pulled straight from the loan + reimbursement modules.
    assert settled["loan_recovery_paise"] == 800000
    assert settled["reimbursement_payable_paise"] == 300000
    # gross = salary 50,000 + leave 10,000 + reimbursement 3,000 = 63,000
    assert settled["gross_settlement_paise"] == 6300000
    # net = gross − loan recovery 8,000 = 55,000
    assert settled["net_settlement_paise"] == 6300000 - 800000
    assert settled["settlement_status"] == "computed"


async def test_full_flow_marks_employee_exited(db: AsyncSession, org) -> None:
    case = await svc.create_case(db, _case_payload(org), org.hr_user)
    case = await _clear_all(db, case, org.hr_user)
    await svc.compute_settlement(db, case["id"], _settle_payload(), org.hr_user)

    # Payout requires approval first.
    with pytest.raises(ValueError, match="not approved"):
        await svc.complete_case(db, case["id"], org.hr_user)

    await svc.approve_settlement(db, case["id"], org.hr_user)
    done = await svc.complete_case(db, case["id"], org.hr_user)
    assert done["status"] == "completed"
    assert done["settlement_status"] == "paid"

    emp = await db.get(Employee, org.emp_id)
    assert emp.status == EmployeeStatus.exited
    assert emp.date_of_exit is not None
    assert emp.is_active is False


async def test_role_gate(client: httpx.AsyncClient, org) -> None:
    denied = await client.get("/api/hr/exits", headers=_auth("patient"))
    assert denied.status_code == 403
    ok = await client.post(
        "/api/hr/exits",
        json={"employee_id": str(org.emp_id), "exit_type": "resignation"},
        headers=_auth("hr_manager", org.hr_user),
    )
    assert ok.status_code == 201
