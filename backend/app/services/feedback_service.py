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
    FeedbackChannel,
    FeedbackEventType,
    FeedbackInvitation,
    FeedbackQuestion,
    FeedbackResponse,
    FeedbackScaleType,
    FeedbackTriggerRule,
    InvitationStatus,
    RespondentType,
    SurveyInstrumentType,
    SurveyTemplate,
    SurveyTemplateQuestion,
    SurveyTemplateStatus,
)
from app.schemas.feedback import AnswerSubmit, EventFireRequest
from app.services.feedback_admin_service import get_template_detail

log = structlog.get_logger()

# Statuses in which an invitation can still be answered.
_LIVE_STATUSES = (InvitationStatus.issued, InvitationStatus.reminded)

# Reserved module tag: questions held out of the normal flow and spliced in
# by the wizard only after a low rating (adaptive drill-down, Phase 2).
DRILLDOWN_MODULE = "drilldown"

# Journey module tags the assembler can select (template authors tag
# questions with these via survey_template_questions.module).
MODULE_EMERGENCY = "emergency_admission"
MODULE_ICU = "icu"
MODULE_OT = "ot"
MODULE_WAIT_TIME = "wait_time"

# An OPD consult starting this many minutes after its estimate pulls the
# wait-time module into the post-visit survey.
_WAIT_TIME_THRESHOLD_MINUTES = 30

# Routing address stamped on auto-created service-recovery tickets — also
# how the "you said, we did" hook recognises a ticket as feedback-born.
RECOVERY_ROUTING_EMAIL = "feedback-recovery@regencyhealthcare.in"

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
      2. **Global governor** (Phase 2): at most one survey per respondent
         per ``settings.FEEDBACK_GLOBAL_CAP_DAYS`` across *all* rules. The
         IPD discharge instrument bypasses the cap and instead *cancels*
         the respondent's pending micro-surveys — the discharge instrument
         embeds those touchpoints (survey-fatigue design, §2.1).
      3. **Per-rule frequency cap**: no invitation from this rule to the
         same respondent within ``frequency_cap_days`` (0 disables).
      4. **Context dedupe**: no live/completed invitation for the same
         template + same episode link (appointment/encounter/admission/
         grievance) — a re-fired event never double-invites.

    Journey assembly: module tags are computed from the episode context
    once per event and frozen onto ``invitation.context["modules"]`` so
    the survey a respondent sees never changes after issue.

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
    if not rules:
        return []

    globally_capped = await _is_globally_capped(db, event.respondent_type, respondent_id, now)
    modules, context_extra = await _journey_modules(db, event)

    created: list[FeedbackInvitation] = []
    for rule in rules:
        template = await db.get(SurveyTemplate, rule.template_id)
        is_ipd = template.instrument_type == SurveyInstrumentType.ipd

        if globally_capped and not is_ipd:
            log.info("feedback_invite_globally_capped", rule_id=str(rule.id))
            continue
        if await _is_capped(db, rule, event.respondent_type, respondent_id, now):
            log.info("feedback_invite_capped", rule_id=str(rule.id))
            continue
        if await _is_duplicate_context(db, rule.template_id, event):
            log.info("feedback_invite_context_dupe", rule_id=str(rule.id))
            continue

        if is_ipd:
            # The discharge instrument supersedes pending micro-surveys for
            # this respondent — one comprehensive survey, not three pings.
            await _cancel_pending_invitations(db, event.respondent_type, respondent_id)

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
            context={**(event.context or {}), **context_extra, "modules": modules},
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


async def _is_globally_capped(
    db: AsyncSession,
    respondent_type: RespondentType,
    respondent_id: uuid.UUID,
    now: datetime,
) -> bool:
    """Survey-fatigue governor: True when ANY rule already surveyed this
    respondent inside the global window (Qualtrics-style contact cap).

    Patients only — employee instruments (pulse, scorecards) are paced by
    their own cycle cadences, and a pulse must never block a scorecard.
    """
    from app.config import settings

    if respondent_type != RespondentType.patient:
        return False
    if settings.FEEDBACK_GLOBAL_CAP_DAYS <= 0:
        return False
    window_start = now - timedelta(days=settings.FEEDBACK_GLOBAL_CAP_DAYS)
    prior = (
        await db.execute(
            select(FeedbackInvitation.id)
            .where(
                _respondent_column(respondent_type) == respondent_id,
                FeedbackInvitation.issued_at >= window_start,
                FeedbackInvitation.status != InvitationStatus.cancelled,
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    return prior is not None


async def _cancel_pending_invitations(
    db: AsyncSession, respondent_type: RespondentType, respondent_id: uuid.UUID
) -> None:
    """Cancel the respondent's still-answerable invitations (IPD supersede)."""
    pending = (
        (
            await db.execute(
                select(FeedbackInvitation).where(
                    _respondent_column(respondent_type) == respondent_id,
                    FeedbackInvitation.status.in_(_LIVE_STATUSES),
                )
            )
        )
        .scalars()
        .all()
    )
    for invitation in pending:
        invitation.status = InvitationStatus.cancelled
    if pending:
        log.info("feedback_invites_superseded", count=len(pending))


async def _journey_modules(
    db: AsyncSession, event: EventFireRequest
) -> tuple[list[str], dict]:
    """Walk the episode behind an event and pick survey module tags.

    Returns ``(modules, context_extra)`` — the tags to freeze onto the
    invitation plus observational context for analytics (e.g. the actual
    wait minutes that pulled in the wait-time module). Unknown/absent
    episode data simply selects nothing; the core (untagged) questions
    always ship, so assembly can only ever *add* relevance.
    """
    modules: list[str] = []
    context_extra: dict = {}

    if event.admission_id is not None:
        from app.models.ipd import Admission, AdmissionType, Bed, BedAssignment, Ward, WardType

        admission = await db.get(Admission, event.admission_id)
        if admission is not None and admission.admission_type == AdmissionType.emergency:
            modules.append(MODULE_EMERGENCY)

        icu_stay = (
            await db.execute(
                select(BedAssignment.id)
                .join(Bed, BedAssignment.bed_id == Bed.id)
                .join(Ward, Bed.ward_id == Ward.id)
                .where(
                    BedAssignment.admission_id == event.admission_id,
                    Ward.ward_type == WardType.icu,
                )
                .limit(1)
            )
        ).scalar_one_or_none()
        if icu_stay is not None:
            modules.append(MODULE_ICU)

        from app.models.ot import OtBooking

        surgery = (
            await db.execute(
                select(OtBooking.id)
                .where(OtBooking.admission_id == event.admission_id)
                .limit(1)
            )
        ).scalar_one_or_none()
        if surgery is not None:
            modules.append(MODULE_OT)

    if event.appointment_id is not None:
        from app.models.appointment import Appointment

        appointment = await db.get(Appointment, event.appointment_id)
        if (
            appointment is not None
            and appointment.actual_start_time is not None
            and appointment.estimated_visit_time is not None
        ):
            wait_minutes = (
                appointment.actual_start_time - appointment.estimated_visit_time
            ).total_seconds() / 60.0
            if wait_minutes >= _WAIT_TIME_THRESHOLD_MINUTES:
                modules.append(MODULE_WAIT_TIME)
                # Observed wait recorded for analytics — the survey answer
                # gets its objective counterpart for free.
                context_extra["observed_wait_minutes"] = round(wait_minutes, 1)

    return modules, context_extra


def _presented_links(
    template: SurveyTemplate, invitation: FeedbackInvitation
) -> tuple[list[SurveyTemplateQuestion], list[SurveyTemplateQuestion]]:
    """Split a template's questions into (presented, drilldowns) for one
    invitation.

    - untagged questions → always presented (the core instrument);
    - ``drilldown``-tagged → returned separately (the wizard splices them
      in only after a low rating; never required);
    - other module tags → presented only when the invitation's frozen
      ``context.modules`` selected them.
    """
    selected = set((invitation.context or {}).get("modules") or [])
    presented: list[SurveyTemplateQuestion] = []
    drilldowns: list[SurveyTemplateQuestion] = []
    for link in template.questions:
        if link.module is None or link.module == "":
            presented.append(link)
        elif link.module == DRILLDOWN_MODULE:
            drilldowns.append(link)
        elif link.module in selected:
            presented.append(link)
    return presented, drilldowns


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
) -> tuple[FeedbackInvitation, SurveyTemplate, list[SurveyTemplateQuestion]]:
    """Return the invitation, its template, and the question links this
    respondent should see: the journey-assembled presented set plus any
    drill-down questions (module ``drilldown`` — the wizard holds those
    back until a low rating). Identity-free by design."""
    invitation = await _load_live_invitation(db, token)
    template = await get_template_detail(db, invitation.template_id)
    presented, drilldowns = _presented_links(template, invitation)
    links = sorted(presented + drilldowns, key=lambda link: link.sort_order)
    return invitation, template, links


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
    # Journey filter (Phase 2): answers may only reference questions this
    # invitation presented (core + selected modules + drill-downs), and
    # only presented core/module questions can be required — a question
    # from an unselected module was never shown, so it can't be demanded.
    presented, drilldowns = _presented_links(template, invitation)
    links_by_qid = {link.question_id: link for link in presented + drilldowns}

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
        for link in presented
        if link.is_required and link.question_id not in seen
    ]
    if missing_required:
        raise ValueError("Missing required answer(s): " + ", ".join(sorted(missing_required)))

    # Department attribution (the analytics hub dimension):
    #   * scorecard invitations freeze the provider department as subject;
    #   * pulse responses carry the respondent's own department as cohort
    #     (k-anonymised at aggregation — raw rows have no employee id);
    #   * patient responses attribute the treating doctor.
    department_id = None
    subject_dept = (invitation.context or {}).get("subject_department_id")
    if subject_dept:
        department_id = uuid.UUID(subject_dept)
    elif invitation.respondent_type == RespondentType.employee and invitation.employee_id:
        from app.models.employee import Employee

        employee = await db.get(Employee, invitation.employee_id)
        department_id = employee.department_id if employee else None

    now = datetime.now(timezone.utc)
    response = FeedbackResponse(
        invitation_id=invitation.id,
        template_id=invitation.template_id,
        language=language,
        submitted_at=now,
        consent_policy_version=consent_policy_version,
        consent_granted_at=now if consent_policy_version else None,
        department_id=department_id,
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


async def fire_discharge_completed(db: AsyncSession, admission_id: uuid.UUID) -> None:
    """Feed an IPD discharge-finalisation into the trigger engine — safely.

    Same contract as :func:`fire_appointment_completed`: called after the
    clinical path has done its work, never raises. The admission id is
    enough — the journey assembler re-walks the episode (emergency / ICU /
    OT modules) and the attending doctor rides along for attribution.
    """
    try:
        from app.models.ipd import Admission

        admission = await db.get(Admission, admission_id)
        if admission is None:
            return
        await handle_event(
            db,
            EventFireRequest(
                event_type=FeedbackEventType.discharge_completed,
                respondent_type=RespondentType.patient,
                patient_id=admission.patient_id,
                doctor_id=admission.attending_doctor_id,
                admission_id=admission.id,
            ),
        )
    except Exception as exc:  # noqa: BLE001 — never propagate into clinical flow
        log.warning("feedback_discharge_hook_failed", error=str(exc))


async def notify_recovery_resolved(db: AsyncSession, ticket) -> None:
    """"You said, we did" — tell the patient their feedback led to action.

    Called when a grievance transitions to ``resolved``. Only fires for
    tickets the detractor loop auto-created (identified by the recovery
    routing address) whose patient has a login (``Patient.user_id`` —
    dependents without one simply get no notification). Best-effort:
    failures are logged, never raised into the grievance flow.
    """
    try:
        if ticket.submitter_email != RECOVERY_ROUTING_EMAIL or ticket.patient_id is None:
            return
        from app.models.patient import Patient
        from app.services.notification_service import create_notification

        patient = await db.get(Patient, ticket.patient_id)
        if patient is None or patient.user_id is None:
            return
        await create_notification(
            user_id=patient.user_id,
            event_type="feedback_recovery_resolved",
            title_en="You said, we did",
            message_en=(
                "Thank you for your feedback — our team has reviewed and "
                "resolved the concern you raised."
            ),
            title_hi="आपने कहा, हमने किया",
            message_hi=(
                "आपके फ़ीडबैक के लिए धन्यवाद — हमारी टीम ने आपकी उठाई गई "
                "चिंता की समीक्षा कर उसे हल कर दिया है।"
            ),
            db=db,
            metadata={"ticket_id": str(ticket.id)},
        )
    except Exception as exc:  # noqa: BLE001 — never break grievance resolution
        log.warning("feedback_recovery_notify_failed", error=str(exc))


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
        # grievance queue, not answered by email. Also the marker the
        # "you said, we did" resolution hook keys on.
        submitter_email=RECOVERY_ROUTING_EMAIL,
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


# ── Phase 3: employee cycles (scorecards + pulse), ESS surface, recognition ───


def _issue_employee_invitation(
    template: SurveyTemplate,
    employee_id: uuid.UUID,
    *,
    now: datetime,
    trigger_rule_id: uuid.UUID | None = None,
    context: dict | None = None,
) -> FeedbackInvitation:
    """Build (not persist) one employee invitation with template timing."""
    return FeedbackInvitation(
        token=secrets.token_urlsafe(32),
        template_id=template.id,
        trigger_rule_id=trigger_rule_id,
        respondent_type=RespondentType.employee,
        employee_id=employee_id,
        context={**(context or {}), "modules": []},
        channel=FeedbackChannel.portal,
        issued_at=now,
        deliver_at=now,
        remind_at=now + timedelta(days=template.remind_after_days),
        expires_at=now + timedelta(days=template.expiry_days),
    )


async def run_cycle_sweep(db: AsyncSession) -> dict[str, int]:
    """Issue due employee cycles; returns counts for job logging.

    * **Scorecard edges** (``service_relationships``): every active edge
      whose ``last_run_at`` is older than ``cadence_days`` issues its
      template to the *consumer* department's active employees, freezing
      the *provider* department as the subject.
    * **Pulse rules** (``pulse_cycle`` trigger rules): every active rule
      whose ``last_fired_at`` is older than ``frequency_cap_days`` issues
      its template to ALL active employees (cohort = own department).

    Cycle-level gates (``last_run_at`` / ``last_fired_at``) make the sweep
    idempotent at any frequency; only published templates fire.
    """
    from app.models.employee import Employee
    from app.models.feedback import ServiceRelationship

    now = datetime.now(timezone.utc)
    scorecards = pulses = 0

    def _due(last: datetime | None, days: int) -> bool:
        if last is None:
            return True
        if last.tzinfo is None:  # SQLite naive-UTC round-trip
            last = last.replace(tzinfo=timezone.utc)
        return last + timedelta(days=days) <= now

    edges = (
        (
            await db.execute(
                select(ServiceRelationship).where(ServiceRelationship.is_active.is_(True))
            )
        )
        .scalars()
        .all()
    )
    for edge in edges:
        if not _due(edge.last_run_at, edge.cadence_days):
            continue
        template = await db.get(SurveyTemplate, edge.template_id)
        if template is None or template.status != SurveyTemplateStatus.published:
            continue
        raters = (
            (
                await db.execute(
                    select(Employee.id).where(
                        Employee.department_id == edge.consumer_department_id,
                        Employee.is_active.is_(True),
                    )
                )
            )
            .scalars()
            .all()
        )
        for employee_id in raters:
            db.add(
                _issue_employee_invitation(
                    template,
                    employee_id,
                    now=now,
                    context={
                        "subject_department_id": str(edge.provider_department_id),
                        "service_edge_id": str(edge.id),
                    },
                )
            )
            scorecards += 1
        edge.last_run_at = now

    pulse_rules = (
        (
            await db.execute(
                select(FeedbackTriggerRule).where(
                    FeedbackTriggerRule.event_type == FeedbackEventType.pulse_cycle,
                    FeedbackTriggerRule.is_active.is_(True),
                )
            )
        )
        .scalars()
        .all()
    )
    for rule in pulse_rules:
        if not _due(rule.last_fired_at, max(rule.frequency_cap_days, 1)):
            continue
        template = await db.get(SurveyTemplate, rule.template_id)
        if template is None or template.status != SurveyTemplateStatus.published:
            continue
        everyone = (
            (
                await db.execute(
                    select(Employee.id).where(Employee.is_active.is_(True))
                )
            )
            .scalars()
            .all()
        )
        for employee_id in everyone:
            db.add(
                _issue_employee_invitation(
                    template, employee_id, now=now, trigger_rule_id=rule.id
                )
            )
            pulses += 1
        rule.last_fired_at = now

    if scorecards or pulses:
        await db.commit()
        log.info("feedback_cycles_issued", scorecards=scorecards, pulses=pulses)
    return {"scorecards": scorecards, "pulses": pulses}


async def list_employee_invitations(
    db: AsyncSession, employee_id: uuid.UUID
) -> list[tuple[FeedbackInvitation, SurveyTemplate, int]]:
    """Pending surveys for the ESS "my surveys" card — same visibility
    rules as the patient portal list (live + deliverable + unexpired)."""
    from sqlalchemy import func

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
                FeedbackInvitation.employee_id == employee_id,
                FeedbackInvitation.status.in_(_LIVE_STATUSES),
            )
            .order_by(FeedbackInvitation.issued_at.desc())
        )
    ).all()

    visible: list[tuple[FeedbackInvitation, SurveyTemplate, int]] = []
    for invitation, template, qcount in rows:
        deliver_at = invitation.deliver_at
        expires_at = invitation.expires_at
        if deliver_at.tzinfo is None:
            deliver_at = deliver_at.replace(tzinfo=timezone.utc)
        if expires_at.tzinfo is None:
            expires_at = expires_at.replace(tzinfo=timezone.utc)
        if deliver_at <= now < expires_at:
            visible.append((invitation, template, int(qcount)))
    return visible


async def send_recognition(
    db: AsyncSession,
    from_employee_id: uuid.UUID,
    to_employee_id: uuid.UUID,
    message: str,
):
    """Create an identified peer high-five.

    Raises:
        ValueError: Self-recognition, or recipient not an active employee.
    """
    from app.models.employee import Employee
    from app.models.feedback import EmployeeRecognition

    if from_employee_id == to_employee_id:
        raise ValueError("You cannot send a high-five to yourself")
    recipient = await db.get(Employee, to_employee_id)
    if recipient is None or not recipient.is_active:
        raise ValueError("Recipient is not an active employee")

    recognition = EmployeeRecognition(
        from_employee_id=from_employee_id,
        to_employee_id=to_employee_id,
        message=message.strip(),
    )
    db.add(recognition)
    await db.commit()
    await db.refresh(recognition)
    log.info("feedback_recognition_sent", recognition_id=str(recognition.id))
    return recognition


async def list_recognitions(db: AsyncSession, *, limit: int = 30) -> list[dict]:
    """Org-wide recognition feed (newest first) with display names —
    identified by design; only names + messages, no other employee data."""
    from app.models.employee import Employee
    from app.models.feedback import EmployeeRecognition

    sender = Employee.__table__.alias("sender")
    recipient = Employee.__table__.alias("recipient")
    rows = (
        await db.execute(
            select(
                EmployeeRecognition,
                sender.c.full_name,
                recipient.c.full_name,
            )
            .join(sender, EmployeeRecognition.from_employee_id == sender.c.id)
            .join(recipient, EmployeeRecognition.to_employee_id == recipient.c.id)
            .order_by(EmployeeRecognition.created_at.desc())
            .limit(limit)
        )
    ).all()
    return [
        {
            "id": recognition.id,
            "from_name": from_name,
            "to_name": to_name,
            "message": recognition.message,
            "created_at": recognition.created_at,
        }
        for recognition, from_name, to_name in rows
    ]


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


# ── Phase 4: doctor ops-flags + monthly digest ────────────────────────────────

OPS_FLAG_CATEGORIES = (
    "lab_tat",
    "pharmacy_availability",
    "ot_readiness",
    "nursing_support",
    "equipment",
    "it_systems",
    "patient_safety",
)

# Routing address for urgent ops-flag work items in the grievance queue.
OPS_FLAG_ROUTING_EMAIL = "ops-flags@regencyhealthcare.in"


async def create_ops_flag(
    db: AsyncSession,
    *,
    doctor_id: uuid.UUID,
    category: str,
    severity: str = "routine",
    department_id: uuid.UUID | None = None,
    rating: float | None = None,
    note: str | None = None,
) -> dict:
    """Record a doctor's facility-support flag as a feedback signal.

    The signal lands on the department hub (``subject_type=department``
    when a department is named, else ``facility``) so a cardiologist's
    lab-TAT flag sits next to the nurses' scorecard of the same lab.
    ``urgent`` severity — and always ``patient_safety`` — additionally
    opens an immediate work item in the grievance queue, bypassing
    analytics (design §2.3).

    Raises:
        ValueError: Unknown category/severity or out-of-range rating.
    """
    from app.models.feedback import FeedbackSignal, FeedbackSignalSource

    if category not in OPS_FLAG_CATEGORIES:
        raise ValueError(f"Unknown category '{category}'")
    if severity not in ("routine", "urgent"):
        raise ValueError("Severity must be routine or urgent")
    if rating is not None and not (1 <= rating <= 5):
        raise ValueError("Rating must be between 1 and 5")

    now = datetime.now(timezone.utc)
    signal = FeedbackSignal(
        source=FeedbackSignalSource.ops_flag,
        subject_type="department" if department_id else "facility",
        subject_id=department_id,
        metric=category,
        score=rating,
        themes={"note": (note or "").strip()[:500], "severity": severity},
        occurred_at=now,
    )
    db.add(signal)

    ticket_id: uuid.UUID | None = None
    if severity == "urgent" or category == "patient_safety":
        from app.models.grievance_ticket import GrievanceStatus, GrievanceTicket

        ticket = GrievanceTicket(
            submitter_name="Doctor ops flag",
            submitter_email=OPS_FLAG_ROUTING_EMAIL,
            subject=f"Ops flag ({severity}): {category}",
            description=(note or "No details provided")[:2000],
            status=GrievanceStatus.open,
        )
        db.add(ticket)
        await db.flush()
        ticket_id = ticket.id

    await db.commit()
    await db.refresh(signal)
    # UUIDs only — the flag itself may describe patient-adjacent events.
    log.info(
        "feedback_ops_flag",
        signal_id=str(signal.id),
        category=category,
        severity=severity,
    )
    return {"signal_id": signal.id, "ticket_id": ticket_id}


async def doctor_digest(db: AsyncSession, doctor_id: uuid.UUID, *, days: int = 30) -> dict:
    """The doctor's monthly patient-feedback digest.

    Aggregates only — NPS, per-domain likert averages, response count —
    plus the specialty median NPS for fair context and a case-mix caveat
    flag. Detractor verbatims are deliberately absent: those route to the
    medical director's recovery queue first (design §2.3).
    """
    from app.models.doctor import Doctor

    since = datetime.now(timezone.utc) - timedelta(days=days)

    async def _nps_scores(for_doctor_ids: list[uuid.UUID]) -> list[float]:
        rows = (
            await db.execute(
                select(FeedbackAnswer.score)
                .join(FeedbackResponse, FeedbackAnswer.response_id == FeedbackResponse.id)
                .join(FeedbackQuestion, FeedbackAnswer.question_id == FeedbackQuestion.id)
                .where(
                    FeedbackResponse.doctor_id.in_(for_doctor_ids),
                    FeedbackResponse.submitted_at >= since,
                    FeedbackQuestion.scale_type == FeedbackScaleType.nps,
                    FeedbackAnswer.score.is_not(None),
                )
            )
        ).scalars()
        return [float(s) for s in rows]

    def _nps(scores: list[float]) -> int | None:
        if not scores:
            return None
        promoters = sum(1 for s in scores if s >= 9)
        detractors = sum(1 for s in scores if s <= 6)
        return round(100 * (promoters - detractors) / len(scores))

    my_nps_scores = await _nps_scores([doctor_id])

    domain_rows = (
        await db.execute(
            select(FeedbackQuestion.domain, FeedbackAnswer.score)
            .join(FeedbackResponse, FeedbackAnswer.response_id == FeedbackResponse.id)
            .join(FeedbackQuestion, FeedbackAnswer.question_id == FeedbackQuestion.id)
            .where(
                FeedbackResponse.doctor_id == doctor_id,
                FeedbackResponse.submitted_at >= since,
                FeedbackQuestion.scale_type == FeedbackScaleType.likert5,
                FeedbackAnswer.score.is_not(None),
            )
        )
    ).all()
    by_domain: dict[str, list[float]] = {}
    for domain, score in domain_rows:
        by_domain.setdefault(domain or "general", []).append(float(score))

    response_count = (
        await db.execute(
            select(FeedbackResponse.id).where(
                FeedbackResponse.doctor_id == doctor_id,
                FeedbackResponse.submitted_at >= since,
            )
        )
    ).scalars().all()

    # Specialty context: median-ish comparison via the peer pool's NPS.
    specialty_nps = None
    doctor = await db.get(Doctor, doctor_id)
    if doctor is not None:
        peers = (
            await db.execute(
                select(Doctor.id).where(
                    Doctor.specialty_id == doctor.specialty_id, Doctor.id != doctor_id
                )
            )
        ).scalars().all()
        if peers:
            specialty_nps = _nps(await _nps_scores(list(peers)))

    return {
        "days": days,
        "response_count": len(response_count),
        "nps": _nps(my_nps_scores),
        "specialty_nps": specialty_nps,
        "domains": [
            {"domain": domain, "avg_score": round(sum(scores) / len(scores), 2), "n": len(scores)}
            for domain, scores in sorted(by_domain.items())
        ],
        # Always true — surgeons with complex case mixes must not be
        # naively ranked; the UI renders this prominently.
        "case_mix_caveat": True,
    }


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
