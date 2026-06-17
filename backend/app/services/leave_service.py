"""Leave business logic (HR programme S2).

Owns leave types, balances, and the apply → approve/reject workflow.
Balance is deducted on approval; insufficient balance blocks approval.
Every mutation writes an :class:`AuditLog` row (UUIDs only, never PII).

Day counting is inclusive calendar days for S2 (half-day supported for a
single date). Working-calendar / holiday-aware counting is a later refinement.
TODO(prashant): holiday + week-off aware day counting (S2.1).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.employee import Employee
from app.models.leave import LeaveBalance, LeaveRequest, LeaveRequestStatus, LeaveType


def _audit(
    db: AsyncSession,
    *,
    user_id: uuid.UUID | None,
    action: str,
    resource_id: uuid.UUID,
    metadata: dict[str, Any] | None = None,
) -> None:
    db.add(
        AuditLog(
            id=uuid.uuid4(),
            user_id=user_id,
            action=action,
            resource_type="leave",
            resource_id=resource_id,
            metadata_=metadata or {},
        )
    )


def _compute_days(start: date, end: date, half_day: bool) -> float:
    if end < start:
        raise ValueError("end_date cannot be before start_date")
    if half_day:
        if start != end:
            raise ValueError("Half-day leave must be a single date")
        return 0.5
    return float((end - start).days + 1)


async def _resolve_employee_id(db: AsyncSession, user_id: uuid.UUID) -> uuid.UUID:
    emp = (
        await db.execute(select(Employee.id).where(Employee.user_id == user_id))
    ).scalar_one_or_none()
    if emp is None:
        raise LookupError("No employee profile linked to this account")
    return emp


# ── leave types ───────────────────────────────────────────────────────
async def list_leave_types(db: AsyncSession) -> list[dict[str, Any]]:
    q = select(LeaveType).where(LeaveType.is_active.is_(True)).order_by(LeaveType.code)
    rows = (await db.execute(q)).scalars().all()
    return [
        {
            "id": t.id,
            "code": t.code,
            "name_en": t.name_en,
            "name_hi": t.name_hi,
            "annual_quota": t.annual_quota,
            "is_paid": t.is_paid,
            "carry_forward": t.carry_forward,
            "is_active": t.is_active,
        }
        for t in rows
    ]


async def create_leave_type(
    db: AsyncSession, payload, actor_id: uuid.UUID | None
) -> dict[str, Any]:
    existing = (
        await db.execute(select(LeaveType).where(LeaveType.code == payload.code.upper()))
    ).scalar_one_or_none()
    if existing is not None:
        raise ValueError(f"Leave type {payload.code!r} already exists")
    lt = LeaveType(
        code=payload.code.upper(),
        name_en=payload.name_en,
        name_hi=payload.name_hi,
        annual_quota=payload.annual_quota,
        is_paid=payload.is_paid,
        carry_forward=payload.carry_forward,
    )
    db.add(lt)
    await db.flush()
    await db.commit()
    return {
        "id": lt.id, "code": lt.code, "name_en": lt.name_en, "name_hi": lt.name_hi,
        "annual_quota": lt.annual_quota, "is_paid": lt.is_paid,
        "carry_forward": lt.carry_forward, "is_active": lt.is_active,
    }


# ── balances ──────────────────────────────────────────────────────────
async def _ensure_balance(
    db: AsyncSession, employee_id: uuid.UUID, leave_type: LeaveType, year: int
) -> LeaveBalance:
    bal = (
        await db.execute(
            select(LeaveBalance).where(
                LeaveBalance.employee_id == employee_id,
                LeaveBalance.leave_type_id == leave_type.id,
                LeaveBalance.year == year,
            )
        )
    ).scalar_one_or_none()
    if bal is None:
        bal = LeaveBalance(
            employee_id=employee_id,
            leave_type_id=leave_type.id,
            year=year,
            allocated=leave_type.annual_quota,
            used=0,
        )
        db.add(bal)
        await db.flush()
    return bal


async def get_balances(
    db: AsyncSession, employee_id: uuid.UUID, year: int | None = None
) -> list[dict[str, Any]]:
    """Return balances for every active leave type, materialising missing
    rows from the type's annual quota (accrual-lite)."""
    year = year or date.today().year
    q = select(LeaveType).where(LeaveType.is_active.is_(True)).order_by(LeaveType.code)
    types = (await db.execute(q)).scalars().all()
    out: list[dict[str, Any]] = []
    for t in types:
        bal = await _ensure_balance(db, employee_id, t, year)
        out.append(
            {
                "leave_type_id": t.id,
                "code": t.code,
                "name_en": t.name_en,
                "year": year,
                "allocated": bal.allocated,
                "used": bal.used,
                "balance": round(bal.allocated - bal.used, 2),
            }
        )
    await db.commit()
    return out


# ── requests ──────────────────────────────────────────────────────────
def _request_info(req: LeaveRequest, lt: LeaveType | None, emp_name: str | None) -> dict[str, Any]:
    return {
        "id": req.id,
        "employee_id": req.employee_id,
        "employee_name": emp_name,
        "leave_type_id": req.leave_type_id,
        "leave_code": lt.code if lt else "",
        "leave_name_en": lt.name_en if lt else "",
        "start_date": req.start_date,
        "end_date": req.end_date,
        "days": req.days,
        "reason": req.reason,
        "status": req.status.value,
        "decided_at": req.decided_at,
        "decision_note": req.decision_note,
    }


async def apply_leave(db: AsyncSession, user_id: uuid.UUID, payload) -> dict[str, Any]:
    employee_id = await _resolve_employee_id(db, user_id)
    lt = await db.get(LeaveType, payload.leave_type_id)
    if lt is None or not lt.is_active:
        raise LookupError("Leave type not found")
    days = _compute_days(payload.start_date, payload.end_date, payload.half_day)

    req = LeaveRequest(
        employee_id=employee_id,
        leave_type_id=lt.id,
        start_date=payload.start_date,
        end_date=payload.end_date,
        days=days,
        reason=payload.reason,
        status=LeaveRequestStatus.pending,
    )
    db.add(req)
    await db.flush()
    _audit(db, user_id=user_id, action="leave.apply", resource_id=req.id, metadata={"days": days})
    await db.commit()
    return _request_info(req, lt, None)


async def list_requests(
    db: AsyncSession,
    *,
    employee_id: uuid.UUID | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    q = select(LeaveRequest)
    if employee_id:
        q = q.where(LeaveRequest.employee_id == employee_id)
    if status:
        try:
            q = q.where(LeaveRequest.status == LeaveRequestStatus(status))
        except ValueError as exc:
            raise ValueError(f"Invalid status: {status!r}") from exc
    q = q.order_by(LeaveRequest.created_at.desc())
    reqs = (await db.execute(q)).scalars().all()

    out: list[dict[str, Any]] = []
    for req in reqs:
        lt = await db.get(LeaveType, req.leave_type_id)
        emp = await db.get(Employee, req.employee_id)
        out.append(_request_info(req, lt, emp.full_name if emp else None))
    return out


async def get_my_balances(
    db: AsyncSession, user_id: uuid.UUID, year: int | None = None
) -> list[dict[str, Any]]:
    employee_id = await _resolve_employee_id(db, user_id)
    return await get_balances(db, employee_id, year)


async def get_my_requests(db: AsyncSession, user_id: uuid.UUID) -> list[dict[str, Any]]:
    employee_id = await _resolve_employee_id(db, user_id)
    return await list_requests(db, employee_id=employee_id)


async def cancel_request(
    db: AsyncSession, request_id: uuid.UUID, user_id: uuid.UUID
) -> dict[str, Any]:
    employee_id = await _resolve_employee_id(db, user_id)
    req = await db.get(LeaveRequest, request_id)
    if req is None or req.employee_id != employee_id:
        raise LookupError("Leave request not found")
    if req.status != LeaveRequestStatus.pending:
        raise ValueError("Only pending requests can be cancelled")
    req.status = LeaveRequestStatus.cancelled
    await db.flush()
    _audit(db, user_id=user_id, action="leave.cancel", resource_id=req.id)
    await db.commit()
    lt = await db.get(LeaveType, req.leave_type_id)
    return _request_info(req, lt, None)


async def decide_request(
    db: AsyncSession, request_id: uuid.UUID, decision, approver_user_id: uuid.UUID
) -> dict[str, Any]:
    """Approve (deduct balance) or reject a pending request."""
    req = await db.get(LeaveRequest, request_id)
    if req is None:
        raise LookupError("Leave request not found")
    if req.status != LeaveRequestStatus.pending:
        raise ValueError("Request is not pending")

    action = (decision.action or "").lower()
    if action not in ("approve", "reject"):
        raise ValueError("action must be 'approve' or 'reject'")

    if action == "approve":
        lt = await db.get(LeaveType, req.leave_type_id)
        bal = await _ensure_balance(db, req.employee_id, lt, req.start_date.year)
        if (bal.allocated - bal.used) < req.days:
            raise ValueError("Insufficient leave balance")
        bal.used += req.days
        req.status = LeaveRequestStatus.approved
    else:
        req.status = LeaveRequestStatus.rejected

    req.approver_id = approver_user_id
    req.decided_at = datetime.now(timezone.utc)
    req.decision_note = decision.note
    await db.flush()
    _audit(
        db,
        user_id=approver_user_id,
        action=f"leave.{action}",
        resource_id=req.id,
        metadata={"employee_id": str(req.employee_id), "days": req.days},
    )

    # Notify the employee of the decision (P3.S5) — in the same transaction.
    emp = await db.get(Employee, req.employee_id)
    if emp and emp.user_id:
        from app.services.notification_service import enqueue_notification

        decided = "approved" if action == "approve" else "rejected"
        decided_hi = "स्वीकृत" if action == "approve" else "अस्वीकृत"
        enqueue_notification(
            db, user_id=emp.user_id, event_type="leave_decided",
            title_en=f"Leave {decided}", title_hi=f"अवकाश {decided_hi}",
            message_en=f"Your leave request ({req.start_date} → {req.end_date}, {req.days} day(s)) was {decided}.",
            message_hi=f"आपका अवकाश अनुरोध ({req.start_date} → {req.end_date}, {req.days} दिन) {decided_hi} हुआ।",
            action_url="/employee/leave",
            metadata={"request_id": str(req.id), "status": req.status.value},
        )

    await db.commit()
    lt = await db.get(LeaveType, req.leave_type_id)
    return _request_info(req, lt, emp.full_name if emp else None)
