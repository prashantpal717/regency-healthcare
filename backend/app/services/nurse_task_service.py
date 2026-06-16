"""Nursing task & shift-handover service (nurse-portal Phase 2).

Owns the bedside-execution workflow on top of the IPD admissions foundation:

- **Tasks** — create → assign → start → complete (a small state machine).
- **Handover** — draft → submitted → acknowledged SBAR notes, plus a HITL AI
  helper that *suggests* an SBAR draft from the live ward census. The draft is
  always nurse-reviewed before it is saved/submitted — it is never persisted
  automatically (root CLAUDE.md hard rule #2).

Design (``services/CLAUDE.md``): vendor-agnostic, domain errors as
``ValueError`` (→400) / ``LookupError`` (→404); audit via ``AuditMiddleware``.
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import get_llm_client
from app.ai.demo_client import DemoClient
from app.ai.prompts import NURSE_HANDOVER_DRAFT_SYSTEM
from app.models.ipd import Admission, AdmissionStatus, Bed, Ward
from app.models.nursing import (
    HandoverShift,
    HandoverStatus,
    NursingTask,
    NursingTaskStatus,
    NursingTaskType,
    ShiftHandover,
    TaskPriority,
)
from app.models.patient import Patient, Vital

log = structlog.get_logger()

_ACTIVE_TASK_STATUSES = (NursingTaskStatus.pending, NursingTaskStatus.in_progress)
# Allowed task transitions — the state machine guards illegal jumps.
_S = NursingTaskStatus
_TASK_TRANSITIONS: dict[NursingTaskStatus, set[NursingTaskStatus]] = {
    _S.pending: {_S.in_progress, _S.completed, _S.cancelled},
    _S.in_progress: {_S.completed, _S.cancelled, _S.pending},
    _S.completed: set(),
    _S.cancelled: set(),
}


def _now() -> datetime:
    return datetime.now(timezone.utc)


def _enum(value: str, enum_cls: Any, field: str) -> Any:
    try:
        return enum_cls(value)
    except ValueError as exc:
        raise ValueError(f"Invalid {field}: {value}") from exc


async def _admission_context(db: AsyncSession, adm: Admission) -> tuple[str, str, str]:
    """Return (patient_name, bed_number, ward_name) for a task/handover row."""
    patient = await db.get(Patient, adm.patient_id)
    bed = await db.get(Bed, adm.bed_id) if adm.bed_id else None
    ward = await db.get(Ward, bed.ward_id) if bed else None
    return (
        patient.full_name if patient else "Unknown",
        bed.bed_number if bed else "—",
        ward.name_en if ward else "—",
    )


# ── Tasks ────────────────────────────────────────────────────────────────────

async def _task_dict(db: AsyncSession, task: NursingTask) -> dict[str, Any]:
    adm = await db.get(Admission, task.admission_id)
    name, bed, ward = await _admission_context(db, adm) if adm else ("Unknown", "—", "—")
    return {
        "id": str(task.id),
        "admission_id": str(task.admission_id),
        "patient_name": name,
        "bed": bed,
        "ward": ward,
        "description": task.description,
        "task_type": task.task_type.value,
        "priority": task.priority.value,
        "status": task.status.value,
        "due_at": task.due_at.isoformat() if task.due_at else None,
        "completed_at": task.completed_at.isoformat() if task.completed_at else None,
    }


async def list_tasks(
    db: AsyncSession,
    *,
    admission_id: UUID | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    stmt = select(NursingTask)
    if admission_id is not None:
        stmt = stmt.where(NursingTask.admission_id == admission_id)
    if status is not None:
        stmt = stmt.where(NursingTask.status == status)
    rows = (await db.execute(stmt.order_by(NursingTask.due_at.asc().nullslast()))).scalars().all()
    return [await _task_dict(db, t) for t in rows]


async def create_task(
    db: AsyncSession,
    *,
    admission_id: UUID,
    description: str,
    task_type: str = "other",
    priority: str = "medium",
    due_at: datetime | None = None,
    assigned_to: UUID | None = None,
    created_by: UUID | None = None,
) -> dict[str, Any]:
    adm = await db.get(Admission, admission_id)
    if adm is None:
        raise LookupError("Admission not found")
    if adm.status != AdmissionStatus.admitted:
        raise ValueError("Cannot add a task to a non-admitted patient")

    task = NursingTask(
        admission_id=admission_id,
        patient_id=adm.patient_id,
        description=description,
        task_type=_enum(task_type, NursingTaskType, "task_type"),
        priority=_enum(priority, TaskPriority, "priority"),
        status=NursingTaskStatus.pending,
        due_at=due_at,
        assigned_to=assigned_to,
        created_by=created_by,
    )
    db.add(task)
    await db.flush()
    return await _task_dict(db, task)


async def update_task_status(
    db: AsyncSession, task_id: UUID, new_status: str, *, actor: UUID | None = None
) -> dict[str, Any]:
    """Transition a task, stamping start/complete timestamps. Guards the SM."""
    task = await db.get(NursingTask, task_id)
    if task is None:
        raise LookupError("Task not found")
    target = _enum(new_status, NursingTaskStatus, "status")
    if target == task.status:
        return await _task_dict(db, task)
    if target not in _TASK_TRANSITIONS[task.status]:
        raise ValueError(f"Cannot move task from {task.status.value} to {target.value}")

    if target == NursingTaskStatus.in_progress:
        task.started_at = task.started_at or _now()
    elif target == NursingTaskStatus.completed:
        task.completed_at = _now()
        task.completed_by = actor
    elif target == NursingTaskStatus.pending:
        task.started_at = None
    task.status = target
    await db.flush()
    return await _task_dict(db, task)


async def dashboard_tasks(
    db: AsyncSession, *, hospital_id: UUID | None = None
) -> tuple[list[dict[str, Any]], int]:
    """Active + recently-completed tasks for the dashboard, and the pending count.

    Returns task dicts in the frontend ``NurseTask`` shape and the number of
    not-yet-completed tasks.
    """
    stmt = select(NursingTask, Admission).join(Admission, NursingTask.admission_id == Admission.id)
    stmt = stmt.where(NursingTask.status != NursingTaskStatus.cancelled)
    if hospital_id is not None:
        stmt = stmt.where(Admission.hospital_id == hospital_id)
    rows = (await db.execute(stmt.order_by(NursingTask.due_at.asc().nullslast()))).all()

    tasks: list[dict[str, Any]] = []
    pending = 0
    for task, adm in rows:
        name, bed, ward = await _admission_context(db, adm)
        if task.status != NursingTaskStatus.completed:
            pending += 1
        tasks.append(
            {
                "id": str(task.id),
                "patient_name": name,
                "bed": bed,
                "ward": ward,
                "description": task.description,
                "priority": task.priority.value,
                "status": task.status.value,
                "due_at": task.due_at.isoformat() if task.due_at else _now().isoformat(),
                "completed_at": task.completed_at.isoformat() if task.completed_at else None,
            }
        )
    return tasks, pending


# ── Shift handover ───────────────────────────────────────────────────────────

def _handover_dict(h: ShiftHandover) -> dict[str, Any]:
    return {
        "id": str(h.id),
        "shift": h.shift.value,
        "ward_id": str(h.ward_id) if h.ward_id else None,
        "situation": h.situation,
        "background": h.background,
        "assessment": h.assessment,
        "recommendation": h.recommendation,
        "status": h.status.value,
        "ai_assisted": h.ai_assisted,
        "submitted_at": h.submitted_at.isoformat() if h.submitted_at else None,
        "acknowledged_at": h.acknowledged_at.isoformat() if h.acknowledged_at else None,
        "created_at": h.created_at.isoformat() if h.created_at else None,
    }


async def list_handovers(
    db: AsyncSession,
    *,
    ward_id: UUID | None = None,
    hospital_id: UUID | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    stmt = select(ShiftHandover)
    if ward_id is not None:
        stmt = stmt.where(ShiftHandover.ward_id == ward_id)
    if hospital_id is not None:
        stmt = stmt.where(ShiftHandover.hospital_id == hospital_id)
    if status is not None:
        stmt = stmt.where(ShiftHandover.status == status)
    rows = (await db.execute(stmt.order_by(ShiftHandover.created_at.desc()))).scalars().all()
    return [_handover_dict(h) for h in rows]


async def create_handover(
    db: AsyncSession,
    *,
    shift: str,
    situation: str | None = None,
    background: str | None = None,
    assessment: str | None = None,
    recommendation: str | None = None,
    ward_id: UUID | None = None,
    hospital_id: UUID | None = None,
    to_nurse_id: UUID | None = None,
    from_nurse_id: UUID | None = None,
    submit: bool = False,
    ai_assisted: bool = False,
) -> dict[str, Any]:
    if not any([situation, background, assessment, recommendation]):
        raise ValueError("A handover needs at least one SBAR section")

    h = ShiftHandover(
        shift=_enum(shift, HandoverShift, "shift"),
        ward_id=ward_id,
        hospital_id=hospital_id,
        from_nurse_id=from_nurse_id,
        to_nurse_id=to_nurse_id,
        situation=situation,
        background=background,
        assessment=assessment,
        recommendation=recommendation,
        ai_assisted=ai_assisted,
        status=HandoverStatus.submitted if submit else HandoverStatus.draft,
        submitted_at=_now() if submit else None,
    )
    db.add(h)
    await db.flush()
    return _handover_dict(h)


async def transition_handover(db: AsyncSession, handover_id: UUID, action: str) -> dict[str, Any]:
    """``submit`` a draft or ``acknowledge`` a submitted handover."""
    h = await db.get(ShiftHandover, handover_id)
    if h is None:
        raise LookupError("Handover not found")
    if action == "submit":
        if h.status != HandoverStatus.draft:
            raise ValueError("Only a draft handover can be submitted")
        h.status = HandoverStatus.submitted
        h.submitted_at = _now()
    elif action == "acknowledge":
        if h.status != HandoverStatus.submitted:
            raise ValueError("Only a submitted handover can be acknowledged")
        h.status = HandoverStatus.acknowledged
        h.acknowledged_at = _now()
    else:
        raise ValueError(f"Unknown handover action: {action}")
    await db.flush()
    return _handover_dict(h)


async def ai_draft_handover(
    db: AsyncSession,
    *,
    shift: str,
    ward_id: UUID | None = None,
    hospital_id: UUID | None = None,
) -> dict[str, Any]:
    """Suggest an SBAR handover draft from the live ward census (HITL).

    Situation/Background are computed deterministically from real admission +
    vitals + task data. Assessment/Recommendation are polished by the LLM when
    a real key is configured, else a sensible deterministic fallback is used.
    The result is **assistive only** — the nurse reviews/edits before saving;
    nothing is persisted here.
    """
    shift_enum = _enum(shift, HandoverShift, "shift")

    stmt = select(Admission).where(Admission.status == AdmissionStatus.admitted)
    if ward_id is not None:
        # Scope to a ward via its beds.
        bed_ids = (
            await db.execute(select(Bed.id).where(Bed.ward_id == ward_id))
        ).scalars().all()
        stmt = stmt.where(Admission.bed_id.in_(bed_ids)) if bed_ids else stmt.where(False)
    if hospital_id is not None:
        stmt = stmt.where(Admission.hospital_id == hospital_id)
    admissions = (await db.execute(stmt)).scalars().all()

    lines: list[str] = []
    overdue = 0
    for adm in admissions:
        name, bed, ward = await _admission_context(db, adm)
        lines.append(f"• {bed} — {name}: {adm.admission_diagnosis or 'admitted'}")
        latest = (
            await db.execute(
                select(Vital).where(Vital.patient_id == adm.patient_id)
                .order_by(Vital.recorded_at.desc()).limit(1)
            )
        ).scalars().first()
        if latest is None:
            overdue += 1

    open_tasks = (
        await db.execute(
            select(NursingTask).where(NursingTask.status.in_(_ACTIVE_TASK_STATUSES))
        )
    ).scalars().all()
    high = sum(1 for t in open_tasks if t.priority == TaskPriority.high)

    n = len(admissions)
    situation = (
        f"{shift_enum.value.title()} shift handover — {n} patient(s) on the ward, "
        f"{overdue} awaiting vitals, {len(open_tasks)} open nursing task(s) "
        f"({high} high-priority)."
    )
    background = "\n".join(lines) if lines else "No patients currently admitted."

    assessment = (
        "Patients stable unless noted above; "
        f"{overdue} patient(s) require a fresh set of vitals."
        if n else "No active patients to assess."
    )
    recommendation = (
        "Clear the high-priority tasks first, complete any due vitals rounds, and "
        "escalate any deterioration to the attending doctor."
    )

    client = get_llm_client()
    if not isinstance(client, DemoClient) and n:
        context = (
            f"Shift: {shift_enum.value}\nPatients:\n{background}\n"
            f"{overdue} awaiting vitals; {len(open_tasks)} open tasks ({high} high-priority).\n"
            "Write two short paragraphs: an ASSESSMENT of overall ward status and a "
            "RECOMMENDATION of priorities for the next shift. Plain text, no headings."
        )
        try:
            text = (await client.complete(
                system=NURSE_HANDOVER_DRAFT_SYSTEM,
                messages=[{"role": "user", "content": context}],
                max_tokens=400,
            )).strip()
            if text:
                # Use the first paragraph as assessment, the rest as recommendation.
                parts = [p.strip() for p in text.split("\n\n") if p.strip()]
                if parts:
                    assessment = parts[0]
                    if len(parts) > 1:
                        recommendation = " ".join(parts[1:])
        except Exception as exc:  # noqa: BLE001 — AI is best-effort.
            log.warning("handover_ai_draft_failed", error=str(exc))

    return {
        "shift": shift_enum.value,
        "ward_id": str(ward_id) if ward_id else None,
        "situation": situation,
        "background": background,
        "assessment": assessment,
        "recommendation": recommendation,
        "ai_assisted": True,
    }
