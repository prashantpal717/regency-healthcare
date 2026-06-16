"""On-call / emergency-duty rota logic (HR programme P3.S3 — moat).

The on-call rota is separate from the fixed shift roster (P3.S2): it records
who is *available if needed* to cover a ward on a date, in a primary / backup
/ specialist role. One clinician per (department, date, role) — re-posting the
same slot reassigns it. Mutations write an :class:`AuditLog` row.

Vendor-agnostic — raises ``ValueError`` / ``LookupError`` for the router.
"""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.duty import OnCallAssignment, OnCallRole
from app.models.employee import Department, Employee


def _audit(db: AsyncSession, *, user_id, action, resource_id, metadata=None) -> None:
    db.add(
        AuditLog(
            id=uuid.uuid4(), user_id=user_id, action=action,
            resource_type="oncall", resource_id=resource_id, metadata_=metadata or {},
        )
    )


def _coerce_role(value: str) -> OnCallRole:
    try:
        return OnCallRole(value)
    except ValueError as exc:
        raise ValueError(f"Invalid on-call role: {value!r}") from exc


async def _info(db: AsyncSession, oc: OnCallAssignment) -> dict[str, Any]:
    dept = await db.get(Department, oc.department_id)
    emp = await db.get(Employee, oc.employee_id)
    return {
        "id": oc.id,
        "department_id": oc.department_id,
        "department_name_en": dept.name_en if dept else None,
        "employee_id": oc.employee_id,
        "employee_name": emp.full_name if emp else None,
        "date": oc.date,
        "role": oc.role.value,
        "contact_phone": oc.contact_phone,
        "notes": oc.notes,
    }


async def create_oncall(db: AsyncSession, payload, actor_id: uuid.UUID | None) -> dict[str, Any]:
    """Assign (or reassign) an on-call slot for a ward × date × role."""
    if not await db.get(Department, payload.department_id):
        raise LookupError("Department not found")
    if not await db.get(Employee, payload.employee_id):
        raise LookupError("Employee not found")
    role = _coerce_role(payload.role)

    existing = (
        await db.execute(
            select(OnCallAssignment).where(
                OnCallAssignment.department_id == payload.department_id,
                OnCallAssignment.date == payload.date,
                OnCallAssignment.role == role,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        existing.employee_id = payload.employee_id
        existing.contact_phone = payload.contact_phone
        existing.notes = payload.notes
        oc = existing
    else:
        oc = OnCallAssignment(
            department_id=payload.department_id,
            employee_id=payload.employee_id,
            date=payload.date,
            role=role,
            contact_phone=payload.contact_phone,
            notes=payload.notes,
        )
        db.add(oc)
    await db.flush()
    _audit(db, user_id=actor_id, action="oncall.assign", resource_id=oc.id)
    await db.commit()
    return await _info(db, oc)


async def list_oncall(
    db: AsyncSession,
    *,
    department_id: uuid.UUID | None = None,
    on: date | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
) -> list[dict[str, Any]]:
    q = select(OnCallAssignment)
    if department_id:
        q = q.where(OnCallAssignment.department_id == department_id)
    if on:
        q = q.where(OnCallAssignment.date == on)
    if date_from:
        q = q.where(OnCallAssignment.date >= date_from)
    if date_to:
        q = q.where(OnCallAssignment.date <= date_to)
    q = q.order_by(OnCallAssignment.date, OnCallAssignment.role)
    rows = (await db.execute(q)).scalars().all()
    return [await _info(db, oc) for oc in rows]


# ── ESS ───────────────────────────────────────────────────────────────
async def get_my_oncall(
    db: AsyncSession, user_id: uuid.UUID, date_from: date | None, date_to: date | None
) -> list[dict[str, Any]]:
    emp = (
        await db.execute(select(Employee.id).where(Employee.user_id == user_id))
    ).scalar_one_or_none()
    if emp is None:
        raise LookupError("No employee profile linked to this account")
    q = select(OnCallAssignment).where(OnCallAssignment.employee_id == emp)
    if date_from:
        q = q.where(OnCallAssignment.date >= date_from)
    if date_to:
        q = q.where(OnCallAssignment.date <= date_to)
    q = q.order_by(OnCallAssignment.date)
    rows = (await db.execute(q)).scalars().all()
    return [await _info(db, oc) for oc in rows]
