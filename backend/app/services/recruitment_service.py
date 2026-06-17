"""Recruitment / ATS business logic — AI resume parsing (HITL-gated).

Owns the hiring requisition + candidate pipeline and the programme's **first
AI feature**: parsing a pasted resume into structured fields.

Human-in-the-loop (root ``CLAUDE.md`` rule #2)
----------------------------------------------
``parse_resume`` calls the LLM (via :func:`app.ai.get_llm_client`, so it runs
offline in demo mode) and stores the result in ``Candidate.ai_draft`` with
status ``pending``. It is **never** written to the trusted ``parsed_data``.
A human then calls :func:`decide_parse` to *accept* (copy the whitelisted draft
into ``parsed_data``) or *reject* (discard it). Every mutation writes an
append-only :class:`AuditLog` row (DPDP / rule #4) — candidate data is personal
data even though it is not patient data.

Vendor-agnostic: raises ``ValueError`` / ``LookupError`` for the router to map
to HTTP — no FastAPI imports (services ``CLAUDE.md`` invariant #1). The LLM is
reached only through ``get_llm_client`` (invariant #3).
"""

from __future__ import annotations

import json
import re
import uuid
from datetime import datetime, timezone
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import get_llm_client
from app.models.audit_log import AuditLog
from app.models.employee import Department, Designation
from app.models.hospital import Hospital
from app.models.recruitment import (
    Candidate,
    CandidateStatus,
    JobRequisition,
    ParseStatus,
    RequisitionStatus,
)

# Whitelisted keys copied from the AI draft into the trusted record on accept —
# the model can only ever populate these fields, never arbitrary columns.
_PARSE_FIELDS = (
    "full_name", "email", "phone", "current_title",
    "experience_years", "skills", "qualifications", "summary",
)

_PARSE_SYSTEM = (
    "You are an HR assistant that extracts structured data from a candidate's "
    "resume for a hospital's applicant tracking system. Respond with ONLY a "
    "single valid JSON object (no prose, no markdown fences) with exactly these "
    "keys: full_name (string), email (string|null), phone (string|null), "
    "current_title (string|null), experience_years (number|null), "
    "skills (array of strings), qualifications (array of strings), "
    "summary (string, max 2 sentences). Do not invent facts not present in the "
    "resume; use null or empty arrays when unknown."
)


def _audit(
    db: AsyncSession,
    *,
    user_id: uuid.UUID | None,
    action: str,
    resource_type: str,
    resource_id: uuid.UUID,
    metadata: dict[str, Any] | None = None,
) -> None:
    """Append-only audit row for a recruitment mutation (caller commits)."""
    db.add(
        AuditLog(
            id=uuid.uuid4(),
            user_id=user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            metadata_=metadata or {},
        )
    )


def _coerce_enum(enum_cls, value: str, field: str):
    try:
        return enum_cls(value)
    except ValueError as exc:
        raise ValueError(f"Invalid {field}: {value!r}") from exc


def _extract_json(raw: str) -> dict[str, Any]:
    """Parse a JSON object out of an LLM response, tolerating fences/prose."""
    text = raw.strip()
    # Strip ```json … ``` fences if present.
    if text.startswith("```"):
        text = re.sub(r"^```(?:json)?\s*|\s*```$", "", text, flags=re.IGNORECASE).strip()
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        # Fall back to the first {...} span.
        start, end = text.find("{"), text.rfind("}")
        if start == -1 or end <= start:
            raise ValueError("AI did not return parseable JSON") from None
        data = json.loads(text[start : end + 1])
    if not isinstance(data, dict):
        raise ValueError("AI did not return a JSON object")
    return data


def _sanitise_draft(data: dict[str, Any]) -> dict[str, Any]:
    """Keep only whitelisted keys and coerce them to safe, expected types."""
    out: dict[str, Any] = {}
    for key in _PARSE_FIELDS:
        val = data.get(key)
        if key in ("skills", "qualifications"):
            out[key] = [str(x).strip() for x in val][:40] if isinstance(val, list) else []
        elif key == "experience_years":
            try:
                out[key] = float(val) if val is not None else None
            except (TypeError, ValueError):
                out[key] = None
        else:  # string-ish fields
            out[key] = str(val).strip()[:500] if val not in (None, "") else None
    return out


# ── serialisers ───────────────────────────────────────────────────────
def _requisition_info(r: JobRequisition, candidate_count: int | None = None) -> dict[str, Any]:
    return {
        "id": r.id,
        "hospital_id": r.hospital_id,
        "department_id": r.department_id,
        "designation_id": r.designation_id,
        "title": r.title,
        "description": r.description,
        "employment_type": r.employment_type,
        "openings": r.openings,
        "status": r.status.value,
        "candidate_count": candidate_count,
    }


def _candidate_info(c: Candidate) -> dict[str, Any]:
    return {
        "id": c.id,
        "requisition_id": c.requisition_id,
        "full_name": c.full_name,
        "email": c.email,
        "phone": c.phone,
        "source": c.source,
        "resume_text": c.resume_text,
        "status": c.status.value,
        "ai_draft": c.ai_draft,
        "ai_draft_status": c.ai_draft_status.value,
        "parsed_data": c.parsed_data,
        "parsed_at": c.parsed_at,
        "reviewed_at": c.reviewed_at,
    }


# ── requisitions ──────────────────────────────────────────────────────
async def list_requisitions(
    db: AsyncSession, *, status: str | None = None, hospital_id: uuid.UUID | None = None
) -> list[dict[str, Any]]:
    q = select(JobRequisition).where(JobRequisition.is_active.is_(True))
    if status:
        q = q.where(JobRequisition.status == _coerce_enum(RequisitionStatus, status, "status"))
    if hospital_id:
        q = q.where(JobRequisition.hospital_id == hospital_id)
    q = q.order_by(JobRequisition.created_at.desc())
    rows = (await db.execute(q)).scalars().all()
    out: list[dict[str, Any]] = []
    for r in rows:
        count = (
            await db.execute(
                select(Candidate.id).where(Candidate.requisition_id == r.id)
            )
        ).scalars().all()
        out.append(_requisition_info(r, candidate_count=len(count)))
    return out


async def create_requisition(
    db: AsyncSession, payload, actor_id: uuid.UUID | None
) -> dict[str, Any]:
    hosp = await db.get(Hospital, payload.hospital_id)
    if hosp is None:
        raise LookupError("Hospital not found")
    if payload.department_id and await db.get(Department, payload.department_id) is None:
        raise LookupError("Department not found")
    if payload.designation_id and await db.get(Designation, payload.designation_id) is None:
        raise LookupError("Designation not found")

    req = JobRequisition(
        hospital_id=payload.hospital_id,
        department_id=payload.department_id,
        designation_id=payload.designation_id,
        title=payload.title,
        description=payload.description,
        employment_type=payload.employment_type,
        openings=payload.openings or 1,
        created_by=actor_id,
    )
    db.add(req)
    await db.flush()
    _audit(db, user_id=actor_id, action="requisition.create",
           resource_type="job_requisition", resource_id=req.id, metadata={"title": req.title})
    await db.commit()
    return _requisition_info(req, candidate_count=0)


async def get_requisition(db: AsyncSession, requisition_id: uuid.UUID) -> dict[str, Any]:
    req = await db.get(JobRequisition, requisition_id)
    if req is None:
        raise LookupError("Requisition not found")
    count = (
        await db.execute(select(Candidate.id).where(Candidate.requisition_id == req.id))
    ).scalars().all()
    return _requisition_info(req, candidate_count=len(count))


# ── candidates ────────────────────────────────────────────────────────
async def list_candidates(
    db: AsyncSession, *, requisition_id: uuid.UUID | None = None, status: str | None = None
) -> list[dict[str, Any]]:
    q = select(Candidate)
    if requisition_id:
        q = q.where(Candidate.requisition_id == requisition_id)
    if status:
        q = q.where(Candidate.status == _coerce_enum(CandidateStatus, status, "status"))
    q = q.order_by(Candidate.created_at.desc())
    rows = (await db.execute(q)).scalars().all()
    return [_candidate_info(c) for c in rows]


async def create_candidate(db: AsyncSession, payload, actor_id: uuid.UUID | None) -> dict[str, Any]:
    req = await db.get(JobRequisition, payload.requisition_id)
    if req is None:
        raise LookupError("Requisition not found")
    cand = Candidate(
        requisition_id=req.id,
        full_name=payload.full_name,
        email=payload.email,
        phone=payload.phone,
        source=payload.source,
        resume_text=payload.resume_text,
    )
    db.add(cand)
    await db.flush()
    _audit(db, user_id=actor_id, action="candidate.create",
           resource_type="candidate", resource_id=cand.id,
           metadata={"requisition_id": str(req.id)})
    await db.commit()
    return _candidate_info(cand)


async def get_candidate(db: AsyncSession, candidate_id: uuid.UUID) -> dict[str, Any]:
    cand = await db.get(Candidate, candidate_id)
    if cand is None:
        raise LookupError("Candidate not found")
    return _candidate_info(cand)


# ── AI resume parse + HITL gate ───────────────────────────────────────
async def parse_resume(
    db: AsyncSession, candidate_id: uuid.UUID, actor_id: uuid.UUID | None
) -> dict[str, Any]:
    """Run the LLM resume parser and stage the result as a *pending* draft.

    The AI output is written to ``ai_draft`` only — never to ``parsed_data`` —
    so it cannot take effect until a human accepts it (root rule #2).

    Raises:
        LookupError: candidate not found.
        ValueError: no resume text to parse, or the AI returned no JSON.
    """
    cand = await db.get(Candidate, candidate_id)
    if cand is None:
        raise LookupError("Candidate not found")
    if not (cand.resume_text and cand.resume_text.strip()):
        raise ValueError("Candidate has no resume text to parse")

    client = get_llm_client()
    raw = await client.complete(
        system=_PARSE_SYSTEM,
        messages=[{"role": "user", "content": cand.resume_text}],
        intent="resume_parse",
        temperature=0.0,
        max_tokens=1024,
    )
    draft = _sanitise_draft(_extract_json(raw))

    cand.ai_draft = draft
    cand.ai_draft_status = ParseStatus.pending
    cand.parsed_at = datetime.now(timezone.utc)
    await db.flush()
    _audit(db, user_id=actor_id, action="candidate.parse",
           resource_type="candidate", resource_id=cand.id,
           metadata={"fields": sorted(k for k, v in draft.items() if v)})
    await db.commit()
    return _candidate_info(cand)


async def decide_parse(
    db: AsyncSession, candidate_id: uuid.UUID, action: str, actor_id: uuid.UUID | None
) -> dict[str, Any]:
    """Accept or reject the pending AI parse draft (the HITL accept/reject gate).

    On *accept* the whitelisted draft is copied into ``parsed_data`` (and blank
    identity fields are backfilled). On *reject* the draft is discarded. Either
    way the action is audited.

    Raises:
        LookupError: candidate not found.
        ValueError: no pending draft, or an invalid action.
    """
    cand = await db.get(Candidate, candidate_id)
    if cand is None:
        raise LookupError("Candidate not found")
    if cand.ai_draft_status != ParseStatus.pending:
        raise ValueError("No pending AI draft to decide on")

    act = action.strip().lower()
    if act == "accept":
        draft = cand.ai_draft or {}
        cand.parsed_data = {k: draft.get(k) for k in _PARSE_FIELDS}
        # Backfill canonical identity only where the recruiter left it blank.
        if not cand.email and draft.get("email"):
            cand.email = str(draft["email"])[:160]
        if not cand.phone and draft.get("phone"):
            cand.phone = str(draft["phone"])[:20]
        cand.ai_draft_status = ParseStatus.accepted
    elif act == "reject":
        cand.ai_draft = None
        cand.ai_draft_status = ParseStatus.rejected
    else:
        raise ValueError(f"Invalid action: {action!r} (expected 'accept' or 'reject')")

    cand.reviewed_by = actor_id
    cand.reviewed_at = datetime.now(timezone.utc)
    await db.flush()
    _audit(db, user_id=actor_id, action=f"candidate.parse.{act}",
           resource_type="candidate", resource_id=cand.id)
    await db.commit()
    return _candidate_info(cand)


async def update_status(
    db: AsyncSession, candidate_id: uuid.UUID, status: str, actor_id: uuid.UUID | None
) -> dict[str, Any]:
    """Move a candidate along the hiring pipeline.

    Raises:
        LookupError: candidate not found.
        ValueError: invalid status.
    """
    cand = await db.get(Candidate, candidate_id)
    if cand is None:
        raise LookupError("Candidate not found")
    cand.status = _coerce_enum(CandidateStatus, status, "status")
    await db.flush()
    _audit(db, user_id=actor_id, action="candidate.status",
           resource_type="candidate", resource_id=cand.id,
           metadata={"status": cand.status.value})
    await db.commit()
    return _candidate_info(cand)
