"""Feedback engine runtime — triggers, invitations, submissions, lifecycle.

Owns the collection side of the feedback ecosystem (Phase 0):

* :func:`handle_event` — the trigger engine. Domain code (Phase 1+ hooks
  on the appointment/encounter/discharge/grievance state machines) and
  the admin manual-fire endpoint both call this with a domain event; it
  evaluates active rules, applies the survey-fatigue governor
  (per-respondent frequency cap + same-context dedupe), and issues
  tokenised invitations.
* :func:`get_survey_by_token` / :func:`submit_response` — the public
  tokenised survey flow. The token is the capability: unguessable
  (``secrets.token_urlsafe``), single-use, expiring. DPDP consent
  (policy version + server-side grant timestamp) is captured on the
  response for patient respondents.
* :func:`run_lifecycle_sweep` — advances ``issued → reminded`` and
  ``issued|reminded → expired``; scheduled from
  ``app/tasks/feedback_lifecycle.py``. Phase 0 only flips status —
  channel delivery (portal card, WhatsApp send) lands in Phase 1.

Vendor-agnostic (no FastAPI imports). Error contract: ``LookupError`` for
unknown tokens/ids, ``ValueError`` for domain violations (expired token,
already submitted, invalid answers) — routers map these to HTTP codes.
Mutations are audited by ``AuditMiddleware``.
"""

from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timedelta, timezone

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.feedback import (
    FeedbackAnswer,
    FeedbackEventType,
    FeedbackInvitation,
    FeedbackQuestion,
    FeedbackResponse,
    FeedbackScaleType,
    FeedbackTriggerRule,
    InvitationStatus,
    RespondentType,
    SurveyTemplate,
    SurveyTemplateStatus,
)
from app.schemas.feedback import AnswerSubmit, EventFireRequest
from app.services.feedback_admin_service import get_template_detail

log = structlog.get_logger()

# Statuses in which an invitation can still be answered.
_LIVE_STATUSES = (InvitationStatus.issued, InvitationStatus.reminded)

# Inclusive score bounds per scale type; None = free-form (text/tags).
_SCORE_BOUNDS: dict[FeedbackScaleType, tuple[float, float] | None] = {
    FeedbackScaleType.likert5: (1, 5),
    FeedbackScaleType.nps: (0, 10),
    FeedbackScaleType.yes_no: (0, 1),
    FeedbackScaleType.text: None,
    FeedbackScaleType.tags: None,
}


def _respondent_column(respondent_type: RespondentType):
    return {
        RespondentType.patient: FeedbackInvitation.patient_id,
        RespondentType.employee: FeedbackInvitation.employee_id,
        RespondentType.doctor: FeedbackInvitation.doctor_id,
    }[respondent_type]


def _respondent_id(event: EventFireRequest) -> uuid.UUID | None:
    return {
        RespondentType.patient: event.patient_id,
        RespondentType.employee: event.employee_id,
        RespondentType.doctor: event.doctor_id,
    }[event.respondent_type]


async def handle_event(db: AsyncSession, event: EventFireRequest) -> list[FeedbackInvitation]:
    """Evaluate trigger rules for a domain event and issue invitations.

    Eligibility per rule (all must pass):
      1. Rule is active and its template is still ``published`` — retiring
         a template silently disables its rules.
      2. **Frequency cap**: no invitation from this rule to the same
         respondent within ``frequency_cap_days`` (0 disables the cap).
      3. **Context dedupe**: no live/completed invitation for the same
         template + same episode link (appointment/encounter/admission/
         grievance) — a re-fired event never double-invites.

    Returns:
        The invitations created (possibly empty — a skipped rule is not
        an error; producers fire-and-forget).

    Raises:
        ValueError: The respondent id matching ``respondent_type`` is
            missing from the event payload.
    """
    respondent_id = _respondent_id(event)
    if respondent_id is None:
        raise ValueError(f"{event.respondent_type.value}_id is required for this respondent type")

    now = datetime.now(timezone.utc)
    rules = (
        (
            await db.execute(
                select(FeedbackTriggerRule)
                .join(SurveyTemplate, FeedbackTriggerRule.template_id == SurveyTemplate.id)
                .where(
                    FeedbackTriggerRule.event_type == event.event_type,
                    FeedbackTriggerRule.is_active.is_(True),
                    SurveyTemplate.status == SurveyTemplateStatus.published,
                )
            )
        )
        .scalars()
        .all()
    )

    created: list[FeedbackInvitation] = []
    for rule in rules:
        if await _is_capped(db, rule, event.respondent_type, respondent_id, now):
            log.info("feedback_invite_capped", rule_id=str(rule.id))
            continue
        if await _is_duplicate_context(db, rule.template_id, event):
            log.info("feedback_invite_context_dupe", rule_id=str(rule.id))
            continue

        template = await db.get(SurveyTemplate, rule.template_id)
        deliver_at = now + timedelta(minutes=rule.delay_minutes)
        invitation = FeedbackInvitation(
            token=secrets.token_urlsafe(32),
            template_id=rule.template_id,
            trigger_rule_id=rule.id,
            respondent_type=event.respondent_type,
            patient_id=event.patient_id,
            employee_id=event.employee_id,
            doctor_id=event.doctor_id,
            appointment_id=event.appointment_id,
            encounter_id=event.encounter_id,
            admission_id=event.admission_id,
            grievance_ticket_id=event.grievance_ticket_id,
            context=event.context,
            channel=rule.channel,
            issued_at=now,
            deliver_at=deliver_at,
            remind_at=deliver_at + timedelta(days=template.remind_after_days),
            expires_at=deliver_at + timedelta(days=template.expiry_days),
        )
        db.add(invitation)
        created.append(invitation)

    if created:
        await db.commit()
        for inv in created:
            await db.refresh(inv)
        # UUIDs only — never respondent PII (structlog rule).
        log.info(
            "feedback_invitations_issued",
            event_type=event.event_type.value,
            count=len(created),
        )
    return created


async def _is_capped(
    db: AsyncSession,
    rule: FeedbackTriggerRule,
    respondent_type: RespondentType,
    respondent_id: uuid.UUID,
    now: datetime,
) -> bool:
    """True when this rule already invited this respondent inside the cap window."""
    if rule.frequency_cap_days <= 0:
        return False
    window_start = now - timedelta(days=rule.frequency_cap_days)
    recent = (
        await db.execute(
            select(FeedbackInvitation.id)
            .where(
                FeedbackInvitation.trigger_rule_id == rule.id,
                _respondent_column(respondent_type) == respondent_id,
                FeedbackInvitation.issued_at >= window_start,
                FeedbackInvitation.status != InvitationStatus.cancelled,
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    return recent is not None


async def _is_duplicate_context(
    db: AsyncSession, template_id: uuid.UUID, event: EventFireRequest
) -> bool:
    """True when the same template already has an invitation for the same
    episode link — protects against event replays and double-fires."""
    context_filters = [
        (FeedbackInvitation.appointment_id, event.appointment_id),
        (FeedbackInvitation.encounter_id, event.encounter_id),
        (FeedbackInvitation.admission_id, event.admission_id),
        (FeedbackInvitation.grievance_ticket_id, event.grievance_ticket_id),
    ]
    for column, value in context_filters:
        if value is None:
            continue
        existing = (
            await db.execute(
                select(FeedbackInvitation.id)
                .where(
                    FeedbackInvitation.template_id == template_id,
                    column == value,
                    FeedbackInvitation.status != InvitationStatus.cancelled,
                )
                .limit(1)
            )
        ).scalar_one_or_none()
        if existing is not None:
            return True
    return False


# ── Public tokenised survey flow ──────────────────────────────────────────────


async def _load_live_invitation(db: AsyncSession, token: str) -> FeedbackInvitation:
    """Resolve a token to an answerable invitation.

    Raises:
        LookupError: Unknown token.
        ValueError: Already completed / cancelled / expired (also flips a
            stale-but-unswept invitation to ``expired`` eagerly so the
            respondent never answers past the window).
    """
    invitation = (
        await db.execute(select(FeedbackInvitation).where(FeedbackInvitation.token == token))
    ).scalar_one_or_none()
    if invitation is None:
        raise LookupError("Invitation not found")

    if invitation.status not in _LIVE_STATUSES:
        raise ValueError(f"Invitation is {invitation.status.value}")

    expires_at = invitation.expires_at
    if expires_at.tzinfo is None:
        # SQLite round-trips DateTime(timezone=True) as naive UTC.
        expires_at = expires_at.replace(tzinfo=timezone.utc)
    if expires_at <= datetime.now(timezone.utc):
        invitation.status = InvitationStatus.expired
        await db.commit()
        raise ValueError("Invitation is expired")

    return invitation


async def get_survey_by_token(
    db: AsyncSession, token: str
) -> tuple[FeedbackInvitation, SurveyTemplate]:
    """Return the invitation + its template (questions eager-loaded) for
    rendering. Identity-free by design — see ``schemas/feedback.py``."""
    invitation = await _load_live_invitation(db, token)
    template = await get_template_detail(db, invitation.template_id)
    return invitation, template


async def submit_response(
    db: AsyncSession,
    token: str,
    answers: list[AnswerSubmit],
    *,
    language: str = "en",
    consent_policy_version: str | None = None,
) -> FeedbackResponse:
    """Validate and persist a submission, completing the invitation.

    Validation:
      * every answered question must belong to the template;
      * every required question must be answered;
      * value shape must match the scale (score within bounds for
        likert5/nps/yes_no, non-blank text for ``text``, list for ``tags``);
      * patient respondents must supply ``consent_policy_version`` (DPDP —
        the grant timestamp is stamped server-side, never client-supplied).

    Raises:
        LookupError: Unknown token.
        ValueError: Dead/expired invitation or any validation failure.
    """
    invitation = await _load_live_invitation(db, token)

    if invitation.respondent_type == RespondentType.patient and not consent_policy_version:
        raise ValueError("consent_policy_version is required for patient feedback (DPDP)")

    template = await get_template_detail(db, invitation.template_id)
    links_by_qid = {link.question_id: link for link in template.questions}

    seen: set[uuid.UUID] = set()
    for answer in answers:
        if answer.question_id not in links_by_qid:
            raise ValueError("Answer references a question not on this survey")
        if answer.question_id in seen:
            raise ValueError("Duplicate answer for a question")
        seen.add(answer.question_id)
        _validate_answer(answer, links_by_qid[answer.question_id].question)

    missing_required = [
        link.question.code
        for link in template.questions
        if link.is_required and link.question_id not in seen
    ]
    if missing_required:
        raise ValueError("Missing required answer(s): " + ", ".join(sorted(missing_required)))

    now = datetime.now(timezone.utc)
    response = FeedbackResponse(
        invitation_id=invitation.id,
        template_id=invitation.template_id,
        language=language,
        submitted_at=now,
        consent_policy_version=consent_policy_version,
        consent_granted_at=now if consent_policy_version else None,
        doctor_id=(
            invitation.doctor_id
            if invitation.respondent_type == RespondentType.patient
            else None
        ),
    )
    db.add(response)
    await db.flush()

    for answer in answers:
        db.add(
            FeedbackAnswer(
                response_id=response.id,
                question_id=answer.question_id,
                score=answer.score,
                value_text=answer.value_text,
                value_json=answer.value_json,
            )
        )

    invitation.status = InvitationStatus.completed
    invitation.completed_at = now

    # Closed loop: a patient detractor response opens a service-recovery
    # ticket in the same transaction — the signal is never lost between
    # submit and a later analytics pass.
    if invitation.respondent_type == RespondentType.patient:
        questions_by_id = {link.question_id: link.question for link in template.questions}
        if _is_detractor(answers, questions_by_id):
            await _open_recovery_ticket(db, invitation, template, answers, questions_by_id)

    await db.commit()
    await db.refresh(response)

    log.info(
        "feedback_response_submitted",
        response_id=str(response.id),
        template_id=str(invitation.template_id),
    )
    return response


def _validate_answer(answer: AnswerSubmit, question: FeedbackQuestion) -> None:
    """Enforce the one-value-field-per-scale contract."""
    bounds = _SCORE_BOUNDS[question.scale_type]
    if bounds is not None:
        if answer.score is None:
            raise ValueError(f"Question '{question.code}' requires a score")
        low, high = bounds
        if not (low <= answer.score <= high):
            raise ValueError(
                f"Score for '{question.code}' must be between {low:g} and {high:g}"
            )
    elif question.scale_type == FeedbackScaleType.text:
        if not (answer.value_text or "").strip():
            raise ValueError(f"Question '{question.code}' requires text")
    elif question.scale_type == FeedbackScaleType.tags:
        if not answer.value_json:
            raise ValueError(f"Question '{question.code}' requires at least one tag")


# ── Lifecycle sweep (APScheduler) ─────────────────────────────────────────────


async def run_lifecycle_sweep(db: AsyncSession) -> dict[str, int]:
    """Advance invitation lifecycles; returns counts for job logging.

    * ``issued`` past ``remind_at`` → ``reminded`` (Phase 1 attaches the
      actual notification/WhatsApp send to this transition).
    * ``issued``/``reminded`` past ``expires_at`` → ``expired``.

    Idempotent — re-running moves nothing twice.
    """
    now = datetime.now(timezone.utc)

    live = (
        (
            await db.execute(
                select(FeedbackInvitation).where(FeedbackInvitation.status.in_(_LIVE_STATUSES))
            )
        )
        .scalars()
        .all()
    )

    reminded = expired = 0
    for invitation in live:
        expires_at = invitation.expires_at
        if expires_at.tzinfo is None:  # SQLite naive-UTC round-trip
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        remind_at = invitation.remind_at
        if remind_at is not None and remind_at.tzinfo is None:
            remind_at = remind_at.replace(tzinfo=timezone.utc)

        if expires_at <= now:
            invitation.status = InvitationStatus.expired
            expired += 1
        elif (
            invitation.status == InvitationStatus.issued
            and remind_at is not None
            and remind_at <= now
        ):
            invitation.status = InvitationStatus.reminded
            reminded += 1

    if reminded or expired:
        await db.commit()
    return {"reminded": reminded, "expired": expired}


# ── Phase 1: domain hooks + patient portal surface ────────────────────────────


async def fire_appointment_completed(db: AsyncSession, appointment) -> None:
    """Feed an appointment-completion into the trigger engine — safely.

    Called from the clinical completion paths (OPD queue complete, doctor
    queue-board DONE) *after* their own commit. Feedback is best-effort
    decoration on the clinical flow: any failure here is logged and
    swallowed so a survey bug can never break completing a consultation.

    ``doctor_id`` rides along for subject attribution (the response's
    department/doctor pivot), not as the respondent — the patient is.
    """
    try:
        await handle_event(
            db,
            EventFireRequest(
                event_type=FeedbackEventType.appointment_completed,
                respondent_type=RespondentType.patient,
                patient_id=appointment.patient_id,
                doctor_id=appointment.doctor_id,
                appointment_id=appointment.id,
            ),
        )
    except Exception as exc:  # noqa: BLE001 — never propagate into clinical flow
        log.warning("feedback_appointment_hook_failed", error=str(exc))


async def list_portal_invitations(
    db: AsyncSession, patient_id: uuid.UUID
) -> list[tuple[FeedbackInvitation, SurveyTemplate, int]]:
    """Pending surveys for the patient-portal feedback card.

    Only invitations that are live, past their ``deliver_at`` (the rule
    delay), and not yet expired. Returns the invitation, its template,
    and the template's question count (the card shows "~N questions").
    Caller resolves ``patient_id`` through the caregiver-aware
    dependency — this function trusts it.
    """
    from sqlalchemy import func

    from app.models.feedback import SurveyTemplateQuestion

    now = datetime.now(timezone.utc)
    count_sq = (
        select(
            SurveyTemplateQuestion.template_id,
            func.count(SurveyTemplateQuestion.id).label("qcount"),
        )
        .group_by(SurveyTemplateQuestion.template_id)
        .subquery()
    )
    rows = (
        await db.execute(
            select(FeedbackInvitation, SurveyTemplate, func.coalesce(count_sq.c.qcount, 0))
            .join(SurveyTemplate, FeedbackInvitation.template_id == SurveyTemplate.id)
            .outerjoin(count_sq, count_sq.c.template_id == SurveyTemplate.id)
            .where(
                FeedbackInvitation.patient_id == patient_id,
                FeedbackInvitation.status.in_(_LIVE_STATUSES),
            )
            .order_by(FeedbackInvitation.issued_at.desc())
        )
    ).all()

    visible: list[tuple[FeedbackInvitation, SurveyTemplate, int]] = []
    for invitation, template, qcount in rows:
        deliver_at = invitation.deliver_at
        expires_at = invitation.expires_at
        if deliver_at.tzinfo is None:  # SQLite naive-UTC round-trip
            deliver_at = deliver_at.replace(tzinfo=timezone.utc)
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if deliver_at <= now < expires_at:
            visible.append((invitation, template, int(qcount)))
    return visible


# Any of these marks a response as a detractor signal needing recovery.
_DETRACTOR_NPS_MAX = 6.0
_DETRACTOR_LIKERT_MAX = 2.0


def _is_detractor(answers: list[AnswerSubmit], questions_by_id: dict) -> bool:
    """Press-Ganey-style service-recovery trigger: NPS 0–6, any 1–2/5, or a
    'no' on a yes/no item."""
    for answer in answers:
        question = questions_by_id.get(answer.question_id)
        if question is None or answer.score is None:
            continue
        if question.scale_type == FeedbackScaleType.nps and answer.score <= _DETRACTOR_NPS_MAX:
            return True
        if (
            question.scale_type == FeedbackScaleType.likert5
            and answer.score <= _DETRACTOR_LIKERT_MAX
        ):
            return True
        if question.scale_type == FeedbackScaleType.yes_no and answer.score == 0:
            return True
    return False


async def _open_recovery_ticket(
    db: AsyncSession,
    invitation: FeedbackInvitation,
    template: SurveyTemplate,
    answers: list[AnswerSubmit],
    questions_by_id: dict,
) -> None:
    """Open a grievance ticket for a detractor response (closed loop).

    Reuses the existing grievance queue as the service-recovery queue
    (design decision in docs/feedback-ecosystem-design.md §2.1). The
    description carries low scores by question code + any verbatims —
    no patient identifiers beyond the linked ``patient_id`` FK.
    """
    from app.models.grievance_ticket import GrievanceStatus, GrievanceTicket
    from app.models.patient import Patient

    patient = await db.get(Patient, invitation.patient_id)

    lines: list[str] = [
        f"Auto-created from feedback response (template {template.code} v{template.version}).",
        f"Invitation: {invitation.id}",
    ]
    for answer in answers:
        question = questions_by_id.get(answer.question_id)
        if question is None:
            continue
        if answer.score is not None:
            lines.append(f"- {question.code}: {answer.score:g}")
        elif answer.value_text:
            lines.append(f'- {question.code}: "{answer.value_text[:300]}"')

    ticket = GrievanceTicket(
        patient_id=invitation.patient_id,
        submitter_name=patient.full_name if patient else "Feedback respondent",
        # Routing placeholder — recovery items are worked from the admin
        # grievance queue, not answered by email.
        submitter_email="feedback-recovery@regencyhealthcare.in",
        subject=f"Service recovery: {template.name_en}",
        description="\n".join(lines)[:2000],
        status=GrievanceStatus.open,
    )
    db.add(ticket)
    await db.flush()

    # Back-link on the invitation so admins can hop response ↔ ticket.
    invitation.context = {**(invitation.context or {}), "recovery_ticket_id": str(ticket.id)}
    log.info(
        "feedback_recovery_ticket_opened",
        ticket_id=str(ticket.id),
        invitation_id=str(invitation.id),
    )


async def list_recent_invitations(db: AsyncSession, *, limit: int = 50) -> list[FeedbackInvitation]:
    """Most recent invitations for the admin builder's visibility panel."""
    return list(
        (
            await db.execute(
                select(FeedbackInvitation)
                .order_by(FeedbackInvitation.issued_at.desc())
                .limit(limit)
            )
        )
        .scalars()
        .all()
    )


# Producers wired in Phase 1+ pass these through handle_event; exported so
# hooks don't re-import the enum from models directly.
__all__ = [
    "FeedbackEventType",
    "handle_event",
    "get_survey_by_token",
    "submit_response",
    "run_lifecycle_sweep",
    "list_recent_invitations",
]
