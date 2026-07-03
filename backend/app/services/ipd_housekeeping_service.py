"""IPD housekeeping / bed-turnover service (G5).

``BedStatus.cleaning`` already exists on the bed lifecycle; this module is
what makes it *accountable* — a dispatched task per turnover, tracked
pending → in_progress → done, with completion being the only thing that
flips the bed back to ``vacant`` (a bed is never silently re-bookable
mid-turnover).

Design (per ``services/CLAUDE.md``): no FastAPI imports, domain errors as
``ValueError``/``LookupError``. Deliberately has **no** dependency on
:mod:`app.services.ipd_service` (models only) so ``ipd_service`` can call
:func:`dispatch_task` from ``discharge_admission``/``transfer_admission``
without a circular import.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ipd import Bed, BedStatus, HousekeepingTask, HousekeepingTaskStatus, Ward


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def _task_dict(db: AsyncSession, task: HousekeepingTask) -> dict[str, Any]:
    bed = await db.get(Bed, task.bed_id)
    ward = await db.get(Ward, bed.ward_id) if bed else None
    return {
        "id": task.id,
        "bed_id": task.bed_id,
        "bed_number": bed.bed_number if bed else None,
        "ward_name": ward.name_en if ward else None,
        "admission_id": task.admission_id,
        "status": task.status.value,
        "assigned_to": task.assigned_to,
        "started_at": task.started_at,
        "completed_at": task.completed_at,
        "created_at": task.created_at,
    }


async def dispatch_task(
    db: AsyncSession, *, bed_id: UUID, admission_id: UUID | None = None
) -> dict[str, Any] | None:
    """Create a turnover task for a bed that just went ``cleaning``.

    Idempotent: a bed already carrying an open (pending/in_progress) task
    doesn't get a second one queued behind it.
    """
    existing = (
        await db.execute(
            select(HousekeepingTask).where(
                HousekeepingTask.bed_id == bed_id,
                HousekeepingTask.status != HousekeepingTaskStatus.done,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return await _task_dict(db, existing)

    task = HousekeepingTask(bed_id=bed_id, admission_id=admission_id)
    db.add(task)
    await db.flush()
    return await _task_dict(db, task)


async def list_tasks(
    db: AsyncSession, *, status: str | None = None, ward_id: UUID | None = None
) -> list[dict[str, Any]]:
    """List turnover tasks, newest first; optionally filter status/ward."""
    stmt = select(HousekeepingTask)
    if status is not None:
        stmt = stmt.where(HousekeepingTask.status == status)
    if ward_id is not None:
        stmt = stmt.join(Bed, HousekeepingTask.bed_id == Bed.id).where(Bed.ward_id == ward_id)
    rows = (await db.execute(stmt.order_by(HousekeepingTask.created_at.desc()))).scalars().all()
    return [await _task_dict(db, t) for t in rows]


async def update_task(
    db: AsyncSession,
    task_id: UUID,
    *,
    status: str,
    assigned_to: UUID | None = None,
) -> dict[str, Any]:
    """Move a task pending → in_progress → done.

    Completing a task is what flips the bed ``cleaning → vacant`` — the
    only path back to bookable (guards against a bed re-entering rotation
    while housekeeping is still mid-turnover).

    Raises:
        LookupError: Task not found.
        ValueError: ``status`` isn't a recognised task status, or the task
            is already ``done`` (closed tasks are immutable).
    """
    task = await db.get(HousekeepingTask, task_id)
    if task is None:
        raise LookupError("Housekeeping task not found")
    if task.status == HousekeepingTaskStatus.done:
        raise ValueError("Task is already complete")
    try:
        target = HousekeepingTaskStatus(status)
    except ValueError as exc:
        raise ValueError(f"Unknown task status: {status}") from exc

    if assigned_to is not None:
        task.assigned_to = assigned_to
    if target == HousekeepingTaskStatus.in_progress and task.started_at is None:
        task.started_at = _now()
    if target == HousekeepingTaskStatus.done:
        task.completed_at = _now()
        bed = await db.get(Bed, task.bed_id)
        if bed is not None and bed.status == BedStatus.cleaning:
            bed.status = BedStatus.vacant
    task.status = target
    await db.flush()
    return await _task_dict(db, task)
