"""Attendance & shift business logic (HR programme S2).

Owns shifts, the roster (shift assignments), and attendance records.
Attendance is one row per employee-day (upserted). Mutations write an
:class:`AuditLog` row (UUIDs only).
"""

from __future__ import annotations

import uuid
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.attendance import (
    AttendanceRecord,
    AttendanceSource,
    AttendanceStatus,
    Shift,
    ShiftAssignment,
)
from app.models.audit_log import AuditLog
from app.models.employee import Employee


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
            resource_type="attendance",
            resource_id=resource_id,
            metadata_=metadata or {},
        )
    )


async def _resolve_employee_id(db: AsyncSession, user_id: uuid.UUID) -> uuid.UUID:
    emp = (
        await db.execute(select(Employee.id).where(Employee.user_id == user_id))
    ).scalar_one_or_none()
    if emp is None:
        raise LookupError("No employee profile linked to this account")
    return emp


# ── shifts ────────────────────────────────────────────────────────────
def _shift_row(s: Shift) -> dict[str, Any]:
    return {
        "id": s.id, "name_en": s.name_en, "name_hi": s.name_hi, "code": s.code,
        "start_time": s.start_time, "end_time": s.end_time, "is_active": s.is_active,
    }


async def list_shifts(db: AsyncSession) -> list[dict[str, Any]]:
    q = select(Shift).where(Shift.is_active.is_(True)).order_by(Shift.start_time)
    rows = (await db.execute(q)).scalars().all()
    return [_shift_row(s) for s in rows]


async def create_shift(db: AsyncSession, payload, actor_id: uuid.UUID | None) -> dict[str, Any]:
    s = Shift(
        hospital_id=payload.hospital_id,
        name_en=payload.name_en,
        name_hi=payload.name_hi,
        code=payload.code,
        start_time=payload.start_time,
        end_time=payload.end_time,
    )
    db.add(s)
    await db.flush()
    await db.commit()
    return _shift_row(s)


# ── roster (shift assignments) ────────────────────────────────────────
async def assign_shift(db: AsyncSession, payload, actor_id: uuid.UUID | None) -> dict[str, Any]:
    if not await db.get(Employee, payload.employee_id):
        raise LookupError("Employee not found")
    shift = await db.get(Shift, payload.shift_id)
    if shift is None:
        raise LookupError("Shift not found")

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
        existing.notes = payload.notes
        sa = existing
    else:
        sa = ShiftAssignment(
            employee_id=payload.employee_id,
            shift_id=payload.shift_id,
            date=payload.date,
            notes=payload.notes,
        )
        db.add(sa)
    await db.flush()
    _audit(db, user_id=actor_id, action="roster.assign", resource_id=sa.id)
    await db.commit()
    return {
        "id": sa.id, "date": sa.date, "shift_id": shift.id, "shift_name_en": shift.name_en,
        "start_time": shift.start_time, "end_time": shift.end_time, "employee_id": sa.employee_id,
    }


async def list_assignments(
    db: AsyncSession,
    *,
    employee_id: uuid.UUID,
    date_from: date | None = None,
    date_to: date | None = None,
) -> list[dict[str, Any]]:
    q = select(ShiftAssignment).where(ShiftAssignment.employee_id == employee_id)
    if date_from:
        q = q.where(ShiftAssignment.date >= date_from)
    if date_to:
        q = q.where(ShiftAssignment.date <= date_to)
    q = q.order_by(ShiftAssignment.date)
    rows = (await db.execute(q)).scalars().all()
    out: list[dict[str, Any]] = []
    for sa in rows:
        shift = await db.get(Shift, sa.shift_id)
        out.append(
            {
                "id": sa.id, "date": sa.date, "shift_id": sa.shift_id,
                "shift_name_en": shift.name_en if shift else "",
                "start_time": shift.start_time if shift else None,
                "end_time": shift.end_time if shift else None,
                "employee_id": sa.employee_id,
            }
        )
    return out


# ── attendance ────────────────────────────────────────────────────────
def _record_row(r: AttendanceRecord) -> dict[str, Any]:
    return {
        "id": r.id, "employee_id": r.employee_id, "date": r.date,
        "check_in": r.check_in, "check_out": r.check_out,
        "status": r.status.value, "source": r.source.value,
        "worked_minutes": r.worked_minutes, "is_regularized": r.is_regularized,
    }


async def record_attendance(
    db: AsyncSession, payload, actor_id: uuid.UUID | None
) -> dict[str, Any]:
    if not await db.get(Employee, payload.employee_id):
        raise LookupError("Employee not found")
    try:
        status = AttendanceStatus(payload.status)
    except ValueError as exc:
        raise ValueError(f"Invalid status: {payload.status!r}") from exc
    try:
        source = AttendanceSource(payload.source)
    except ValueError as exc:
        raise ValueError(f"Invalid source: {payload.source!r}") from exc

    worked = None
    if payload.check_in and payload.check_out:
        worked = max(0, int((payload.check_out - payload.check_in).total_seconds() // 60))

    existing = (
        await db.execute(
            select(AttendanceRecord).where(
                AttendanceRecord.employee_id == payload.employee_id,
                AttendanceRecord.date == payload.date,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        existing.status = status
        existing.source = source
        existing.check_in = payload.check_in
        existing.check_out = payload.check_out
        existing.worked_minutes = worked
        existing.marked_by = actor_id
        rec = existing
    else:
        rec = AttendanceRecord(
            employee_id=payload.employee_id,
            date=payload.date,
            status=status,
            source=source,
            check_in=payload.check_in,
            check_out=payload.check_out,
            worked_minutes=worked,
            marked_by=actor_id,
        )
        db.add(rec)
    await db.flush()
    _audit(db, user_id=actor_id, action="attendance.record", resource_id=rec.id,
           metadata={"status": status.value})
    await db.commit()
    return _record_row(rec)


async def get_attendance(
    db: AsyncSession,
    *,
    employee_id: uuid.UUID,
    date_from: date | None = None,
    date_to: date | None = None,
) -> dict[str, Any]:
    q = select(AttendanceRecord).where(AttendanceRecord.employee_id == employee_id)
    if date_from:
        q = q.where(AttendanceRecord.date >= date_from)
    if date_to:
        q = q.where(AttendanceRecord.date <= date_to)
    q = q.order_by(AttendanceRecord.date.desc())
    rows = (await db.execute(q)).scalars().all()

    counts = {s.value: 0 for s in AttendanceStatus}
    for r in rows:
        counts[r.status.value] += 1
    return {
        "present": counts["present"],
        "absent": counts["absent"],
        "late": counts["late"],
        "on_leave": counts["on_leave"],
        "week_off": counts["week_off"],
        "holiday": counts["holiday"],
        "half_day": counts["half_day"],
        "total": len(rows),
        "records": [_record_row(r) for r in rows],
    }


# ── ESS wrappers (resolve employee from the signed-in user) ───────────
async def get_my_attendance(
    db: AsyncSession, user_id: uuid.UUID, date_from: date | None, date_to: date | None
) -> dict[str, Any]:
    emp_id = await _resolve_employee_id(db, user_id)
    return await get_attendance(db, employee_id=emp_id, date_from=date_from, date_to=date_to)


async def get_my_roster(
    db: AsyncSession, user_id: uuid.UUID, date_from: date | None, date_to: date | None
) -> list[dict[str, Any]]:
    emp_id = await _resolve_employee_id(db, user_id)
    return await list_assignments(db, employee_id=emp_id, date_from=date_from, date_to=date_to)
