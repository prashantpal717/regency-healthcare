"""Performance / PMS business logic (HR programme Phase 2 — appraisals).

Owns the appraisal lifecycle: HR opens a cycle and per-employee appraisals
(with goals/KRAs); the employee self-reviews (ESS); the manager reviews and
finalises with an overall rating. Completed appraisals feed the NABH HRM
appraisal evidence element (A3).

Human-in-the-loop (root ``CLAUDE.md`` rule #2)
----------------------------------------------
Every step is a human action. The one AI touch — a drafted manager summary —
is staged in ``ai_summary_draft`` (status ``pending``) and **never** written to
``manager_comments`` until a manager accepts it. The LLM is reached only through
:func:`app.ai.get_llm_client` (offline in demo mode). Every mutation is audited.

Vendor-agnostic: raises ``ValueError`` / ``LookupError`` / ``PermissionError``
for the router (services ``CLAUDE.md`` invariants).
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import get_llm_client
from app.models.audit_log import AuditLog
from app.models.employee import Employee
from app.models.performance import (
    Appraisal,
    AppraisalCycle,
    AppraisalCycleStatus,
    AppraisalGoal,
    AppraisalStatus,
    SummaryStatus,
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
def _cycle_info(c: AppraisalCycle, appraisal_count: int | None = None) -> dict[str, Any]:
    return {
        "id": c.id, "name": c.name, "period_label": c.period_label, "status": c.status.value,
        "starts_on": c.starts_on, "ends_on": c.ends_on, "appraisal_count": appraisal_count,
    }


def _goal_info(g: AppraisalGoal) -> dict[str, Any]:
    return {
        "id": g.id, "title": g.title, "description": g.description, "weight": g.weight,
        "self_rating": g.self_rating, "manager_rating": g.manager_rating, "comments": g.comments,
    }


def _appraisal_info(a: Appraisal, goals: list[AppraisalGoal] | None = None) -> dict[str, Any]:
    return {
        "id": a.id, "cycle_id": a.cycle_id, "employee_id": a.employee_id,
        "employee_name": a.employee_name, "manager_id": a.manager_id, "status": a.status.value,
        "self_rating": a.self_rating, "self_comments": a.self_comments,
        "self_submitted_at": a.self_submitted_at,
        "manager_rating": a.manager_rating, "manager_comments": a.manager_comments,
        "overall_rating": a.overall_rating, "finalized_at": a.finalized_at,
        "ai_summary_draft": a.ai_summary_draft, "ai_summary_status": a.ai_summary_status.value,
        "goals": [_goal_info(g) for g in (goals or [])],
    }


async def _load_goals(db: AsyncSession, appraisal_id: uuid.UUID) -> list[AppraisalGoal]:
    return list((await db.execute(
        select(AppraisalGoal).where(AppraisalGoal.appraisal_id == appraisal_id)
        .order_by(AppraisalGoal.created_at)
    )).scalars().all())


# ── cycles ────────────────────────────────────────────────────────────
async def list_cycles(db: AsyncSession) -> list[dict[str, Any]]:
    rows = (await db.execute(
        select(AppraisalCycle).where(AppraisalCycle.is_active.is_(True))
        .order_by(AppraisalCycle.created_at.desc())
    )).scalars().all()
    out: list[dict[str, Any]] = []
    for c in rows:
        count = (await db.execute(
            select(Appraisal.id).where(Appraisal.cycle_id == c.id)
        )).scalars().all()
        out.append(_cycle_info(c, appraisal_count=len(count)))
    return out


async def create_cycle(db: AsyncSession, payload, actor_id: uuid.UUID | None) -> dict[str, Any]:
    cycle = AppraisalCycle(
        name=payload.name, period_label=payload.period_label,
        starts_on=payload.starts_on, ends_on=payload.ends_on,
        status=AppraisalCycleStatus.active, created_by=actor_id,
    )
    db.add(cycle)
    await db.flush()
    _audit(db, user_id=actor_id, action="appraisal_cycle.create",
           resource_type="appraisal_cycle", resource_id=cycle.id, metadata={"name": cycle.name})
    await db.commit()
    return _cycle_info(cycle, appraisal_count=0)


# ── appraisals ────────────────────────────────────────────────────────
async def open_appraisal(db: AsyncSession, payload, actor_id: uuid.UUID | None) -> dict[str, Any]:
    """Open an appraisal for an employee in a cycle, with its goals."""
    cycle = await db.get(AppraisalCycle, payload.cycle_id)
    if cycle is None:
        raise LookupError("Appraisal cycle not found")
    emp = await db.get(Employee, payload.employee_id)
    if emp is None:
        raise LookupError("Employee not found")

    appraisal = Appraisal(
        cycle_id=cycle.id, employee_id=emp.id, employee_name=emp.full_name,
        manager_id=payload.manager_id or emp.reporting_manager_id,
        status=AppraisalStatus.self_review,
    )
    db.add(appraisal)
    await db.flush()
    for g in (payload.goals or []):
        db.add(AppraisalGoal(
            appraisal_id=appraisal.id, title=g.title, description=g.description,
            weight=g.weight or 1.0,
        ))
    await db.flush()
    _audit(db, user_id=actor_id, action="appraisal.open",
           resource_type="appraisal", resource_id=appraisal.id,
           metadata={"employee_id": str(emp.id), "cycle_id": str(cycle.id)})
    await db.commit()
    return _appraisal_info(appraisal, await _load_goals(db, appraisal.id))


async def list_appraisals(
    db: AsyncSession, *, cycle_id: uuid.UUID | None = None,
    employee_id: uuid.UUID | None = None, status: str | None = None,
) -> list[dict[str, Any]]:
    q = select(Appraisal)
    if cycle_id:
        q = q.where(Appraisal.cycle_id == cycle_id)
    if employee_id:
        q = q.where(Appraisal.employee_id == employee_id)
    if status:
        q = q.where(Appraisal.status == _coerce(AppraisalStatus, status, "status"))
    q = q.order_by(Appraisal.created_at.desc())
    rows = (await db.execute(q)).scalars().all()
    return [_appraisal_info(a) for a in rows]


async def get_appraisal(db: AsyncSession, appraisal_id: uuid.UUID) -> dict[str, Any]:
    a = await db.get(Appraisal, appraisal_id)
    if a is None:
        raise LookupError("Appraisal not found")
    return _appraisal_info(a, await _load_goals(db, appraisal_id))


# ── self review (ESS) ─────────────────────────────────────────────────
async def list_my_appraisals(db: AsyncSession, user_id: uuid.UUID) -> list[dict[str, Any]]:
    emp = await _resolve_employee_by_user(db, user_id)
    return await list_appraisals(db, employee_id=emp.id)


async def submit_self_review(
    db: AsyncSession, appraisal_id: uuid.UUID, payload, user_id: uuid.UUID | None
) -> dict[str, Any]:
    """Employee submits their self-assessment → moves to manager_review.

    Raises:
        LookupError: appraisal / employee not found.
        PermissionError: not the appraisee.
        ValueError: not awaiting self review.
    """
    a = await db.get(Appraisal, appraisal_id)
    if a is None:
        raise LookupError("Appraisal not found")
    if user_id is not None:
        emp = await _resolve_employee_by_user(db, user_id)
        if emp.id != a.employee_id:
            raise PermissionError("You can only submit your own self review")
    if a.status != AppraisalStatus.self_review:
        raise ValueError(f"Appraisal is {a.status.value}, not awaiting self review")

    goals = {g.id: g for g in await _load_goals(db, appraisal_id)}
    for item in (payload.goals or []):
        g = goals.get(item.goal_id)
        if g is not None:
            g.self_rating = item.rating
            if item.comments is not None:
                g.comments = item.comments
    a.self_rating = payload.self_rating
    a.self_comments = payload.self_comments
    a.self_submitted_at = datetime.now(timezone.utc)
    a.status = AppraisalStatus.manager_review
    await db.flush()
    _audit(db, user_id=user_id, action="appraisal.self_review",
           resource_type="appraisal", resource_id=a.id)
    await db.commit()
    return _appraisal_info(a, await _load_goals(db, appraisal_id))


# ── manager review + AI summary HITL ──────────────────────────────────
async def generate_summary(
    db: AsyncSession, appraisal_id: uuid.UUID, actor_id: uuid.UUID | None, *, language: str = "en"
) -> dict[str, Any]:
    """Stage an AI-drafted manager summary (pending — never auto-applied)."""
    a = await db.get(Appraisal, appraisal_id)
    if a is None:
        raise LookupError("Appraisal not found")
    if a.status == AppraisalStatus.self_review:
        raise ValueError("Self review is not complete yet")

    goals = await _load_goals(db, appraisal_id)
    rated = [g.self_rating for g in goals if g.self_rating is not None]
    facts = {
        "employee": a.employee_name,
        "avg_self_rating": round(sum(rated) / len(rated), 2) if rated else a.self_rating,
        "goals": [{"title": g.title, "self_rating": g.self_rating} for g in goals],
        "self_comments": a.self_comments,
    }
    client = get_llm_client()
    lang_name = "Hindi" if language == "hi" else "English"
    system = (
        "You are an HR assistant helping a manager write a performance appraisal "
        "summary. Given JSON about the employee's goals and self-ratings (1-5 "
        "scale), write a balanced, professional 2-3 sentence summary the manager "
        "can edit. Do not invent achievements not implied by the data."
    )
    draft = (await client.complete(
        system=f"{system}\nRespond in {lang_name}.",
        messages=[{"role": "user", "content": str(facts)}],
        intent="appraisal_summary", summary_facts=facts, temperature=0.4, max_tokens=300,
    )).strip()

    a.ai_summary_draft = draft
    a.ai_summary_status = SummaryStatus.pending
    await db.flush()
    _audit(db, user_id=actor_id, action="appraisal.summary_generate",
           resource_type="appraisal", resource_id=a.id)
    await db.commit()
    return _appraisal_info(a, goals)


async def decide_summary(
    db: AsyncSession, appraisal_id: uuid.UUID, action: str, actor_id: uuid.UUID | None
) -> dict[str, Any]:
    """Accept (apply to manager_comments) or reject the AI summary draft (HITL).

    Raises:
        LookupError: appraisal not found.
        ValueError: no pending draft, or invalid action.
    """
    a = await db.get(Appraisal, appraisal_id)
    if a is None:
        raise LookupError("Appraisal not found")
    if a.ai_summary_status != SummaryStatus.pending:
        raise ValueError("No pending AI summary to decide on")

    act = action.strip().lower()
    if act == "accept":
        # Apply the draft into the editable manager comments (never silently).
        a.manager_comments = a.ai_summary_draft
        a.ai_summary_status = SummaryStatus.accepted
    elif act == "reject":
        a.ai_summary_draft = None
        a.ai_summary_status = SummaryStatus.rejected
    else:
        raise ValueError(f"Invalid action: {action!r} (expected 'accept' or 'reject')")
    await db.flush()
    _audit(db, user_id=actor_id, action=f"appraisal.summary_{act}",
           resource_type="appraisal", resource_id=a.id)
    await db.commit()
    return _appraisal_info(a, await _load_goals(db, appraisal_id))


async def submit_manager_review(
    db: AsyncSession, appraisal_id: uuid.UUID, payload, actor_id: uuid.UUID | None
) -> dict[str, Any]:
    """Manager finalises the appraisal → computes the weighted overall rating.

    Raises:
        LookupError: appraisal not found.
        ValueError: not awaiting manager review.
    """
    a = await db.get(Appraisal, appraisal_id)
    if a is None:
        raise LookupError("Appraisal not found")
    if a.status != AppraisalStatus.manager_review:
        raise ValueError(f"Appraisal is {a.status.value}, not awaiting manager review")

    goals = {g.id: g for g in await _load_goals(db, appraisal_id)}
    for item in (payload.goals or []):
        g = goals.get(item.goal_id)
        if g is not None:
            g.manager_rating = item.rating
            if item.comments is not None:
                g.comments = item.comments

    # Weighted overall from goal manager-ratings; fall back to the headline rating.
    rated = [(g.manager_rating, g.weight) for g in goals.values() if g.manager_rating is not None]
    if rated:
        total_w = sum(w for _, w in rated) or 1.0
        overall = round(sum(r * w for r, w in rated) / total_w, 2)
    else:
        overall = payload.manager_rating

    a.manager_rating = payload.manager_rating
    if payload.manager_comments is not None:
        a.manager_comments = payload.manager_comments
    a.overall_rating = overall
    a.reviewed_by = actor_id
    a.finalized_at = datetime.now(timezone.utc)
    a.status = AppraisalStatus.completed
    await db.flush()
    _audit(db, user_id=actor_id, action="appraisal.complete",
           resource_type="appraisal", resource_id=a.id, metadata={"overall_rating": overall})
    await db.commit()
    return _appraisal_info(a, await _load_goals(db, appraisal_id))
