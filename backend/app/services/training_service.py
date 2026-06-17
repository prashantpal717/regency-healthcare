"""Training / L&D business logic (HR programme Phase 2).

Owns the L&D lifecycle: HR maintains a course catalogue, schedules sessions,
nominates employees, and marks completion (which computes the recurrence
``expires_on``). Completed non-expired mandatory training feeds the NABH
HRM.TRAINING evidence element (A3).

No AI here — the value is the operational catalogue + NABH evidence, so there
is no LLM call and therefore no HITL gate (root ``CLAUDE.md`` rule #2 applies
only where AI touches). Every mutation is audited.

Vendor-agnostic: raises ``ValueError`` / ``LookupError`` for the router
(services ``CLAUDE.md`` invariants).
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.employee import Employee
from app.models.training import (
    TrainingCategory,
    TrainingCourse,
    TrainingRecord,
    TrainingRecordStatus,
    TrainingSession,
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
def _course_info(c: TrainingCourse) -> dict[str, Any]:
    return {
        "id": c.id, "title": c.title, "category": c.category.value,
        "description": c.description, "is_mandatory": c.is_mandatory,
        "validity_days": c.validity_days, "is_active": c.is_active,
    }


def _session_info(s: TrainingSession, course: TrainingCourse | None = None) -> dict[str, Any]:
    return {
        "id": s.id, "course_id": s.course_id,
        "course_title": course.title if course else None,
        "scheduled_on": s.scheduled_on, "faculty": s.faculty, "venue": s.venue,
        "capacity": s.capacity, "status": s.status.value,
    }


def _record_info(r: TrainingRecord) -> dict[str, Any]:
    today = date.today()
    expired = r.expires_on is not None and r.expires_on < today
    return {
        "id": r.id, "employee_id": r.employee_id, "employee_name": r.employee_name,
        "course_id": r.course_id, "session_id": r.session_id, "course_title": r.course_title,
        "is_mandatory": r.is_mandatory, "status": r.status.value,
        "completed_on": r.completed_on, "expires_on": r.expires_on,
        "expired": expired, "score": r.score,
    }


# ── courses ───────────────────────────────────────────────────────────
async def list_courses(db: AsyncSession) -> list[dict[str, Any]]:
    rows = (await db.execute(
        select(TrainingCourse).where(TrainingCourse.is_active.is_(True))
        .order_by(TrainingCourse.created_at.desc())
    )).scalars().all()
    return [_course_info(c) for c in rows]


async def create_course(db: AsyncSession, payload, actor_id: uuid.UUID | None) -> dict[str, Any]:
    course = TrainingCourse(
        title=payload.title,
        category=_coerce(TrainingCategory, payload.category, "category"),
        description=payload.description,
        is_mandatory=bool(payload.is_mandatory),
        validity_days=payload.validity_days,
    )
    db.add(course)
    await db.flush()
    _audit(db, user_id=actor_id, action="training_course.create",
           resource_type="training_course", resource_id=course.id, metadata={"title": course.title})
    await db.commit()
    return _course_info(course)


# ── sessions ──────────────────────────────────────────────────────────
async def list_sessions(db: AsyncSession) -> list[dict[str, Any]]:
    rows = (await db.execute(
        select(TrainingSession, TrainingCourse)
        .join(TrainingCourse, TrainingCourse.id == TrainingSession.course_id)
        .order_by(TrainingSession.created_at.desc())
    )).all()
    return [_session_info(s, c) for s, c in rows]


async def schedule_session(db: AsyncSession, payload, actor_id: uuid.UUID | None) -> dict[str, Any]:
    course = await db.get(TrainingCourse, payload.course_id)
    if course is None:
        raise LookupError("Training course not found")
    session = TrainingSession(
        course_id=course.id, scheduled_on=payload.scheduled_on,
        faculty=payload.faculty, venue=payload.venue, capacity=payload.capacity,
        created_by=actor_id,
    )
    db.add(session)
    await db.flush()
    _audit(db, user_id=actor_id, action="training_session.schedule",
           resource_type="training_session", resource_id=session.id,
           metadata={"course_id": str(course.id)})
    await db.commit()
    return _session_info(session, course)


# ── records (nomination + completion) ─────────────────────────────────
async def nominate(db: AsyncSession, payload, actor_id: uuid.UUID | None) -> list[dict[str, Any]]:
    """Nominate one or more employees to a session (idempotent per employee)."""
    session = await db.get(TrainingSession, payload.session_id)
    if session is None:
        raise LookupError("Training session not found")
    course = await db.get(TrainingCourse, session.course_id)
    if course is None:
        raise LookupError("Training course not found")

    out: list[dict[str, Any]] = []
    for emp_id in payload.employee_ids:
        emp = await db.get(Employee, emp_id)
        if emp is None:
            raise LookupError(f"Employee not found: {emp_id}")
        existing = (await db.execute(
            select(TrainingRecord).where(
                TrainingRecord.session_id == session.id,
                TrainingRecord.employee_id == emp.id,
            )
        )).scalar_one_or_none()
        if existing is not None:
            out.append(_record_info(existing))
            continue
        rec = TrainingRecord(
            employee_id=emp.id, employee_name=emp.full_name, course_id=course.id,
            session_id=session.id, course_title=course.title, is_mandatory=course.is_mandatory,
            status=TrainingRecordStatus.nominated, created_by=actor_id,
        )
        db.add(rec)
        await db.flush()
        out.append(_record_info(rec))
    _audit(db, user_id=actor_id, action="training.nominate",
           resource_type="training_session", resource_id=session.id,
           metadata={"count": len(payload.employee_ids)})
    await db.commit()
    return out


async def mark_completion(
    db: AsyncSession, record_id: uuid.UUID, payload, actor_id: uuid.UUID | None
) -> dict[str, Any]:
    """Mark a nominated record completed and compute its expiry from validity.

    Raises:
        LookupError: record not found.
        ValueError: record already cancelled.
    """
    rec = await db.get(TrainingRecord, record_id)
    if rec is None:
        raise LookupError("Training record not found")
    if rec.status == TrainingRecordStatus.cancelled:
        raise ValueError("Training record is cancelled")

    completed_on = payload.completed_on or date.today()
    course = await db.get(TrainingCourse, rec.course_id)
    validity = course.validity_days if course else None
    rec.status = TrainingRecordStatus.completed
    rec.completed_on = completed_on
    rec.expires_on = completed_on + timedelta(days=validity) if validity else None
    rec.score = payload.score
    await db.flush()
    _audit(db, user_id=actor_id, action="training.complete",
           resource_type="training_record", resource_id=rec.id,
           metadata={"course_id": str(rec.course_id)})
    await db.commit()
    return _record_info(rec)


async def list_records(
    db: AsyncSession, *, employee_id: uuid.UUID | None = None,
    session_id: uuid.UUID | None = None, status: str | None = None,
) -> list[dict[str, Any]]:
    q = select(TrainingRecord)
    if employee_id:
        q = q.where(TrainingRecord.employee_id == employee_id)
    if session_id:
        q = q.where(TrainingRecord.session_id == session_id)
    if status:
        q = q.where(TrainingRecord.status == _coerce(TrainingRecordStatus, status, "status"))
    q = q.order_by(TrainingRecord.created_at.desc())
    rows = (await db.execute(q)).scalars().all()
    return [_record_info(r) for r in rows]


# ── ESS ───────────────────────────────────────────────────────────────
async def list_my_records(db: AsyncSession, user_id: uuid.UUID) -> list[dict[str, Any]]:
    emp = await _resolve_employee_by_user(db, user_id)
    return await list_records(db, employee_id=emp.id)
