"""CME / CPD tracking logic (HR programme P3.S3 — moat).

Captures continuing-education credits and rolls them up per clinician into a
renewal-eligibility summary. The required-credit threshold is an
**illustrative** default — like the statutory rates, it must be verified
against the relevant council's CME policy (NMC / State Medical Council /
Nursing Council) before operational use. See
``docs/employee-hr-erp-portal-design.md`` §6/§9.

Vendor-agnostic — raises ``ValueError`` / ``LookupError`` for the router.
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.duty import CmeCategory, CmeRecord
from app.models.employee import Employee, LicenseType

# Illustrative annual CME credit target — VERIFY against the council's policy.
DEFAULT_REQUIRED_CREDITS = 30.0
DEFAULT_WINDOW_DAYS = 365


def _audit(db: AsyncSession, *, user_id, action, resource_id, metadata=None) -> None:
    db.add(
        AuditLog(
            id=uuid.uuid4(), user_id=user_id, action=action,
            resource_type="cme", resource_id=resource_id, metadata_=metadata or {},
        )
    )


def _coerce(enum_cls, value: str, field: str):
    try:
        return enum_cls(value)
    except ValueError as exc:
        raise ValueError(f"Invalid {field}: {value!r}") from exc


def _info(rec: CmeRecord, emp: Employee | None) -> dict[str, Any]:
    return {
        "id": rec.id,
        "employee_id": rec.employee_id,
        "employee_name": emp.full_name if emp else None,
        "title": rec.title,
        "provider": rec.provider,
        "category": rec.category.value,
        "credits": rec.credits,
        "activity_date": rec.activity_date,
        "license_type": rec.license_type.value if rec.license_type else None,
        "certificate_url": rec.certificate_url,
        "is_verified": rec.is_verified,
    }


async def create_cme(db: AsyncSession, payload, actor_id: uuid.UUID | None) -> dict[str, Any]:
    emp = await db.get(Employee, payload.employee_id)
    if emp is None:
        raise LookupError("Employee not found")
    category = _coerce(CmeCategory, payload.category, "category")
    license_type = (
        _coerce(LicenseType, payload.license_type, "license_type")
        if payload.license_type
        else None
    )
    rec = CmeRecord(
        employee_id=emp.id,
        title=payload.title,
        provider=payload.provider,
        category=category,
        credits=payload.credits,
        activity_date=payload.activity_date,
        license_type=license_type,
        certificate_url=payload.certificate_url,
    )
    db.add(rec)
    await db.flush()
    _audit(db, user_id=actor_id, action="cme.create", resource_id=rec.id,
           metadata={"employee_id": str(emp.id), "credits": payload.credits})
    await db.commit()
    return _info(rec, emp)


async def list_cme(
    db: AsyncSession, employee_id: uuid.UUID | None = None
) -> list[dict[str, Any]]:
    q = select(CmeRecord)
    if employee_id:
        q = q.where(CmeRecord.employee_id == employee_id)
    q = q.order_by(CmeRecord.activity_date.desc())
    rows = (await db.execute(q)).scalars().all()
    out: list[dict[str, Any]] = []
    for rec in rows:
        emp = await db.get(Employee, rec.employee_id)
        out.append(_info(rec, emp))
    return out


async def summary(
    db: AsyncSession,
    employee_id: uuid.UUID,
    *,
    required_credits: float | None = None,
    window_days: int = DEFAULT_WINDOW_DAYS,
) -> dict[str, Any]:
    """Roll up an employee's CME credits in the trailing window vs the target.

    Raises:
        LookupError: employee not found.
    """
    emp = await db.get(Employee, employee_id)
    if emp is None:
        raise LookupError("Employee not found")

    required = DEFAULT_REQUIRED_CREDITS if required_credits is None else required_credits
    window_to = date.today()
    window_from = window_to - timedelta(days=window_days)

    rows = (
        await db.execute(
            select(CmeRecord)
            .where(
                CmeRecord.employee_id == employee_id,
                CmeRecord.activity_date >= window_from,
                CmeRecord.activity_date <= window_to,
            )
            .order_by(CmeRecord.activity_date.desc())
        )
    ).scalars().all()
    total = round(sum(r.credits for r in rows), 2)
    return {
        "employee_id": employee_id,
        "employee_name": emp.full_name,
        "window_from": window_from,
        "window_to": window_to,
        "total_credits": total,
        "required_credits": required,
        "eligible": total >= required,
        "shortfall": round(max(0.0, required - total), 2),
        "records": [_info(r, emp) for r in rows],
    }


# ── ESS ───────────────────────────────────────────────────────────────
async def _resolve_employee_id(db: AsyncSession, user_id: uuid.UUID) -> uuid.UUID:
    emp = (
        await db.execute(select(Employee.id).where(Employee.user_id == user_id))
    ).scalar_one_or_none()
    if emp is None:
        raise LookupError("No employee profile linked to this account")
    return emp


async def get_my_summary(
    db: AsyncSession, user_id: uuid.UUID, required_credits: float | None = None
) -> dict[str, Any]:
    emp_id = await _resolve_employee_id(db, user_id)
    return await summary(db, emp_id, required_credits=required_credits)
