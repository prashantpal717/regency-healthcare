"""Locum / contract clinician logic (HR programme P3.S4 — moat).

Owns the temporary-clinician engagement lifecycle and per-session pay:

* **Engagement** — create (``proposed``) → activate / complete / cancel.
  **Activation reuses the P3.S1 credential gate**: a locum cannot go ``active``
  without a current verified credentialing record (NABH — temporary clinicians
  are credential-checked like permanent staff). This mirrors the
  privilege-grant block and is non-negotiable.
* **Sessions** — log worked sessions under an active engagement; the payable
  amount is ``rate × units`` (a flat fee for a ``fixed`` engagement). Money in
  integer paise.

Every mutation writes an :class:`AuditLog` row. Vendor-agnostic — raises
``ValueError`` / ``LookupError`` for the router.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.employee import Department, Employee
from app.models.locum import LocumEngagement, LocumSession, LocumStatus, RateBasis
from app.services.credentialing_service import current_verified_record

_TERMINAL = {LocumStatus.completed, LocumStatus.cancelled}


def _audit(db: AsyncSession, *, user_id, action, resource_id, metadata=None) -> None:
    db.add(
        AuditLog(
            id=uuid.uuid4(), user_id=user_id, action=action,
            resource_type="locum", resource_id=resource_id, metadata_=metadata or {},
        )
    )


def _coerce(enum_cls, value: str, field: str):
    try:
        return enum_cls(value)
    except ValueError as exc:
        raise ValueError(f"Invalid {field}: {value!r}") from exc


def _session_amount(eng: LocumEngagement, units: float) -> int:
    """Payable paise for a session: a flat fee for ``fixed``, else rate × units."""
    if eng.rate_basis == RateBasis.fixed:
        return eng.rate_paise
    return int(round(eng.rate_paise * units))


def _session_info(s: LocumSession) -> dict[str, Any]:
    return {
        "id": s.id, "engagement_id": s.engagement_id, "date": s.date,
        "units": s.units, "amount_paise": s.amount_paise, "notes": s.notes, "is_paid": s.is_paid,
    }


async def _engagement_info(
    db: AsyncSession, eng: LocumEngagement, *, with_sessions: bool = False
) -> dict[str, Any]:
    emp = await db.get(Employee, eng.employee_id)
    dept = await db.get(Department, eng.department_id) if eng.department_id else None
    sessions = (
        await db.execute(
            select(LocumSession).where(LocumSession.engagement_id == eng.id).order_by(LocumSession.date)
        )
    ).scalars().all()
    total = sum(s.amount_paise for s in sessions)
    unpaid = sum(s.amount_paise for s in sessions if not s.is_paid)
    credentialed = await current_verified_record(db, eng.employee_id) is not None

    out = {
        "id": eng.id,
        "employee_id": eng.employee_id,
        "employee_name": emp.full_name if emp else None,
        "department_id": eng.department_id,
        "department_name_en": dept.name_en if dept else None,
        "agency": eng.agency,
        "start_date": eng.start_date,
        "end_date": eng.end_date,
        "rate_basis": eng.rate_basis.value,
        "rate_paise": eng.rate_paise,
        "status": eng.status.value,
        "notes": eng.notes,
        "activated_at": eng.activated_at,
        "credentialed": credentialed,
        "sessions_count": len(sessions),
        "total_payable_paise": total,
        "unpaid_paise": unpaid,
    }
    if with_sessions:
        out["sessions"] = [_session_info(s) for s in sessions]
    return out


# ── engagements ───────────────────────────────────────────────────────
async def create_engagement(db: AsyncSession, payload, actor_id: uuid.UUID | None) -> dict[str, Any]:
    emp = await db.get(Employee, payload.employee_id)
    if emp is None:
        raise LookupError("Employee not found")
    if payload.department_id and not await db.get(Department, payload.department_id):
        raise LookupError("Department not found")
    rate_basis = _coerce(RateBasis, payload.rate_basis, "rate_basis")
    if payload.end_date and payload.end_date < payload.start_date:
        raise ValueError("end_date cannot precede start_date")

    eng = LocumEngagement(
        employee_id=emp.id,
        department_id=payload.department_id,
        agency=payload.agency,
        start_date=payload.start_date,
        end_date=payload.end_date,
        rate_basis=rate_basis,
        rate_paise=payload.rate_paise,
        status=LocumStatus.proposed,
        notes=payload.notes,
        created_by=actor_id,
    )
    db.add(eng)
    await db.flush()
    _audit(db, user_id=actor_id, action="locum.create", resource_id=eng.id,
           metadata={"employee_id": str(emp.id)})
    await db.commit()
    return await _engagement_info(db, eng)


async def decide_engagement(
    db: AsyncSession, engagement_id: uuid.UUID, payload, actor_id: uuid.UUID | None
) -> dict[str, Any]:
    """Activate / complete / cancel an engagement.

    Activation enforces the credential gate (verified credentialing required).

    Raises:
        LookupError: engagement not found.
        ValueError: bad action, illegal transition, or missing credentialing.
    """
    eng = await db.get(LocumEngagement, engagement_id)
    if eng is None:
        raise LookupError("Engagement not found")

    action = payload.action.strip().lower()
    if action == "activate":
        if eng.status not in (LocumStatus.proposed, LocumStatus.credentialing):
            raise ValueError(f"Engagement is {eng.status.value}, cannot be activated")
        # Credential gate (NABH) — never activate an un-credentialed locum.
        if await current_verified_record(db, eng.employee_id) is None:
            raise ValueError(
                "Locum has no current verified credentialing record; "
                "complete credentialing before activating the engagement"
            )
        eng.status = LocumStatus.active
        eng.activated_at = datetime.now(timezone.utc)
    elif action == "complete":
        if eng.status != LocumStatus.active:
            raise ValueError(f"Engagement is {eng.status.value}, cannot be completed")
        eng.status = LocumStatus.completed
    elif action == "cancel":
        if eng.status in _TERMINAL:
            raise ValueError(f"Engagement is already {eng.status.value}")
        eng.status = LocumStatus.cancelled
    else:
        raise ValueError(f"Invalid action: {action!r} (expected 'activate', 'complete' or 'cancel')")

    if payload.notes:
        eng.notes = payload.notes
    await db.flush()
    _audit(db, user_id=actor_id, action=f"locum.{action}", resource_id=eng.id)
    await db.commit()
    return await _engagement_info(db, eng)


async def list_engagements(
    db: AsyncSession,
    *,
    status: str | None = None,
    department_id: uuid.UUID | None = None,
    employee_id: uuid.UUID | None = None,
) -> list[dict[str, Any]]:
    q = select(LocumEngagement)
    if status:
        q = q.where(LocumEngagement.status == _coerce(LocumStatus, status, "status"))
    if department_id:
        q = q.where(LocumEngagement.department_id == department_id)
    if employee_id:
        q = q.where(LocumEngagement.employee_id == employee_id)
    q = q.order_by(LocumEngagement.start_date.desc())
    rows = (await db.execute(q)).scalars().all()
    return [await _engagement_info(db, e) for e in rows]


async def get_engagement(db: AsyncSession, engagement_id: uuid.UUID) -> dict[str, Any]:
    eng = await db.get(LocumEngagement, engagement_id)
    if eng is None:
        raise LookupError("Engagement not found")
    return await _engagement_info(db, eng, with_sessions=True)


# ── sessions ──────────────────────────────────────────────────────────
async def log_session(
    db: AsyncSession, engagement_id: uuid.UUID, payload, actor_id: uuid.UUID | None
) -> dict[str, Any]:
    eng = await db.get(LocumEngagement, engagement_id)
    if eng is None:
        raise LookupError("Engagement not found")
    if eng.status != LocumStatus.active:
        raise ValueError(f"Engagement is {eng.status.value}; only active engagements accept sessions")

    s = LocumSession(
        engagement_id=eng.id,
        date=payload.date,
        units=payload.units,
        amount_paise=_session_amount(eng, payload.units),
        notes=payload.notes,
    )
    db.add(s)
    await db.flush()
    _audit(db, user_id=actor_id, action="locum.session.log", resource_id=s.id,
           metadata={"engagement_id": str(eng.id), "amount_paise": s.amount_paise})
    await db.commit()
    return _session_info(s)


async def mark_session_paid(
    db: AsyncSession, session_id: uuid.UUID, actor_id: uuid.UUID | None
) -> dict[str, Any]:
    s = await db.get(LocumSession, session_id)
    if s is None:
        raise LookupError("Session not found")
    s.is_paid = True
    await db.flush()
    _audit(db, user_id=actor_id, action="locum.session.paid", resource_id=s.id)
    await db.commit()
    return _session_info(s)


# ── ESS ───────────────────────────────────────────────────────────────
async def get_my_engagements(db: AsyncSession, user_id: uuid.UUID) -> list[dict[str, Any]]:
    emp = (
        await db.execute(select(Employee.id).where(Employee.user_id == user_id))
    ).scalar_one_or_none()
    if emp is None:
        raise LookupError("No employee profile linked to this account")
    return await list_engagements(db, employee_id=emp)
