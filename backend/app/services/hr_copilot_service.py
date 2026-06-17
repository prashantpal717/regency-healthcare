"""HR Copilot — an advisory, read-only HR assistant (reuses the AI stack).

The Phase-3 "HR copilot": an HR manager asks natural-language questions and
gets answers **grounded in a live snapshot** of the workforce (headcount,
licence expiries, credentialing, NABH HRM readiness, recruitment, leave). It
reuses :func:`app.ai.get_llm_client` so it runs offline in demo mode, mirroring
the Aria pattern of feeding domain context into the system prompt.

Read-only by design
-------------------
The copilot never mutates data — it only reads and advises. When asked to
*perform* an action it explains where in the portal to do it rather than
claiming to have done it. Because nothing is mutated, root ``CLAUDE.md`` rule
#2 (the HITL gate for AI-generated *mutations*) is satisfied trivially, and no
``audit_logs`` row is written for a question.

Vendor-agnostic: raises ``ValueError`` for the router to map; the LLM is
reached only through ``get_llm_client`` (services ``CLAUDE.md`` invariants
#1/#3).
"""

from __future__ import annotations

import json
import uuid
from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import get_llm_client
from app.models.credentialing import CredentialingRecord, CredentialingStatus
from app.models.employee import Employee, EmployeeLicense, EmploymentType
from app.models.leave import LeaveRequest, LeaveRequestStatus
from app.models.recruitment import Candidate, JobRequisition, RequisitionStatus
from app.services import nabh_evidence_service

# Window (days) within which an upcoming licence expiry is "soon".
EXPIRY_SOON_DAYS = 30
# Cap on how many example names we surface to the model (keeps the prompt small
# and avoids dumping the whole directory into a context window).
_MAX_NAMES = 8
_MAX_HISTORY = 8

HR_COPILOT_SYSTEM = (
    "You are the HR Copilot for Regency Healthcare (hospitals in Kanpur, "
    "Lucknow, Gorakhpur). You assist HR managers with workforce, compliance "
    "(NABH HRM, DPDP), payroll, credentialing, rostering and recruitment "
    "questions.\n"
    "RULES:\n"
    "- You are READ-ONLY and advisory. You never change data. If asked to "
    "perform an action (approve leave, grant a privilege, run payroll), explain "
    "WHERE in the HR portal to do it — do not claim you have done it.\n"
    "- Answer ONLY from the HR_CONTEXT JSON provided and general HR/NABH "
    "domain knowledge. Never invent specific names, numbers or dates not in the "
    "context.\n"
    "- Be concise and practical. Surface compliance risks (expiring licences, "
    "missing credentialing, NABH gaps) proactively when relevant.\n"
    "- This is decision support, not legal advice; statutory rates and CME "
    "targets in this system are illustrative and must be verified."
)


async def _scalar_count(db: AsyncSession, stmt: Any) -> int:
    return int((await db.execute(stmt)).scalar() or 0)


async def build_context(
    db: AsyncSession, *, hospital_id: uuid.UUID | None = None
) -> dict[str, Any]:
    """Assemble a compact, read-only snapshot of the HR estate for grounding."""
    today = date.today()

    emp_q = select(Employee).where(Employee.is_active.is_(True))
    if hospital_id:
        emp_q = emp_q.where(Employee.hospital_id == hospital_id)
    employees = (await db.execute(emp_q)).scalars().all()
    emp_ids = [e.id for e in employees]
    name_by_id = {e.id: e.full_name for e in employees}
    # "Clinical" mirrors the NABH notion: a linked doctor, or engaged as a
    # consultant / locum clinician.
    clinical = sum(
        1 for e in employees
        if e.doctor_id is not None
        or e.employment_type in (EmploymentType.consultant, EmploymentType.locum)
    )

    # Licence expiries derived from the date (robust to scanner lag).
    expiring: list[dict[str, Any]] = []
    expired = 0
    if emp_ids:
        lics = (
            await db.execute(
                select(EmployeeLicense).where(EmployeeLicense.employee_id.in_(emp_ids))
            )
        ).scalars().all()
        for lic in lics:
            if lic.expires_on is None:
                continue
            days = (lic.expires_on - today).days
            if days < 0:
                expired += 1
            elif days <= EXPIRY_SOON_DAYS:
                expiring.append({
                    "employee": name_by_id.get(lic.employee_id),
                    "license_type": lic.license_type.value,
                    "expires_on": lic.expires_on.isoformat(),
                    "days_left": days,
                })
        expiring.sort(key=lambda x: x["days_left"])

    pending_credentialing = 0
    pending_leave = 0
    if emp_ids:
        pending_credentialing = await _scalar_count(
            db,
            select(func.count())
            .select_from(CredentialingRecord)
            .where(
                CredentialingRecord.employee_id.in_(emp_ids),
                CredentialingRecord.status == CredentialingStatus.under_review,
            ),
        )
        pending_leave = await _scalar_count(
            db,
            select(func.count())
            .select_from(LeaveRequest)
            .where(
                LeaveRequest.employee_id.in_(emp_ids),
                LeaveRequest.status == LeaveRequestStatus.pending,
            ),
        )

    req_q = select(func.count()).select_from(JobRequisition).where(
        JobRequisition.status == RequisitionStatus.open
    )
    if hospital_id:
        req_q = req_q.where(JobRequisition.hospital_id == hospital_id)
    open_requisitions = await _scalar_count(db, req_q)
    active_candidates = await _scalar_count(db, select(func.count()).select_from(Candidate))

    nabh = await nabh_evidence_service.facility_summary(db, hospital_id=hospital_id)

    return {
        "headcount": {
            "total_active": len(employees),
            "clinical": clinical,
            "non_clinical": len(employees) - clinical,
        },
        "licences": {
            "expiring_soon": len(expiring),
            "expired": expired,
            "examples": expiring[:_MAX_NAMES],
        },
        "credentialing": {"pending_review": pending_credentialing},
        "nabh_hrm": {
            "readiness_score": nabh["readiness_score"],
            "staff_with_gaps": nabh["staff_with_gaps"],
        },
        "recruitment": {
            "open_requisitions": open_requisitions,
            "active_candidates": active_candidates,
        },
        "leave": {"pending_requests": pending_leave},
    }


async def ask(
    db: AsyncSession,
    *,
    question: str,
    history: list[dict[str, str]] | None = None,
    language: str = "en",
    hospital_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    """Answer an HR question grounded in the live workforce snapshot.

    Raises:
        ValueError: empty question.
    """
    if not question or not question.strip():
        raise ValueError("Question must not be empty")

    context = await build_context(db, hospital_id=hospital_id)
    lang_name = "Hindi" if language == "hi" else "English"
    system = (
        f"{HR_COPILOT_SYSTEM}\n\nRespond in {lang_name}.\n\n"
        f"HR_CONTEXT (live snapshot, JSON):\n{json.dumps(context, ensure_ascii=False)}"
    )

    # Conversation history (capped) + the new question.
    messages: list[dict[str, str]] = []
    for turn in (history or [])[-_MAX_HISTORY:]:
        role = turn.get("role")
        content = turn.get("content")
        if role in ("user", "assistant") and content:
            messages.append({"role": role, "content": content})
    messages.append({"role": "user", "content": question})

    client = get_llm_client()
    answer = await client.complete(
        system=system,
        messages=messages,
        intent="hr_copilot",
        context=context,          # consumed by the demo client for grounding
        temperature=0.3,
        max_tokens=700,
    )
    return {"answer": answer.strip(), "context": context}
