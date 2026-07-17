"""Leadership XM command-centre service (feedback ecosystem Phase 5).

The read side that ties all four feedback populations together — possible
only because every phase wrote into one signal store (design §2.4):

* :func:`executive_overview` — Layer 1: patient NPS · employee eNPS ·
  ops score · response-rate health · recovery-queue/SLA stats.
* :func:`department_matrix` — Layer 2: the engagement↔experience
  correlation view. Per department: staff pulse × service scorecard ×
  ops-flag average (+ the patient column where department attribution
  exists). k-anonymity (``FEEDBACK_K_MIN``) carries through from the
  Phase 3 aggregates — suppression happens here, in the query layer.
* :func:`top_negative_themes` — drill-down tag counts + implicit signals.
* :func:`recovery_queue` — Layer 3: the closed-loop work list (patient
  detractor recoveries + urgent doctor ops-flags) with age and SLA flags.
* :func:`ingest_implicit_signals` — Medallia's "signals, not surveys":
  folds patient grievances and negative Aria voice-call sentiment into
  ``feedback_signals`` (idempotent; scheduled from the feedback sweep).

Privacy: everything here returns aggregates or work items — never raw
employee answers; department rows below the k-floor come back suppressed
for every caller, leadership included.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timedelta, timezone

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.feedback import (
    FeedbackAnswer,
    FeedbackInvitation,
    FeedbackQuestion,
    FeedbackResponse,
    FeedbackScaleType,
    FeedbackSignal,
    FeedbackSignalSource,
    InvitationStatus,
    RespondentType,
    SurveyInstrumentType,
    SurveyTemplate,
)

log = structlog.get_logger()

# A recovery/ops work item older than this (and still open) is an SLA breach.
_SLA_HOURS = 72

# Routing addresses that mark grievance rows as feedback-born work items.
_WORK_ITEM_EMAILS = (
    "feedback-recovery@regencyhealthcare.in",
    "ops-flags@regencyhealthcare.in",
)


def _utc(dt: datetime) -> datetime:
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt


def _nps(scores: list[float]) -> int | None:
    if not scores:
        return None
    promoters = sum(1 for s in scores if s >= 9)
    detractors = sum(1 for s in scores if s <= 6)
    return round(100 * (promoters - detractors) / len(scores))


async def _nps_for(
    db: AsyncSession,
    *,
    respondent: RespondentType,
    instrument: SurveyInstrumentType | None,
    since: datetime,
) -> int | None:
    stmt = (
        select(FeedbackAnswer.score)
        .join(FeedbackResponse, FeedbackAnswer.response_id == FeedbackResponse.id)
        .join(FeedbackInvitation, FeedbackResponse.invitation_id == FeedbackInvitation.id)
        .join(FeedbackQuestion, FeedbackAnswer.question_id == FeedbackQuestion.id)
        .where(
            FeedbackInvitation.respondent_type == respondent,
            FeedbackQuestion.scale_type == FeedbackScaleType.nps,
            FeedbackAnswer.score.is_not(None),
            FeedbackResponse.submitted_at >= since,
        )
    )
    if instrument is not None:
        stmt = stmt.join(
            SurveyTemplate, FeedbackResponse.template_id == SurveyTemplate.id
        ).where(SurveyTemplate.instrument_type == instrument)
    scores = [float(s) for s in (await db.execute(stmt)).scalars()]
    return _nps(scores)


async def executive_overview(db: AsyncSession, *, days: int = 30) -> dict:
    """Layer 1 — the single-screen leadership summary."""
    now = datetime.now(timezone.utc)
    since = now - timedelta(days=days)

    patient_nps = await _nps_for(
        db, respondent=RespondentType.patient, instrument=None, since=since
    )
    enps = await _nps_for(
        db,
        respondent=RespondentType.employee,
        instrument=SurveyInstrumentType.pulse,
        since=since,
    )

    # Ops score: scorecard likert answers + rated doctor ops-flags, one blended 1–5.
    scorecard_scores = [
        float(s)
        for s in (
            await db.execute(
                select(FeedbackAnswer.score)
                .join(FeedbackResponse, FeedbackAnswer.response_id == FeedbackResponse.id)
                .join(SurveyTemplate, FeedbackResponse.template_id == SurveyTemplate.id)
                .join(FeedbackQuestion, FeedbackAnswer.question_id == FeedbackQuestion.id)
                .where(
                    SurveyTemplate.instrument_type == SurveyInstrumentType.scorecard,
                    FeedbackQuestion.scale_type == FeedbackScaleType.likert5,
                    FeedbackAnswer.score.is_not(None),
                    FeedbackResponse.submitted_at >= since,
                )
            )
        ).scalars()
    ]
    flag_scores = [
        float(s)
        for s in (
            await db.execute(
                select(FeedbackSignal.score).where(
                    FeedbackSignal.source == FeedbackSignalSource.ops_flag,
                    FeedbackSignal.score.is_not(None),
                    FeedbackSignal.occurred_at >= since,
                )
            )
        ).scalars()
    ]
    ops_pool = scorecard_scores + flag_scores
    ops_score = round(sum(ops_pool) / len(ops_pool), 2) if ops_pool else None

    # Response-rate health across every population.
    invitations = (
        await db.execute(
            select(FeedbackInvitation.status).where(FeedbackInvitation.issued_at >= since)
        )
    ).scalars().all()
    answerable = [s for s in invitations if s != InvitationStatus.cancelled]
    completed = sum(1 for s in answerable if s == InvitationStatus.completed)
    response_rate = round(100 * completed / len(answerable)) if answerable else None

    queue = await recovery_queue(db)
    return {
        "days": days,
        "patient_nps": patient_nps,
        "enps": enps,
        "ops_score": ops_score,
        "invitations_sent": len(answerable),
        "responses": completed,
        "response_rate": response_rate,
        "recovery_open": len(queue),
        "recovery_breached": sum(1 for item in queue if item["sla_breached"]),
    }


async def department_matrix(db: AsyncSession, *, days: int = 90) -> list[dict]:
    """Layer 2 — engagement↔experience correlation per department.

    Columns: staff pulse avg (cohort), service scorecard avg (as
    provider), ops-flag avg (as subject), patient avg where department
    attribution exists. Pulse and scorecard columns inherit the Phase 3
    k-anonymity suppression; ops flags and patient columns are not
    employee-identifying and show at any n.
    """
    from app.services.feedback_admin_service import pulse_summary, scorecard_summary

    pulse_rows = {r["department_id"]: r for r in await pulse_summary(db, days=days)}
    scorecard_rows = {r["department_id"]: r for r in await scorecard_summary(db, days=days)}

    since = datetime.now(timezone.utc) - timedelta(days=days)
    flag_rows = (
        await db.execute(
            select(FeedbackSignal.subject_id, FeedbackSignal.score).where(
                FeedbackSignal.source == FeedbackSignalSource.ops_flag,
                FeedbackSignal.subject_type == "department",
                FeedbackSignal.subject_id.is_not(None),
                FeedbackSignal.occurred_at >= since,
            )
        )
    ).all()
    flags_by_dept: dict[uuid.UUID, list[float]] = {}
    flag_counts: dict[uuid.UUID, int] = {}
    for dept_id, score in flag_rows:
        flag_counts[dept_id] = flag_counts.get(dept_id, 0) + 1
        if score is not None:
            flags_by_dept.setdefault(dept_id, []).append(float(score))

    patient_rows = (
        await db.execute(
            select(FeedbackResponse.department_id, FeedbackAnswer.score)
            .join(FeedbackAnswer, FeedbackAnswer.response_id == FeedbackResponse.id)
            .join(FeedbackInvitation, FeedbackResponse.invitation_id == FeedbackInvitation.id)
            .join(FeedbackQuestion, FeedbackAnswer.question_id == FeedbackQuestion.id)
            .where(
                FeedbackInvitation.respondent_type == RespondentType.patient,
                FeedbackResponse.department_id.is_not(None),
                FeedbackQuestion.scale_type == FeedbackScaleType.likert5,
                FeedbackAnswer.score.is_not(None),
                FeedbackResponse.submitted_at >= since,
            )
        )
    ).all()
    patient_by_dept: dict[uuid.UUID, list[float]] = {}
    for dept_id, score in patient_rows:
        patient_by_dept.setdefault(dept_id, []).append(float(score))

    from app.models.employee import Department

    dept_ids = (
        set(pulse_rows)
        | set(scorecard_rows)
        | set(flags_by_dept)
        | set(flag_counts)
        | set(patient_by_dept)
    )
    matrix: list[dict] = []
    for dept_id in dept_ids:
        department = await db.get(Department, dept_id)
        pulse = pulse_rows.get(dept_id)
        scorecard = scorecard_rows.get(dept_id)
        flags = flags_by_dept.get(dept_id, [])
        patient = patient_by_dept.get(dept_id, [])
        matrix.append(
            {
                "department_id": dept_id,
                "department_name": department.name_en if department else "—",
                "pulse_avg": pulse["avg_score"] if pulse else None,
                "pulse_suppressed": bool(pulse and pulse["suppressed"]),
                "enps": pulse["enps"] if pulse else None,
                "scorecard_avg": scorecard["avg_score"] if scorecard else None,
                "scorecard_suppressed": bool(scorecard and scorecard["suppressed"]),
                "ops_flag_avg": (
                    round(sum(flags) / len(flags), 2) if flags else None
                ),
                "ops_flag_count": flag_counts.get(dept_id, 0),
                "patient_avg": (
                    round(sum(patient) / len(patient), 2) if patient else None
                ),
            }
        )
    matrix.sort(key=lambda r: r["department_name"])
    return matrix


async def top_negative_themes(db: AsyncSession, *, days: int = 30, limit: int = 8) -> list[dict]:
    """Rising negative themes: drill-down tags picked after low ratings +
    implicit signals (grievances, negative voice sentiment)."""
    since = datetime.now(timezone.utc) - timedelta(days=days)

    counts: dict[str, int] = {}

    tag_rows = (
        await db.execute(
            select(FeedbackAnswer.value_json)
            .join(FeedbackResponse, FeedbackAnswer.response_id == FeedbackResponse.id)
            .where(
                FeedbackAnswer.value_json.is_not(None),
                FeedbackResponse.submitted_at >= since,
            )
        )
    ).scalars()
    for tags in tag_rows:
        if isinstance(tags, list):
            for tag in tags:
                counts[str(tag)] = counts.get(str(tag), 0) + 1

    signal_rows = (
        await db.execute(
            select(FeedbackSignal.metric).where(
                FeedbackSignal.source.in_(
                    [FeedbackSignalSource.grievance, FeedbackSignalSource.voice]
                ),
                FeedbackSignal.occurred_at >= since,
            )
        )
    ).scalars()
    for metric in signal_rows:
        counts[metric] = counts.get(metric, 0) + 1

    ranked = sorted(counts.items(), key=lambda kv: kv[1], reverse=True)[:limit]
    return [{"theme": theme, "count": count} for theme, count in ranked]


async def recovery_queue(db: AsyncSession) -> list[dict]:
    """Layer 3 — open closed-loop work items with age + SLA flags."""
    from app.models.grievance_ticket import GrievanceStatus, GrievanceTicket

    now = datetime.now(timezone.utc)
    rows = (
        (
            await db.execute(
                select(GrievanceTicket)
                .where(
                    GrievanceTicket.submitter_email.in_(_WORK_ITEM_EMAILS),
                    GrievanceTicket.status.in_(
                        [GrievanceStatus.open, GrievanceStatus.in_progress]
                    ),
                )
                .order_by(GrievanceTicket.created_at.asc())
            )
        )
        .scalars()
        .all()
    )
    queue = []
    for ticket in rows:
        age_hours = round((now - _utc(ticket.created_at)).total_seconds() / 3600, 1)
        queue.append(
            {
                "ticket_id": ticket.id,
                "subject": ticket.subject,
                "status": ticket.status.value,
                "assigned": ticket.assigned_to is not None,
                "age_hours": age_hours,
                "sla_breached": age_hours > _SLA_HOURS,
            }
        )
    return queue


async def ingest_implicit_signals(db: AsyncSession) -> dict[str, int]:
    """Fold implicit feedback into the signal store (idempotent).

    * Patient grievances (excluding the feedback-born work items — those
      ARE the closed loop, not new signals) → ``source=grievance``.
    * Aria voice calls with negative analytics sentiment →
      ``source=voice``.

    Dedupe: each source row's id is recorded in ``themes.ref`` and
    checked before insert. Scheduled from the feedback sweep job.
    """
    from app.models.grievance_ticket import GrievanceTicket

    now = datetime.now(timezone.utc)
    ingested = {"grievance": 0, "voice": 0}

    existing_refs: set[str] = set()
    for themes in (
        await db.execute(
            select(FeedbackSignal.themes).where(
                FeedbackSignal.source.in_(
                    [FeedbackSignalSource.grievance, FeedbackSignalSource.voice]
                )
            )
        )
    ).scalars():
        if isinstance(themes, dict) and themes.get("ref"):
            existing_refs.add(str(themes["ref"]))

    grievances = (
        (
            await db.execute(
                select(GrievanceTicket).where(
                    GrievanceTicket.submitter_email.not_in(_WORK_ITEM_EMAILS)
                )
            )
        )
        .scalars()
        .all()
    )
    for ticket in grievances:
        ref = f"grievance:{ticket.id}"
        if ref in existing_refs:
            continue
        db.add(
            FeedbackSignal(
                source=FeedbackSignalSource.grievance,
                subject_type="facility",
                metric="grievance",
                sentiment="negative",
                themes={"ref": ref},
                occurred_at=_utc(ticket.created_at) if ticket.created_at else now,
            )
        )
        ingested["grievance"] += 1

    from app.models.voice_call import VoiceCallAnalytics

    negative_calls = (
        await db.execute(
            select(VoiceCallAnalytics).where(VoiceCallAnalytics.sentiment == "negative")
        )
    ).scalars().all()
    for analytics in negative_calls:
        ref = f"voice:{analytics.call_id}"
        if ref in existing_refs:
            continue
        db.add(
            FeedbackSignal(
                source=FeedbackSignalSource.voice,
                subject_type="facility",
                metric="voice_negative",
                sentiment="negative",
                themes={"ref": ref},
                occurred_at=_utc(analytics.created_at) if analytics.created_at else now,
            )
        )
        ingested["voice"] += 1

    if any(ingested.values()):
        await db.commit()
        log.info("feedback_implicit_ingested", **ingested)
    return ingested
