"""Clinical rostering & skill-mix safety logic (HR programme P3.S2 — moat).

Builds on the S2 roster (``shift_assignments``, now department-scoped) and the
P3.S1 credentialing data. Owns:

* **Requirements** — the per-ward × shift skill-mix policy (head-count floors
  + an optional required clinical privilege).
* **Ward assignment** — place a clinician on a ward-shift-date. This *flags*
  but never *blocks*: managers retain override authority (real rostering
  needs it), and the safety report surfaces any gap.
* **Safety evaluation** — for a ward + date, score each shift ``safe`` /
  ``understaffed`` / ``unsafe`` (unsafe = nobody on duty holds the privilege
  the ward requires) with human-readable issues.

Nurse / doctor classification is pragmatic: a *doctor* is an employee linked
to a ``Doctor`` row; a *nurse* is one whose designation name mentions "nurse".

Vendor-agnostic — raises ``ValueError`` / ``LookupError`` for the router.
"""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.attendance import Shift, ShiftAssignment
from app.models.audit_log import AuditLog
from app.models.credentialing import ClinicalPrivilege, GrantStatus, PrivilegeGrant
from app.models.employee import Department, Designation, Employee
from app.models.rostering import StaffingRequirement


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
            resource_type="roster",
            resource_id=resource_id,
            metadata_=metadata or {},
        )
    )


# ── requirements ──────────────────────────────────────────────────────
async def _requirement_info(db: AsyncSession, req: StaffingRequirement) -> dict[str, Any]:
    dept = await db.get(Department, req.department_id)
    shift = await db.get(Shift, req.shift_id)
    priv = (
        await db.get(ClinicalPrivilege, req.required_privilege_id)
        if req.required_privilege_id
        else None
    )
    return {
        "id": req.id,
        "department_id": req.department_id,
        "department_name_en": dept.name_en if dept else None,
        "shift_id": req.shift_id,
        "shift_name_en": shift.name_en if shift else None,
        "min_total": req.min_total,
        "min_nurses": req.min_nurses,
        "min_doctors": req.min_doctors,
        "required_privilege_id": req.required_privilege_id,
        "required_privilege_name_en": priv.name_en if priv else None,
        "notes": req.notes,
        "is_active": req.is_active,
    }


async def list_requirements(
    db: AsyncSession, department_id: uuid.UUID | None = None
) -> list[dict[str, Any]]:
    q = select(StaffingRequirement).where(StaffingRequirement.is_active.is_(True))
    if department_id:
        q = q.where(StaffingRequirement.department_id == department_id)
    rows = (await db.execute(q)).scalars().all()
    return [await _requirement_info(db, r) for r in rows]


async def upsert_requirement(
    db: AsyncSession, payload, actor_id: uuid.UUID | None
) -> dict[str, Any]:
    """Create or replace the skill-mix policy for a department × shift."""
    if not await db.get(Department, payload.department_id):
        raise LookupError("Department not found")
    if not await db.get(Shift, payload.shift_id):
        raise LookupError("Shift not found")
    if payload.required_privilege_id and not await db.get(
        ClinicalPrivilege, payload.required_privilege_id
    ):
        raise LookupError("Required privilege not found")

    existing = (
        await db.execute(
            select(StaffingRequirement).where(
                StaffingRequirement.department_id == payload.department_id,
                StaffingRequirement.shift_id == payload.shift_id,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        req = existing
        req.min_total = payload.min_total
        req.min_nurses = payload.min_nurses
        req.min_doctors = payload.min_doctors
        req.required_privilege_id = payload.required_privilege_id
        req.notes = payload.notes
        req.is_active = True
    else:
        req = StaffingRequirement(
            department_id=payload.department_id,
            shift_id=payload.shift_id,
            min_total=payload.min_total,
            min_nurses=payload.min_nurses,
            min_doctors=payload.min_doctors,
            required_privilege_id=payload.required_privilege_id,
            notes=payload.notes,
        )
        db.add(req)
    await db.flush()
    _audit(db, user_id=actor_id, action="roster.requirement.upsert", resource_id=req.id)
    await db.commit()
    return await _requirement_info(db, req)


# ── ward assignment (flags, never blocks) ─────────────────────────────
async def assign_to_ward(db: AsyncSession, payload, actor_id: uuid.UUID | None) -> dict[str, Any]:
    if not await db.get(Employee, payload.employee_id):
        raise LookupError("Employee not found")
    shift = await db.get(Shift, payload.shift_id)
    if shift is None:
        raise LookupError("Shift not found")
    if not await db.get(Department, payload.department_id):
        raise LookupError("Department not found")

    # One shift per employee per day (the S2 unique constraint) — upsert.
    existing = (
        await db.execute(
            select(ShiftAssignment).where(
                ShiftAssignment.employee_id == payload.employee_id,
                ShiftAssignment.date == payload.date,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        existing.shift_id = payload.shift_id
        existing.department_id = payload.department_id
        existing.notes = payload.notes
        sa = existing
    else:
        sa = ShiftAssignment(
            employee_id=payload.employee_id,
            shift_id=payload.shift_id,
            department_id=payload.department_id,
            date=payload.date,
            notes=payload.notes,
        )
        db.add(sa)
    await db.flush()
    _audit(db, user_id=actor_id, action="roster.ward_assign", resource_id=sa.id)
    await db.commit()
    return {
        "id": sa.id, "date": sa.date, "shift_id": shift.id, "shift_name_en": shift.name_en,
        "start_time": shift.start_time, "end_time": shift.end_time, "employee_id": sa.employee_id,
    }


# ── safety evaluation ─────────────────────────────────────────────────
async def _classify(db: AsyncSession, emp_ids: list[uuid.UUID]) -> dict[uuid.UUID, dict[str, Any]]:
    """Return {employee_id: {name, is_nurse, is_doctor}} for the given ids."""
    out: dict[uuid.UUID, dict[str, Any]] = {}
    for eid in emp_ids:
        emp = await db.get(Employee, eid)
        if emp is None:
            continue
        desig = await db.get(Designation, emp.designation_id) if emp.designation_id else None
        is_nurse = bool(desig and "nurse" in (desig.name_en or "").lower())
        out[eid] = {
            "name": emp.full_name,
            "is_nurse": is_nurse,
            "is_doctor": emp.doctor_id is not None,
        }
    return out


async def _privilege_holders(
    db: AsyncSession, emp_ids: list[uuid.UUID], privilege_id: uuid.UUID, on: date
) -> set[uuid.UUID]:
    """Subset of ``emp_ids`` holding a current granted grant for ``privilege_id``."""
    if not emp_ids:
        return set()
    rows = (
        await db.execute(
            select(PrivilegeGrant.employee_id, PrivilegeGrant.expires_on).where(
                PrivilegeGrant.employee_id.in_(emp_ids),
                PrivilegeGrant.privilege_id == privilege_id,
                PrivilegeGrant.status == GrantStatus.granted,
            )
        )
    ).all()
    return {eid for eid, expires in rows if expires is None or expires >= on}


async def evaluate_safety(
    db: AsyncSession, department_id: uuid.UUID, on: date
) -> dict[str, Any]:
    """Score each shift in a ward for a date against its staffing requirement."""
    dept = await db.get(Department, department_id)
    if dept is None:
        raise LookupError("Department not found")

    # All shifts in play: those with a requirement + those actually rostered.
    reqs = (
        await db.execute(
            select(StaffingRequirement).where(
                StaffingRequirement.department_id == department_id,
                StaffingRequirement.is_active.is_(True),
            )
        )
    ).scalars().all()
    req_by_shift = {r.shift_id: r for r in reqs}

    assigns = (
        await db.execute(
            select(ShiftAssignment).where(
                ShiftAssignment.department_id == department_id,
                ShiftAssignment.date == on,
            )
        )
    ).scalars().all()
    assigns_by_shift: dict[uuid.UUID, list[ShiftAssignment]] = {}
    for a in assigns:
        assigns_by_shift.setdefault(a.shift_id, []).append(a)

    shift_ids = set(req_by_shift) | set(assigns_by_shift)
    shifts: list[dict[str, Any]] = []
    ward_safe = True

    for sid in shift_ids:
        shift = await db.get(Shift, sid)
        roster = assigns_by_shift.get(sid, [])
        emp_ids = [a.employee_id for a in roster]
        classes = await _classify(db, emp_ids)
        n_nurses = sum(1 for c in classes.values() if c["is_nurse"])
        n_doctors = sum(1 for c in classes.values() if c["is_doctor"])

        req = req_by_shift.get(sid)
        issues: list[str] = []
        priv_covered: bool | None = None
        priv_name = None

        if req is None:
            status = "unconfigured"
        else:
            if req.required_privilege_id:
                priv = await db.get(ClinicalPrivilege, req.required_privilege_id)
                priv_name = priv.name_en if priv else None
                holders = await _privilege_holders(db, emp_ids, req.required_privilege_id, on)
                priv_covered = len(holders) > 0
                if not priv_covered:
                    issues.append(f"No clinician on duty holds '{priv_name}'")
            if len(emp_ids) < req.min_total:
                issues.append(f"Below minimum staff ({len(emp_ids)}/{req.min_total})")
            if n_nurses < req.min_nurses:
                issues.append(f"Below minimum nurses ({n_nurses}/{req.min_nurses})")
            if n_doctors < req.min_doctors:
                issues.append(f"Below minimum doctors ({n_doctors}/{req.min_doctors})")

            if priv_covered is False:
                status = "unsafe"
            elif issues:
                status = "understaffed"
            else:
                status = "safe"
            if status != "safe":
                ward_safe = False

        shifts.append({
            "shift_id": sid,
            "shift_name_en": shift.name_en if shift else "",
            "start_time": shift.start_time if shift else None,
            "end_time": shift.end_time if shift else None,
            "assigned_total": len(emp_ids),
            "assigned_nurses": n_nurses,
            "assigned_doctors": n_doctors,
            "min_total": req.min_total if req else 0,
            "min_nurses": req.min_nurses if req else 0,
            "min_doctors": req.min_doctors if req else 0,
            "required_privilege_id": req.required_privilege_id if req else None,
            "required_privilege_name_en": priv_name,
            "required_privilege_covered": priv_covered,
            "status": status,
            "issues": issues,
            "entries": [
                {
                    "assignment_id": a.id,
                    "employee_id": a.employee_id,
                    "employee_name": classes.get(a.employee_id, {}).get("name", str(a.employee_id)),
                    "is_nurse": classes.get(a.employee_id, {}).get("is_nurse", False),
                    "is_doctor": classes.get(a.employee_id, {}).get("is_doctor", False),
                }
                for a in roster
            ],
        })

    # Stable order: by shift start time then name.
    shifts.sort(key=lambda s: (str(s["start_time"]), s["shift_name_en"]))
    return {
        "department_id": department_id,
        "department_name_en": dept.name_en,
        "date": on,
        "safe": ward_safe,
        "shifts": shifts,
    }
