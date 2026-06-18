"""Attrition-prediction business logic (HR programme Phase 2 — AI + HITL).

A heuristic flight-risk scan over active staff whose signals are drawn from the
talent-lifecycle modules built this phase:

* recent **appraisal** rating (Performance),
* **active loan** balance — financial stress (Loans),
* lapsed mandatory **training** — disengagement (Training/L&D),
* **tenure** extremes.

The scan is deterministic (the "prediction"); an advisory **LLM briefing**
summarises the cohort, and a per-employee **retention action** is AI-drafted
but staged ``pending`` — it is only adopted when a manager *acknowledges* the
risk, and discarded on *dismiss* (root ``CLAUDE.md`` rule #2). The LLM is
reached only through :func:`app.ai.get_llm_client` (offline in demo mode).
Every mutation is audited.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai import get_llm_client
from app.models.attrition import (
    AttritionRisk,
    RetentionActionStatus,
    RiskBand,
    RiskStatus,
)
from app.models.audit_log import AuditLog
from app.models.employee import Employee, EmployeeStatus
from app.models.loan import EmployeeLoan, LoanStatus
from app.models.performance import Appraisal, AppraisalStatus
from app.models.training import TrainingRecord, TrainingRecordStatus

HIGH_BAND = 60
MEDIUM_BAND = 35
_WORKING_STATUSES = (EmployeeStatus.active, EmployeeStatus.probation)


def _audit(
    db: AsyncSession, *, user_id: uuid.UUID | None, action: str,
    resource_type: str, resource_id: uuid.UUID, metadata: dict[str, Any] | None = None,
) -> None:
    db.add(AuditLog(
        id=uuid.uuid4(), user_id=user_id, action=action,
        resource_type=resource_type, resource_id=resource_id, metadata_=metadata or {},
    ))


# ── scoring ───────────────────────────────────────────────────────────
def score_employee(
    *, rating: float | None, loan_outstanding: int, has_current_mandatory_training: bool,
    tenure_days: int | None,
) -> tuple[int, list[str]]:
    """Return ``(score 0–100, factors)`` for one employee from their signals.

    Pure + deterministic so it is unit-testable in isolation.
    """
    score = 0
    factors: list[str] = []
    if rating is None:
        score += 10
        factors.append("No appraisal on record")
    elif rating <= 2.5:
        score += 40
        factors.append(f"Low recent appraisal rating ({rating})")
    elif rating <= 3.2:
        score += 20
        factors.append(f"Below-par appraisal rating ({rating})")

    if loan_outstanding > 0:
        score += 20
        factors.append("Outstanding loan / financial obligation")

    if not has_current_mandatory_training:
        score += 10
        factors.append("Mandatory training lapsed")

    if tenure_days is not None:
        if tenure_days < 365:
            score += 15
            factors.append("Early tenure (<1 year)")
        elif tenure_days > 1825 and (rating is None or rating <= 3.2):
            score += 15
            factors.append("Long tenure without a strong rating — stagnation risk")

    return min(score, 100), factors


def _band(score: int) -> RiskBand:
    if score >= HIGH_BAND:
        return RiskBand.high
    if score >= MEDIUM_BAND:
        return RiskBand.medium
    return RiskBand.low


# ── serialiser ────────────────────────────────────────────────────────
def _risk_info(r: AttritionRisk) -> dict[str, Any]:
    return {
        "id": r.id, "employee_id": r.employee_id, "employee_name": r.employee_name,
        "hospital_id": r.hospital_id, "score": r.score, "band": r.band.value,
        "factors": list(r.factors or []), "recommended_action": r.recommended_action,
        "ai_action_status": r.ai_action_status.value, "status": r.status.value,
        "review_note": r.review_note, "last_scan_at": r.last_scan_at,
    }


# ── scan ──────────────────────────────────────────────────────────────
async def scan(
    db: AsyncSession, actor_id: uuid.UUID | None, *,
    hospital_id: uuid.UUID | None = None, language: str = "en",
) -> dict[str, Any]:
    """Score every active employee, upsert the flagged (medium+) risks, and
    return the cohort summary + an advisory LLM briefing."""
    today = date.today()
    emp_q = select(Employee).where(Employee.status.in_(_WORKING_STATUSES))
    if hospital_id is not None:
        emp_q = emp_q.where(Employee.hospital_id == hospital_id)
    employees = list((await db.execute(emp_q)).scalars().all())
    emp_ids = [e.id for e in employees]

    ratings = await _latest_ratings(db, emp_ids)
    loans = await _active_loan_outstanding(db, emp_ids)
    trained = await _has_current_mandatory_training(db, emp_ids, today)

    flagged: list[AttritionRisk] = []
    for emp in employees:
        tenure = (today - emp.date_of_joining).days if emp.date_of_joining else None
        s, factors = score_employee(
            rating=ratings.get(emp.id), loan_outstanding=loans.get(emp.id, 0),
            has_current_mandatory_training=trained.get(emp.id, False), tenure_days=tenure,
        )
        band = _band(s)
        if band == RiskBand.low:
            continue
        risk = await _upsert_risk(db, emp, s, band, factors)
        flagged.append(risk)

    await db.flush()
    by_band = {
        b.value: sum(1 for r in flagged if r.band == b)
        for b in RiskBand if b != RiskBand.low
    }
    briefing = await _briefing(flagged, by_band, language=language)
    _audit(db, user_id=actor_id, action="attrition.scan",
           resource_type="attrition_scan", resource_id=uuid.uuid4(),
           metadata={"scanned": len(employees), "flagged": len(flagged)})
    await db.commit()
    flagged.sort(key=lambda r: r.score, reverse=True)
    return {
        "scanned": len(employees), "flagged": len(flagged), "by_band": by_band,
        "briefing": briefing, "risks": [_risk_info(r) for r in flagged],
    }


async def _upsert_risk(
    db: AsyncSession, emp: Employee, score: int, band: RiskBand, factors: list[str]
) -> AttritionRisk:
    existing = (await db.execute(
        select(AttritionRisk).where(AttritionRisk.employee_id == emp.id)
    )).scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if existing is not None:
        existing.score = score
        existing.band = band
        existing.factors = factors
        existing.last_scan_at = now
        return existing
    risk = AttritionRisk(
        employee_id=emp.id, employee_name=emp.full_name, hospital_id=emp.hospital_id,
        score=score, band=band, factors=factors, status=RiskStatus.open, last_scan_at=now,
    )
    db.add(risk)
    return risk


async def _latest_ratings(db: AsyncSession, emp_ids: list[uuid.UUID]) -> dict[uuid.UUID, float]:
    if not emp_ids:
        return {}
    rows = (await db.execute(
        select(Appraisal.employee_id, Appraisal.overall_rating, Appraisal.finalized_at)
        .where(Appraisal.employee_id.in_(emp_ids), Appraisal.status == AppraisalStatus.completed)
        .order_by(Appraisal.finalized_at.desc())
    )).all()
    out: dict[uuid.UUID, float] = {}
    for emp_id, rating, _ in rows:
        if emp_id not in out and rating is not None:  # first = latest
            out[emp_id] = float(rating)
    return out


async def _active_loan_outstanding(
    db: AsyncSession, emp_ids: list[uuid.UUID]
) -> dict[uuid.UUID, int]:
    if not emp_ids:
        return {}
    rows = (await db.execute(
        select(EmployeeLoan.employee_id, func.sum(EmployeeLoan.outstanding_paise))
        .where(EmployeeLoan.employee_id.in_(emp_ids), EmployeeLoan.status == LoanStatus.active)
        .group_by(EmployeeLoan.employee_id)
    )).all()
    return {emp_id: int(total or 0) for emp_id, total in rows}


async def _has_current_mandatory_training(
    db: AsyncSession, emp_ids: list[uuid.UUID], today: date
) -> dict[uuid.UUID, bool]:
    if not emp_ids:
        return {}
    rows = (await db.execute(
        select(TrainingRecord.employee_id, TrainingRecord.expires_on)
        .where(
            TrainingRecord.employee_id.in_(emp_ids),
            TrainingRecord.is_mandatory.is_(True),
            TrainingRecord.status == TrainingRecordStatus.completed,
        )
    )).all()
    out: dict[uuid.UUID, bool] = {}
    for emp_id, expires_on in rows:
        if expires_on is None or expires_on >= today:
            out[emp_id] = True
    return out


async def _briefing(
    flagged: list[AttritionRisk], by_band: dict[str, int], *, language: str
) -> str:
    if not flagged:
        return ""
    top_factors: dict[str, int] = {}
    for r in flagged:
        for f in (r.factors or []):
            top_factors[f] = top_factors.get(f, 0) + 1
    facts = {
        "flagged": len(flagged),
        "by_band": by_band,
        "top_factors": [k for k, _ in sorted(top_factors.items(), key=lambda kv: -kv[1])],
    }
    client = get_llm_client()
    system = (
        "You are an HR retention assistant. Given a JSON summary of staff flagged "
        "for attrition risk, write ONE short paragraph (max 3 sentences) advising HR "
        "what to prioritise. Do not invent numbers beyond the JSON."
    )
    lang_name = "Hindi" if language == "hi" else "English"
    return (await client.complete(
        system=f"{system}\nRespond in {lang_name}.",
        messages=[{"role": "user", "content": str(facts)}],
        intent="attrition_briefing", attrition_facts=facts, temperature=0.2, max_tokens=300,
    )).strip()


# ── list / review ─────────────────────────────────────────────────────
async def list_risks(
    db: AsyncSession, *, status: str | None = None, band: str | None = None,
) -> list[dict[str, Any]]:
    q = select(AttritionRisk)
    if status:
        try:
            q = q.where(AttritionRisk.status == RiskStatus(status))
        except ValueError as exc:
            raise ValueError(f"Invalid status: {status!r}") from exc
    if band:
        try:
            q = q.where(AttritionRisk.band == RiskBand(band))
        except ValueError as exc:
            raise ValueError(f"Invalid band: {band!r}") from exc
    q = q.order_by(AttritionRisk.score.desc())
    rows = (await db.execute(q)).scalars().all()
    return [_risk_info(r) for r in rows]


async def generate_action(
    db: AsyncSession, risk_id: uuid.UUID, actor_id: uuid.UUID | None, *, language: str = "en"
) -> dict[str, Any]:
    """Stage an AI-drafted retention action (pending — never auto-adopted)."""
    risk = await db.get(AttritionRisk, risk_id)
    if risk is None:
        raise LookupError("Attrition risk not found")
    facts = {
        "employee": risk.employee_name, "band": risk.band.value,
        "factors": list(risk.factors or []),
    }
    client = get_llm_client()
    system = (
        "You are an HR retention assistant. Given JSON about one at-risk employee, "
        "draft a concise, practical retention action plan (2-4 short steps) a manager "
        "can adopt or edit. Do not invent facts beyond the JSON."
    )
    lang_name = "Hindi" if language == "hi" else "English"
    draft = (await client.complete(
        system=f"{system}\nRespond in {lang_name}.",
        messages=[{"role": "user", "content": str(facts)}],
        intent="attrition_action", risk_facts=facts, temperature=0.4, max_tokens=400,
    )).strip()
    risk.recommended_action = draft
    risk.ai_action_status = RetentionActionStatus.pending
    await db.flush()
    _audit(db, user_id=actor_id, action="attrition.action_generate",
           resource_type="attrition_risk", resource_id=risk.id)
    await db.commit()
    return _risk_info(risk)


async def decide(
    db: AsyncSession, risk_id: uuid.UUID, decision: str, note: str | None,
    actor_id: uuid.UUID | None,
) -> dict[str, Any]:
    """Acknowledge (adopt any pending AI action — the HITL accept) or dismiss
    (discard it) a flagged risk.

    Raises:
        LookupError: risk not found.
        ValueError: invalid decision.
    """
    risk = await db.get(AttritionRisk, risk_id)
    if risk is None:
        raise LookupError("Attrition risk not found")
    d = decision.strip().lower()
    if d == "acknowledge":
        risk.status = RiskStatus.acknowledged
        if risk.ai_action_status == RetentionActionStatus.pending:
            risk.ai_action_status = RetentionActionStatus.accepted
    elif d == "dismiss":
        risk.status = RiskStatus.dismissed
        if risk.ai_action_status == RetentionActionStatus.pending:
            risk.ai_action_status = RetentionActionStatus.rejected
            risk.recommended_action = None
    else:
        raise ValueError(f"Invalid decision: {decision!r} (expected 'acknowledge' or 'dismiss')")
    risk.review_note = note
    risk.reviewed_by = actor_id
    risk.reviewed_at = datetime.now(timezone.utc)
    await db.flush()
    _audit(db, user_id=actor_id, action=f"attrition.{d}",
           resource_type="attrition_risk", resource_id=risk.id)
    await db.commit()
    return _risk_info(risk)
