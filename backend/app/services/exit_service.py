"""Employee exit + Full & Final (FnF) business logic (HR programme Phase 2).

The lifecycle capstone: HR logs an exit, runs a department clearance checklist,
computes the FnF settlement, approves it, and on payout marks the employee
``exited``.

The "auto" in auto-FnF: :func:`compute_settlement` pulls two figures straight
from the other Phase-2 modules —

* **loan recovery** = Σ outstanding balance of the employee's *active* loans,
* **reimbursement payable** = Σ approved-but-unpaid reimbursement claims —

so the net settlement reconciles the whole employee ledger without manual
re-keying. No AI, so no rule-#2 HITL gate; approval is a human decision. Money
is integer paise. Every mutation is audited.

Vendor-agnostic: raises ``ValueError`` / ``LookupError`` (services ``CLAUDE.md``).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.employee import Employee, EmployeeStatus
from app.models.exit_ import (
    ClearanceItem,
    ClearanceStatus,
    ExitCase,
    ExitStatus,
    ExitType,
    SettlementStatus,
)
from app.models.loan import EmployeeLoan, LoanStatus
from app.models.reimbursement import ReimbursementClaim, ReimbursementStatus

# Departments seeded on the clearance checklist when a case is created.
DEFAULT_CLEARANCE: list[str] = [
    "Reporting Manager", "IT / Systems", "Finance / Accounts",
    "Assets / Administration", "Library / Records", "Human Resources",
]


def _audit(
    db: AsyncSession, *, user_id: uuid.UUID | None, action: str,
    resource_type: str, resource_id: uuid.UUID, metadata: dict[str, Any] | None = None,
) -> None:
    db.add(AuditLog(
        id=uuid.uuid4(), user_id=user_id, action=action,
        resource_type=resource_type, resource_id=resource_id, metadata_=metadata or {},
    ))


def _coerce(enum_cls, value: str, field: str):
    try:
        return enum_cls(value)
    except ValueError as exc:
        raise ValueError(f"Invalid {field}: {value!r}") from exc


# ── serialisers ───────────────────────────────────────────────────────
def _clearance_info(ci: ClearanceItem) -> dict[str, Any]:
    return {
        "id": ci.id, "department": ci.department, "status": ci.status.value,
        "note": ci.note, "order_index": ci.order_index,
    }


def _case_info(case: ExitCase, items: list[ClearanceItem] | None = None) -> dict[str, Any]:
    items = items or []
    cleared = all(i.status == ClearanceStatus.cleared for i in items) if items else False
    return {
        "id": case.id, "employee_id": case.employee_id, "employee_name": case.employee_name,
        "hospital_id": case.hospital_id, "exit_type": case.exit_type.value,
        "reason": case.reason, "notice_date": case.notice_date,
        "last_working_day": case.last_working_day, "status": case.status.value,
        "settlement_status": case.settlement_status.value,
        "final_salary_paise": case.final_salary_paise,
        "leave_encashment_paise": case.leave_encashment_paise,
        "gratuity_paise": case.gratuity_paise, "bonus_paise": case.bonus_paise,
        "reimbursement_payable_paise": case.reimbursement_payable_paise,
        "loan_recovery_paise": case.loan_recovery_paise,
        "notice_recovery_paise": case.notice_recovery_paise,
        "other_deduction_paise": case.other_deduction_paise,
        "gross_settlement_paise": case.gross_settlement_paise,
        "net_settlement_paise": case.net_settlement_paise,
        "settlement_note": case.settlement_note, "settled_at": case.settled_at,
        "clearance_complete": cleared,
        "clearance_items": [_clearance_info(i) for i in items],
    }


async def _load_items(db: AsyncSession, case_id: uuid.UUID) -> list[ClearanceItem]:
    return list((await db.execute(
        select(ClearanceItem).where(ClearanceItem.exit_case_id == case_id)
        .order_by(ClearanceItem.order_index, ClearanceItem.created_at)
    )).scalars().all())


# ── auto-pull helpers ─────────────────────────────────────────────────
async def _active_loan_outstanding(db: AsyncSession, employee_id: uuid.UUID) -> int:
    total = (await db.execute(
        select(func.coalesce(func.sum(EmployeeLoan.outstanding_paise), 0)).where(
            EmployeeLoan.employee_id == employee_id,
            EmployeeLoan.status == LoanStatus.active,
        )
    )).scalar_one()
    return int(total or 0)


async def _reimbursement_payable(db: AsyncSession, employee_id: uuid.UUID) -> int:
    total = (await db.execute(
        select(func.coalesce(func.sum(ReimbursementClaim.approved_paise), 0)).where(
            ReimbursementClaim.employee_id == employee_id,
            ReimbursementClaim.status == ReimbursementStatus.approved,
        )
    )).scalar_one()
    return int(total or 0)


# ── cases ─────────────────────────────────────────────────────────────
async def create_case(db: AsyncSession, payload, actor_id: uuid.UUID | None) -> dict[str, Any]:
    emp = await db.get(Employee, payload.employee_id)
    if emp is None:
        raise LookupError("Employee not found")
    case = ExitCase(
        employee_id=emp.id, employee_name=emp.full_name, hospital_id=emp.hospital_id,
        exit_type=_coerce(ExitType, payload.exit_type, "exit_type"),
        reason=payload.reason, notice_date=payload.notice_date,
        last_working_day=payload.last_working_day, status=ExitStatus.initiated,
        assigned_hr_id=actor_id, created_by=actor_id,
    )
    db.add(case)
    await db.flush()
    if payload.seed_clearance:
        for idx, dept in enumerate(DEFAULT_CLEARANCE):
            db.add(ClearanceItem(exit_case_id=case.id, department=dept, order_index=idx))
        await db.flush()
        case.status = ExitStatus.clearance
    _audit(db, user_id=actor_id, action="exit.create",
           resource_type="exit_case", resource_id=case.id,
           metadata={"employee_id": str(emp.id)})
    await db.commit()
    return _case_info(case, await _load_items(db, case.id))


async def list_cases(db: AsyncSession, *, status: str | None = None) -> list[dict[str, Any]]:
    q = select(ExitCase)
    if status:
        q = q.where(ExitCase.status == _coerce(ExitStatus, status, "status"))
    q = q.order_by(ExitCase.created_at.desc())
    rows = (await db.execute(q)).scalars().all()
    out: list[dict[str, Any]] = []
    for case in rows:
        out.append(_case_info(case, await _load_items(db, case.id)))
    return out


async def get_case(db: AsyncSession, case_id: uuid.UUID) -> dict[str, Any]:
    case = await db.get(ExitCase, case_id)
    if case is None:
        raise LookupError("Exit case not found")
    return _case_info(case, await _load_items(db, case_id))


async def update_clearance(
    db: AsyncSession, item_id: uuid.UUID, payload, actor_id: uuid.UUID | None
) -> dict[str, Any]:
    """Mark one clearance item cleared / blocked / pending.

    Raises:
        LookupError: item / case not found.
        ValueError: invalid status, or case already settled.
    """
    item = await db.get(ClearanceItem, item_id)
    if item is None:
        raise LookupError("Clearance item not found")
    case = await db.get(ExitCase, item.exit_case_id)
    if case is None:
        raise LookupError("Exit case not found")
    if case.status in (ExitStatus.completed, ExitStatus.cancelled):
        raise ValueError(f"Exit case is {case.status.value}")
    item.status = _coerce(ClearanceStatus, payload.status, "status")
    item.note = payload.note
    item.cleared_by = actor_id
    await db.flush()
    _audit(db, user_id=actor_id, action="exit.clearance",
           resource_type="exit_clearance_item", resource_id=item.id,
           metadata={"status": item.status.value})
    await db.commit()
    return _case_info(case, await _load_items(db, case.id))


async def compute_settlement(
    db: AsyncSession, case_id: uuid.UUID, payload, actor_id: uuid.UUID | None
) -> dict[str, Any]:
    """Compute the FnF, auto-pulling loan recovery + reimbursement payable.

    Raises:
        LookupError: case not found.
        ValueError: already paid, or clearance not complete.
    """
    case = await db.get(ExitCase, case_id)
    if case is None:
        raise LookupError("Exit case not found")
    if case.settlement_status == SettlementStatus.paid:
        raise ValueError("Settlement is already paid")
    items = await _load_items(db, case_id)
    if not items or not all(i.status == ClearanceStatus.cleared for i in items):
        raise ValueError("All clearance items must be cleared before settlement")

    # HR-entered earnings.
    case.final_salary_paise = int(payload.final_salary_paise)
    case.leave_encashment_paise = int(payload.leave_encashment_paise)
    case.gratuity_paise = int(payload.gratuity_paise)
    case.bonus_paise = int(payload.bonus_paise)
    case.notice_recovery_paise = int(payload.notice_recovery_paise)
    case.other_deduction_paise = int(payload.other_deduction_paise)
    # Auto-pulled from the loans + reimbursement ledgers.
    case.loan_recovery_paise = await _active_loan_outstanding(db, case.employee_id)
    case.reimbursement_payable_paise = await _reimbursement_payable(db, case.employee_id)

    gross = (
        case.final_salary_paise + case.leave_encashment_paise + case.gratuity_paise
        + case.bonus_paise + case.reimbursement_payable_paise
    )
    deductions = (
        case.loan_recovery_paise + case.notice_recovery_paise + case.other_deduction_paise
    )
    case.gross_settlement_paise = gross
    case.net_settlement_paise = gross - deductions
    case.settlement_note = payload.note
    case.settlement_status = SettlementStatus.computed
    case.status = ExitStatus.settlement
    await db.flush()
    _audit(db, user_id=actor_id, action="exit.compute_settlement",
           resource_type="exit_case", resource_id=case.id,
           metadata={"net_settlement_paise": case.net_settlement_paise,
                     "loan_recovery_paise": case.loan_recovery_paise})
    await db.commit()
    return _case_info(case, items)


async def approve_settlement(
    db: AsyncSession, case_id: uuid.UUID, actor_id: uuid.UUID | None
) -> dict[str, Any]:
    case = await db.get(ExitCase, case_id)
    if case is None:
        raise LookupError("Exit case not found")
    if case.settlement_status != SettlementStatus.computed:
        raise ValueError(f"Settlement is {case.settlement_status.value}, not awaiting approval")
    case.settlement_status = SettlementStatus.approved
    await db.flush()
    _audit(db, user_id=actor_id, action="exit.approve_settlement",
           resource_type="exit_case", resource_id=case.id)
    await db.commit()
    return _case_info(case, await _load_items(db, case_id))


async def complete_case(
    db: AsyncSession, case_id: uuid.UUID, actor_id: uuid.UUID | None
) -> dict[str, Any]:
    """Pay the FnF and finalise: mark the employee ``exited``.

    Raises:
        LookupError: case not found.
        ValueError: settlement not approved.
    """
    case = await db.get(ExitCase, case_id)
    if case is None:
        raise LookupError("Exit case not found")
    if case.settlement_status != SettlementStatus.approved:
        raise ValueError(f"Settlement is {case.settlement_status.value}, not approved for payout")
    case.settlement_status = SettlementStatus.paid
    case.status = ExitStatus.completed
    case.settled_at = datetime.now(timezone.utc)

    emp = await db.get(Employee, case.employee_id)
    if emp is not None:
        emp.status = EmployeeStatus.exited
        emp.date_of_exit = case.last_working_day or date.today()
        emp.is_active = False
    await db.flush()
    _audit(db, user_id=actor_id, action="exit.complete",
           resource_type="exit_case", resource_id=case.id,
           metadata={"employee_id": str(case.employee_id)})
    await db.commit()
    return _case_info(case, await _load_items(db, case_id))


async def cancel_case(
    db: AsyncSession, case_id: uuid.UUID, actor_id: uuid.UUID | None
) -> dict[str, Any]:
    case = await db.get(ExitCase, case_id)
    if case is None:
        raise LookupError("Exit case not found")
    if case.status == ExitStatus.completed:
        raise ValueError("A completed exit cannot be cancelled")
    case.status = ExitStatus.cancelled
    await db.flush()
    _audit(db, user_id=actor_id, action="exit.cancel",
           resource_type="exit_case", resource_id=case.id)
    await db.commit()
    return _case_info(case, await _load_items(db, case_id))
