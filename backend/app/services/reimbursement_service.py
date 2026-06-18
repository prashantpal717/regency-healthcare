"""Reimbursement business logic (HR programme Phase 2).

Owns the expense-claim lifecycle: an employee drafts a claim with line items
and submits it (ESS); HR/finance approves (optionally at a reduced amount) or
rejects it, then marks it paid.

No AI here, so no rule-#2 HITL gate — approval is a plain human decision. Money
is integer paise throughout (repo convention). Every mutation is audited.

Vendor-agnostic: raises ``ValueError`` / ``LookupError`` / ``PermissionError``
for the router (services ``CLAUDE.md`` invariants).
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.employee import Employee
from app.models.reimbursement import (
    ReimbursementCategory,
    ReimbursementClaim,
    ReimbursementItem,
    ReimbursementStatus,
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


# ── serialisers ───────────────────────────────────────────────────────
def _item_info(i: ReimbursementItem) -> dict[str, Any]:
    return {
        "id": i.id, "expense_date": i.expense_date, "description": i.description,
        "amount_paise": i.amount_paise, "receipt_name": i.receipt_name,
    }


def _claim_info(
    c: ReimbursementClaim, items: list[ReimbursementItem] | None = None
) -> dict[str, Any]:
    return {
        "id": c.id, "employee_id": c.employee_id, "employee_name": c.employee_name,
        "hospital_id": c.hospital_id, "category": c.category.value, "title": c.title,
        "description": c.description, "total_paise": c.total_paise,
        "approved_paise": c.approved_paise, "status": c.status.value,
        "submitted_at": c.submitted_at, "review_note": c.review_note,
        "paid_at": c.paid_at, "payment_ref": c.payment_ref,
        "items": [_item_info(i) for i in (items or [])],
    }


async def _load_items(db: AsyncSession, claim_id: uuid.UUID) -> list[ReimbursementItem]:
    return list((await db.execute(
        select(ReimbursementItem).where(ReimbursementItem.claim_id == claim_id)
        .order_by(ReimbursementItem.created_at)
    )).scalars().all())


# ── ESS (employee owns these) ─────────────────────────────────────────
async def create_claim(db: AsyncSession, user_id: uuid.UUID, payload) -> dict[str, Any]:
    emp = await _resolve_employee_by_user(db, user_id)
    items = payload.items or []
    total = sum(int(it.amount_paise) for it in items)
    claim = ReimbursementClaim(
        employee_id=emp.id, employee_name=emp.full_name, hospital_id=emp.hospital_id,
        category=_coerce(ReimbursementCategory, payload.category, "category"),
        title=payload.title, description=payload.description,
        total_paise=total, status=ReimbursementStatus.draft,
    )
    db.add(claim)
    await db.flush()
    for it in items:
        db.add(ReimbursementItem(
            claim_id=claim.id, expense_date=it.expense_date, description=it.description,
            amount_paise=int(it.amount_paise), receipt_name=it.receipt_name,
        ))
    await db.flush()
    _audit(db, user_id=user_id, action="reimbursement.create",
           resource_type="reimbursement_claim", resource_id=claim.id,
           metadata={"total_paise": total})
    await db.commit()
    return _claim_info(claim, await _load_items(db, claim.id))


async def submit_claim(db: AsyncSession, user_id: uuid.UUID, claim_id: uuid.UUID) -> dict[str, Any]:
    """Employee submits a draft for review.

    Raises:
        LookupError: claim / employee not found.
        PermissionError: not the owner.
        ValueError: not a draft, or empty claim.
    """
    claim = await db.get(ReimbursementClaim, claim_id)
    if claim is None:
        raise LookupError("Reimbursement claim not found")
    emp = await _resolve_employee_by_user(db, user_id)
    if claim.employee_id != emp.id:
        raise PermissionError("You can only submit your own claim")
    if claim.status != ReimbursementStatus.draft:
        raise ValueError(f"Claim is {claim.status.value}, not a draft")
    if claim.total_paise <= 0:
        raise ValueError("Cannot submit a claim with no expenses")
    claim.status = ReimbursementStatus.submitted
    claim.submitted_at = datetime.now(timezone.utc)
    await db.flush()
    _audit(db, user_id=user_id, action="reimbursement.submit",
           resource_type="reimbursement_claim", resource_id=claim.id)
    await db.commit()
    return _claim_info(claim, await _load_items(db, claim_id))


async def list_my_claims(db: AsyncSession, user_id: uuid.UUID) -> list[dict[str, Any]]:
    emp = await _resolve_employee_by_user(db, user_id)
    rows = (await db.execute(
        select(ReimbursementClaim).where(ReimbursementClaim.employee_id == emp.id)
        .order_by(ReimbursementClaim.created_at.desc())
    )).scalars().all()
    out: list[dict[str, Any]] = []
    for c in rows:
        out.append(_claim_info(c, await _load_items(db, c.id)))
    return out


# ── HR / finance review ───────────────────────────────────────────────
async def list_claims(db: AsyncSession, *, status: str | None = None) -> list[dict[str, Any]]:
    q = select(ReimbursementClaim)
    if status:
        q = q.where(ReimbursementClaim.status == _coerce(ReimbursementStatus, status, "status"))
    q = q.order_by(ReimbursementClaim.created_at.desc())
    rows = (await db.execute(q)).scalars().all()
    return [_claim_info(c) for c in rows]


async def get_claim(db: AsyncSession, claim_id: uuid.UUID) -> dict[str, Any]:
    claim = await db.get(ReimbursementClaim, claim_id)
    if claim is None:
        raise LookupError("Reimbursement claim not found")
    return _claim_info(claim, await _load_items(db, claim_id))


async def approve_claim(
    db: AsyncSession, claim_id: uuid.UUID, payload, actor_id: uuid.UUID | None
) -> dict[str, Any]:
    """Approve a submitted claim, optionally at a reduced amount.

    Raises:
        LookupError: claim not found.
        ValueError: not awaiting review, or approved amount out of range.
    """
    claim = await db.get(ReimbursementClaim, claim_id)
    if claim is None:
        raise LookupError("Reimbursement claim not found")
    if claim.status != ReimbursementStatus.submitted:
        raise ValueError(f"Claim is {claim.status.value}, not awaiting review")
    approved = payload.approved_paise if payload.approved_paise is not None else claim.total_paise
    if approved < 0 or approved > claim.total_paise:
        raise ValueError("Approved amount must be between 0 and the claimed total")
    claim.status = ReimbursementStatus.approved
    claim.approved_paise = int(approved)
    claim.review_note = payload.note
    claim.reviewed_by = actor_id
    await db.flush()
    _audit(db, user_id=actor_id, action="reimbursement.approve",
           resource_type="reimbursement_claim", resource_id=claim.id,
           metadata={"approved_paise": int(approved)})
    await db.commit()
    return _claim_info(claim, await _load_items(db, claim_id))


async def reject_claim(
    db: AsyncSession, claim_id: uuid.UUID, note: str | None, actor_id: uuid.UUID | None
) -> dict[str, Any]:
    claim = await db.get(ReimbursementClaim, claim_id)
    if claim is None:
        raise LookupError("Reimbursement claim not found")
    if claim.status != ReimbursementStatus.submitted:
        raise ValueError(f"Claim is {claim.status.value}, not awaiting review")
    claim.status = ReimbursementStatus.rejected
    claim.review_note = note
    claim.reviewed_by = actor_id
    await db.flush()
    _audit(db, user_id=actor_id, action="reimbursement.reject",
           resource_type="reimbursement_claim", resource_id=claim.id)
    await db.commit()
    return _claim_info(claim, await _load_items(db, claim_id))


async def pay_claim(
    db: AsyncSession, claim_id: uuid.UUID, payment_ref: str | None, actor_id: uuid.UUID | None
) -> dict[str, Any]:
    """Mark an approved claim as paid.

    Raises:
        LookupError: claim not found.
        ValueError: not approved.
    """
    claim = await db.get(ReimbursementClaim, claim_id)
    if claim is None:
        raise LookupError("Reimbursement claim not found")
    if claim.status != ReimbursementStatus.approved:
        raise ValueError(f"Claim is {claim.status.value}, not approved for payment")
    claim.status = ReimbursementStatus.paid
    claim.paid_at = datetime.now(timezone.utc)
    claim.payment_ref = payment_ref
    await db.flush()
    _audit(db, user_id=actor_id, action="reimbursement.pay",
           resource_type="reimbursement_claim", resource_id=claim.id,
           metadata={"payment_ref": payment_ref})
    await db.commit()
    return _claim_info(claim, await _load_items(db, claim_id))
