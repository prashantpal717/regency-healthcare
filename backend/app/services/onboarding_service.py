"""Onboarding business logic (HR programme Phase 2).

Owns the pre-join → joined journey: HR creates a case (seeded with a default
checklist), documents/forms are submitted and **human-verified** (the approval
gate), and on completion the case is converted into an
:class:`~app.models.employee.Employee`.

DPDP / rule #3: document tasks store only a filename *label*, never the PII
value. No AI here, so no rule-#2 HITL gate — the verification step is a plain
human approval. Every mutation is audited.

Vendor-agnostic: raises ``ValueError`` / ``LookupError`` for the router
(services ``CLAUDE.md`` invariants).
"""

from __future__ import annotations

import uuid
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.employee import Employee, EmployeeStatus, EmploymentType
from app.models.hospital import Hospital
from app.models.onboarding import (
    OnboardingCase,
    OnboardingStatus,
    OnboardingTask,
    TaskAssignee,
    TaskCategory,
    TaskStatus,
)
from app.services.hr_service import _next_employee_code

# (title, category, assignee, is_required) — seeded when a case is created.
DEFAULT_CHECKLIST: list[tuple[str, TaskCategory, TaskAssignee, bool]] = [
    ("Aadhaar card", TaskCategory.document, TaskAssignee.candidate, True),
    ("PAN card", TaskCategory.document, TaskAssignee.candidate, True),
    ("Highest qualification certificate", TaskCategory.document, TaskAssignee.candidate, True),
    ("Passport-size photograph", TaskCategory.document, TaskAssignee.candidate, True),
    ("Cancelled cheque / bank details", TaskCategory.document, TaskAssignee.candidate, True),
    ("Previous experience / relieving letter",
     TaskCategory.document, TaskAssignee.candidate, False),
    ("Personal details form", TaskCategory.form, TaskAssignee.candidate, True),
    ("Email & system access", TaskCategory.it_setup, TaskAssignee.hr, True),
    ("Induction orientation", TaskCategory.orientation, TaskAssignee.hr, True),
]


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


# ── serialisers ───────────────────────────────────────────────────────
def _task_info(t: OnboardingTask) -> dict[str, Any]:
    return {
        "id": t.id, "case_id": t.case_id, "title": t.title, "category": t.category.value,
        "is_required": t.is_required, "assignee": t.assignee.value, "status": t.status.value,
        "document_name": t.document_name, "review_note": t.review_note,
        "order_index": t.order_index,
    }


def _progress(tasks: list[OnboardingTask]) -> dict[str, Any]:
    required = [t for t in tasks if t.is_required]
    verified = [t for t in required if t.status == TaskStatus.verified]
    pct = round(len(verified) / len(required) * 100) if required else 100
    return {
        "required_total": len(required),
        "verified_count": len(verified),
        "percent": pct,
        "ready_to_complete": len(required) > 0 and len(verified) == len(required),
    }


def _case_info(c: OnboardingCase, tasks: list[OnboardingTask] | None = None) -> dict[str, Any]:
    tasks = tasks or []
    return {
        "id": c.id, "full_name": c.full_name, "email": c.email, "phone": c.phone,
        "designation_title": c.designation_title, "department_id": c.department_id,
        "hospital_id": c.hospital_id, "join_date": c.join_date,
        "employment_type": c.employment_type.value, "status": c.status.value,
        "employee_id": c.employee_id, "notes": c.notes,
        "tasks": [_task_info(t) for t in tasks],
        "progress": _progress(tasks),
    }


async def _load_tasks(db: AsyncSession, case_id: uuid.UUID) -> list[OnboardingTask]:
    return list((await db.execute(
        select(OnboardingTask).where(OnboardingTask.case_id == case_id)
        .order_by(OnboardingTask.order_index, OnboardingTask.created_at)
    )).scalars().all())


# ── cases ─────────────────────────────────────────────────────────────
async def create_case(db: AsyncSession, payload, actor_id: uuid.UUID | None) -> dict[str, Any]:
    if await db.get(Hospital, payload.hospital_id) is None:
        raise LookupError("Hospital not found")
    emp_type = _coerce(EmploymentType, payload.employment_type, "employment_type")
    case = OnboardingCase(
        full_name=payload.full_name, email=payload.email, phone=payload.phone,
        designation_title=payload.designation_title, department_id=payload.department_id,
        hospital_id=payload.hospital_id, join_date=payload.join_date,
        employment_type=emp_type, status=OnboardingStatus.invited,
        assigned_hr_id=actor_id, source_application_id=payload.source_application_id,
        created_by=actor_id,
    )
    db.add(case)
    await db.flush()
    if payload.seed_checklist:
        for idx, (title, cat, assignee, required) in enumerate(DEFAULT_CHECKLIST):
            db.add(OnboardingTask(
                case_id=case.id, title=title, category=cat, assignee=assignee,
                is_required=required, order_index=idx,
            ))
        await db.flush()
    _audit(db, user_id=actor_id, action="onboarding.create",
           resource_type="onboarding_case", resource_id=case.id,
           metadata={"full_name": case.full_name})
    await db.commit()
    return _case_info(case, await _load_tasks(db, case.id))


async def list_cases(db: AsyncSession, *, status: str | None = None) -> list[dict[str, Any]]:
    q = select(OnboardingCase)
    if status:
        q = q.where(OnboardingCase.status == _coerce(OnboardingStatus, status, "status"))
    q = q.order_by(OnboardingCase.created_at.desc())
    rows = (await db.execute(q)).scalars().all()
    # Progress needs the tasks; one query keeps the list off the N+1 path.
    out: list[dict[str, Any]] = []
    for c in rows:
        out.append(_case_info(c, await _load_tasks(db, c.id)))
    return out


async def get_case(db: AsyncSession, case_id: uuid.UUID) -> dict[str, Any]:
    case = await db.get(OnboardingCase, case_id)
    if case is None:
        raise LookupError("Onboarding case not found")
    return _case_info(case, await _load_tasks(db, case_id))


async def update_status(
    db: AsyncSession, case_id: uuid.UUID, status: str, actor_id: uuid.UUID | None
) -> dict[str, Any]:
    """Move a case to a non-terminal status (e.g. withdraw). Completion goes
    through :func:`complete_case` so it can convert to an employee."""
    case = await db.get(OnboardingCase, case_id)
    if case is None:
        raise LookupError("Onboarding case not found")
    new = _coerce(OnboardingStatus, status, "status")
    if new == OnboardingStatus.completed:
        raise ValueError("Use the complete action to finish an onboarding case")
    case.status = new
    await db.flush()
    _audit(db, user_id=actor_id, action="onboarding.status",
           resource_type="onboarding_case", resource_id=case.id, metadata={"status": new.value})
    await db.commit()
    return _case_info(case, await _load_tasks(db, case_id))


# ── tasks ─────────────────────────────────────────────────────────────
async def add_task(
    db: AsyncSession, case_id: uuid.UUID, payload, actor_id: uuid.UUID | None
) -> dict[str, Any]:
    case = await db.get(OnboardingCase, case_id)
    if case is None:
        raise LookupError("Onboarding case not found")
    task = OnboardingTask(
        case_id=case.id, title=payload.title,
        category=_coerce(TaskCategory, payload.category, "category"),
        assignee=_coerce(TaskAssignee, payload.assignee, "assignee"),
        is_required=bool(payload.is_required), order_index=payload.order_index or 0,
    )
    db.add(task)
    await db.flush()
    _audit(db, user_id=actor_id, action="onboarding.task_add",
           resource_type="onboarding_task", resource_id=task.id)
    await db.commit()
    return _task_info(task)


async def submit_task(
    db: AsyncSession, task_id: uuid.UUID, payload, actor_id: uuid.UUID | None
) -> dict[str, Any]:
    """Record a document/form as submitted (label only) → awaits verification."""
    task = await db.get(OnboardingTask, task_id)
    if task is None:
        raise LookupError("Onboarding task not found")
    task.status = TaskStatus.submitted
    task.document_name = payload.document_name
    task.review_note = None
    await db.flush()
    # First activity moves the case out of the "invited" state.
    case = await db.get(OnboardingCase, task.case_id)
    if case is not None and case.status == OnboardingStatus.invited:
        case.status = OnboardingStatus.in_progress
    _audit(db, user_id=actor_id, action="onboarding.task_submit",
           resource_type="onboarding_task", resource_id=task.id)
    await db.commit()
    return _task_info(task)


async def verify_task(
    db: AsyncSession, task_id: uuid.UUID, action: str, note: str | None, actor_id: uuid.UUID | None
) -> dict[str, Any]:
    """HR approval gate: verify or reject a submitted task.

    Raises:
        LookupError: task not found.
        ValueError: task not submitted, or invalid action.
    """
    task = await db.get(OnboardingTask, task_id)
    if task is None:
        raise LookupError("Onboarding task not found")
    if task.status != TaskStatus.submitted:
        raise ValueError(f"Task is {task.status.value}, not awaiting verification")
    act = action.strip().lower()
    if act == "verify":
        task.status = TaskStatus.verified
    elif act == "reject":
        task.status = TaskStatus.rejected
    else:
        raise ValueError(f"Invalid action: {action!r} (expected 'verify' or 'reject')")
    task.review_note = note
    task.reviewer_id = actor_id
    await db.flush()
    _audit(db, user_id=actor_id, action=f"onboarding.task_{act}",
           resource_type="onboarding_task", resource_id=task.id)
    await db.commit()
    return _task_info(task)


# ── completion → employee ─────────────────────────────────────────────
async def complete_case(
    db: AsyncSession, case_id: uuid.UUID, actor_id: uuid.UUID | None
) -> dict[str, Any]:
    """Finish onboarding once every required task is verified; create the
    employee record and link it back.

    Raises:
        LookupError: case not found.
        ValueError: already completed, or required tasks still outstanding.
    """
    case = await db.get(OnboardingCase, case_id)
    if case is None:
        raise LookupError("Onboarding case not found")
    if case.status == OnboardingStatus.completed:
        raise ValueError("Onboarding case is already completed")

    tasks = await _load_tasks(db, case_id)
    if not _progress(tasks)["ready_to_complete"]:
        raise ValueError("All required tasks must be verified before completing")

    code = await _next_employee_code(db)
    emp = Employee(
        employee_code=code, full_name=case.full_name,
        personal_email=case.email, personal_phone=case.phone,
        hospital_id=case.hospital_id, department_id=case.department_id,
        employment_type=case.employment_type, status=EmployeeStatus.active,
        date_of_joining=case.join_date,
    )
    db.add(emp)
    await db.flush()

    case.employee_id = emp.id
    case.status = OnboardingStatus.completed
    await db.flush()
    _audit(db, user_id=actor_id, action="onboarding.complete",
           resource_type="onboarding_case", resource_id=case.id,
           metadata={"employee_id": str(emp.id), "employee_code": code})
    await db.commit()
    return _case_info(case, tasks)
