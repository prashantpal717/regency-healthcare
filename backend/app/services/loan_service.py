"""Employee loan business logic (HR programme Phase 2).

Owns the loan lifecycle: an employee requests a loan/advance (ESS); HR/finance
approves it (fixing the flat interest rate, tenure and EMI), disburses it —
which generates the EMI schedule and sets the outstanding balance — and records
each repayment until the loan auto-closes.

No AI here, so no rule-#2 HITL gate — approval is a plain human decision. Money
is integer paise; interest is a simple flat rate. Every mutation is audited.

Vendor-agnostic: raises ``ValueError`` / ``LookupError`` / ``PermissionError``
for the router (services ``CLAUDE.md`` invariants).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.employee import Employee
from app.models.loan import (
    EmployeeLoan,
    LoanRepayment,
    LoanStatus,
    LoanType,
    RepaymentStatus,
)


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


async def _resolve_employee_by_user(db: AsyncSession, user_id: uuid.UUID) -> Employee:
    emp = (
        await db.execute(select(Employee).where(Employee.user_id == user_id))
    ).scalar_one_or_none()
    if emp is None:
        raise LookupError("No employee profile linked to this account")
    return emp


def _compute_emi(principal_paise: int, rate: float, tenure_months: int) -> tuple[int, int]:
    """Return ``(total_payable_paise, emi_paise)`` for a simple flat-rate loan.

    Interest = principal × rate%/yr × tenure/12. The EMI is the floor of the
    even split; the final instalment absorbs the rounding remainder.
    """
    if tenure_months < 1:
        raise ValueError("Tenure must be at least 1 month")
    interest = round(principal_paise * (rate / 100.0) * (tenure_months / 12.0))
    total = principal_paise + int(interest)
    emi = total // tenure_months
    return total, emi


# ── serialisers ───────────────────────────────────────────────────────
def _repayment_info(r: LoanRepayment) -> dict[str, Any]:
    return {
        "id": r.id, "installment_no": r.installment_no, "due_date": r.due_date,
        "amount_paise": r.amount_paise, "status": r.status.value, "paid_on": r.paid_on,
    }


def _loan_info(loan: EmployeeLoan, repayments: list[LoanRepayment] | None = None) -> dict[str, Any]:
    return {
        "id": loan.id, "employee_id": loan.employee_id, "employee_name": loan.employee_name,
        "hospital_id": loan.hospital_id, "loan_type": loan.loan_type.value,
        "principal_paise": loan.principal_paise, "interest_rate": loan.interest_rate,
        "tenure_months": loan.tenure_months, "emi_paise": loan.emi_paise,
        "total_payable_paise": loan.total_payable_paise,
        "outstanding_paise": loan.outstanding_paise,
        "reason": loan.reason, "status": loan.status.value, "review_note": loan.review_note,
        "disbursed_at": loan.disbursed_at,
        "repayments": [_repayment_info(r) for r in (repayments or [])],
    }


async def _load_repayments(db: AsyncSession, loan_id: uuid.UUID) -> list[LoanRepayment]:
    return list((await db.execute(
        select(LoanRepayment).where(LoanRepayment.loan_id == loan_id)
        .order_by(LoanRepayment.installment_no)
    )).scalars().all())


# ── ESS ───────────────────────────────────────────────────────────────
async def request_loan(db: AsyncSession, user_id: uuid.UUID, payload) -> dict[str, Any]:
    emp = await _resolve_employee_by_user(db, user_id)
    if payload.principal_paise <= 0:
        raise ValueError("Loan amount must be greater than zero")
    if payload.tenure_months < 1:
        raise ValueError("Tenure must be at least 1 month")
    loan = EmployeeLoan(
        employee_id=emp.id, employee_name=emp.full_name, hospital_id=emp.hospital_id,
        loan_type=_coerce(LoanType, payload.loan_type, "loan_type"),
        principal_paise=int(payload.principal_paise), tenure_months=int(payload.tenure_months),
        reason=payload.reason, status=LoanStatus.requested,
    )
    db.add(loan)
    await db.flush()
    _audit(db, user_id=user_id, action="loan.request",
           resource_type="employee_loan", resource_id=loan.id,
           metadata={"principal_paise": loan.principal_paise})
    await db.commit()
    return _loan_info(loan)


async def list_my_loans(db: AsyncSession, user_id: uuid.UUID) -> list[dict[str, Any]]:
    emp = await _resolve_employee_by_user(db, user_id)
    rows = (await db.execute(
        select(EmployeeLoan).where(EmployeeLoan.employee_id == emp.id)
        .order_by(EmployeeLoan.created_at.desc())
    )).scalars().all()
    out: list[dict[str, Any]] = []
    for loan in rows:
        out.append(_loan_info(loan, await _load_repayments(db, loan.id)))
    return out


async def cancel_loan(db: AsyncSession, user_id: uuid.UUID, loan_id: uuid.UUID) -> dict[str, Any]:
    """Employee withdraws a still-pending request.

    Raises:
        LookupError / PermissionError / ValueError.
    """
    loan = await db.get(EmployeeLoan, loan_id)
    if loan is None:
        raise LookupError("Loan not found")
    emp = await _resolve_employee_by_user(db, user_id)
    if loan.employee_id != emp.id:
        raise PermissionError("You can only cancel your own loan request")
    if loan.status != LoanStatus.requested:
        raise ValueError(f"Loan is {loan.status.value}, only a pending request can be cancelled")
    loan.status = LoanStatus.cancelled
    await db.flush()
    _audit(db, user_id=user_id, action="loan.cancel",
           resource_type="employee_loan", resource_id=loan.id)
    await db.commit()
    return _loan_info(loan, await _load_repayments(db, loan_id))


# ── HR / finance ──────────────────────────────────────────────────────
async def list_loans(db: AsyncSession, *, status: str | None = None) -> list[dict[str, Any]]:
    q = select(EmployeeLoan)
    if status:
        q = q.where(EmployeeLoan.status == _coerce(LoanStatus, status, "status"))
    q = q.order_by(EmployeeLoan.created_at.desc())
    rows = (await db.execute(q)).scalars().all()
    return [_loan_info(loan) for loan in rows]


async def get_loan(db: AsyncSession, loan_id: uuid.UUID) -> dict[str, Any]:
    loan = await db.get(EmployeeLoan, loan_id)
    if loan is None:
        raise LookupError("Loan not found")
    return _loan_info(loan, await _load_repayments(db, loan_id))


async def approve_loan(
    db: AsyncSession, loan_id: uuid.UUID, payload, actor_id: uuid.UUID | None
) -> dict[str, Any]:
    """Approve a requested loan, fixing rate/tenure and computing the EMI.

    Raises:
        LookupError: loan not found.
        ValueError: not a pending request, or bad tenure.
    """
    loan = await db.get(EmployeeLoan, loan_id)
    if loan is None:
        raise LookupError("Loan not found")
    if loan.status != LoanStatus.requested:
        raise ValueError(f"Loan is {loan.status.value}, not awaiting approval")
    if payload.interest_rate is not None:
        loan.interest_rate = float(payload.interest_rate)
    if payload.tenure_months is not None:
        loan.tenure_months = int(payload.tenure_months)
    total, emi = _compute_emi(loan.principal_paise, loan.interest_rate, loan.tenure_months)
    loan.total_payable_paise = total
    loan.emi_paise = emi
    loan.status = LoanStatus.approved
    loan.review_note = payload.note
    loan.approved_by = actor_id
    await db.flush()
    _audit(db, user_id=actor_id, action="loan.approve",
           resource_type="employee_loan", resource_id=loan.id,
           metadata={"emi_paise": emi, "total_payable_paise": total})
    await db.commit()
    return _loan_info(loan, await _load_repayments(db, loan_id))


async def reject_loan(
    db: AsyncSession, loan_id: uuid.UUID, note: str | None, actor_id: uuid.UUID | None
) -> dict[str, Any]:
    loan = await db.get(EmployeeLoan, loan_id)
    if loan is None:
        raise LookupError("Loan not found")
    if loan.status != LoanStatus.requested:
        raise ValueError(f"Loan is {loan.status.value}, not awaiting approval")
    loan.status = LoanStatus.rejected
    loan.review_note = note
    loan.approved_by = actor_id
    await db.flush()
    _audit(db, user_id=actor_id, action="loan.reject",
           resource_type="employee_loan", resource_id=loan.id)
    await db.commit()
    return _loan_info(loan, await _load_repayments(db, loan_id))


def _add_months(d: date, months: int) -> date:
    """Shift a date by whole months, clamping the day to the month length."""
    month_index = d.month - 1 + months
    year = d.year + month_index // 12
    month = month_index % 12 + 1
    # Day 1 of the target month is enough for a due-date schedule.
    return date(year, month, 1)


async def disburse_loan(
    db: AsyncSession, loan_id: uuid.UUID, actor_id: uuid.UUID | None
) -> dict[str, Any]:
    """Disburse an approved loan: build the EMI schedule and set the balance.

    Raises:
        LookupError: loan not found.
        ValueError: not approved.
    """
    loan = await db.get(EmployeeLoan, loan_id)
    if loan is None:
        raise LookupError("Loan not found")
    if loan.status != LoanStatus.approved:
        raise ValueError(f"Loan is {loan.status.value}, not approved for disbursement")

    today = date.today()
    last_emi = loan.total_payable_paise - loan.emi_paise * (loan.tenure_months - 1)
    for n in range(1, loan.tenure_months + 1):
        # Final instalment absorbs the rounding remainder.
        amount = last_emi if n == loan.tenure_months else loan.emi_paise
        db.add(LoanRepayment(
            loan_id=loan.id, installment_no=n, due_date=_add_months(today, n),
            amount_paise=amount, status=RepaymentStatus.scheduled,
        ))
    loan.outstanding_paise = loan.total_payable_paise
    loan.status = LoanStatus.active
    loan.disbursed_at = datetime.now(timezone.utc)
    await db.flush()
    _audit(db, user_id=actor_id, action="loan.disburse",
           resource_type="employee_loan", resource_id=loan.id,
           metadata={"tenure_months": loan.tenure_months})
    await db.commit()
    return _loan_info(loan, await _load_repayments(db, loan_id))


async def record_repayment(
    db: AsyncSession, repayment_id: uuid.UUID, actor_id: uuid.UUID | None
) -> dict[str, Any]:
    """Mark an EMI paid; reduce the outstanding balance and auto-close the loan.

    Raises:
        LookupError: repayment / loan not found.
        ValueError: instalment already settled.
    """
    rep = await db.get(LoanRepayment, repayment_id)
    if rep is None:
        raise LookupError("Repayment not found")
    if rep.status != RepaymentStatus.scheduled:
        raise ValueError(f"Instalment is already {rep.status.value}")
    loan = await db.get(EmployeeLoan, rep.loan_id)
    if loan is None:
        raise LookupError("Loan not found")

    rep.status = RepaymentStatus.paid
    rep.paid_on = date.today()
    loan.outstanding_paise = max(0, loan.outstanding_paise - rep.amount_paise)

    remaining = (await db.execute(
        select(LoanRepayment).where(
            LoanRepayment.loan_id == loan.id,
            LoanRepayment.status == RepaymentStatus.scheduled,
        )
    )).scalars().all()
    if not remaining:
        loan.status = LoanStatus.closed
    await db.flush()
    _audit(db, user_id=actor_id, action="loan.repayment",
           resource_type="loan_repayment", resource_id=rep.id,
           metadata={"loan_id": str(loan.id)})
    await db.commit()
    return _loan_info(loan, await _load_repayments(db, loan.id))
