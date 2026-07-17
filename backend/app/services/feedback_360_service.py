"""360° review service — slates, collection, thresholds, HITL synthesis.

Phase 4 of the feedback ecosystem. Extends the HR appraisal machinery
with a Lattice-style 360 component:

* **Slate lifecycle** — HR/manager creates a slate for a subject employee
  (``three_sixty`` template), nominates raters, then approves. Approval
  auto-adds cross-department raters from the Phase 3 service graph (one
  representative per department the subject's department serves) and
  issues token invitations to every rater with the subject + relation
  frozen in context.
* **Anonymity floors** — the subject's own view aggregates numeric scores
  per relation and suppresses peer/cross-department below n≥3 and upward
  below n≥5 (Culture Amp rule); raw verbatims are NEVER shown to the
  subject.
* **HITL synthesis (root rule #2)** — an AI-drafted narrative over the
  slate's verbatims is stored ``pending`` and becomes subject-visible
  only after a human explicitly accepts it. Uses ``get_llm_client()``
  (DemoClient offline) — assistive only, never auto-saved as final.

Vendor-agnostic error contract: ``LookupError`` / ``ValueError``.
"""

from __future__ import annotations

import secrets
import uuid
from datetime import datetime, timedelta, timezone

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.feedback import (
    FeedbackAnswer,
    FeedbackChannel,
    FeedbackInvitation,
    FeedbackQuestion,
    FeedbackResponse,
    FeedbackScaleType,
    InvitationStatus,
    RaterRelation,
    RespondentType,
    ReviewSlate,
    ReviewSlateRater,
    ReviewSlateStatus,
    ServiceRelationship,
    SurveyInstrumentType,
    SurveyTemplate,
    SurveyTemplateStatus,
)

log = structlog.get_logger()

# Anonymity floors per relation (design §2.2): identified relations
# (self, manager) surface at n≥1; anonymous relations need a crowd.
_RELATION_K: dict[RaterRelation, int] = {
    RaterRelation.self_review: 1,
    RaterRelation.manager: 1,
    RaterRelation.peer: 3,
    RaterRelation.cross_department: 3,
    RaterRelation.upward: 5,
}


async def create_slate(
    db: AsyncSession,
    *,
    subject_employee_id: uuid.UUID,
    template_id: uuid.UUID,
    cycle_id: uuid.UUID | None = None,
    created_by: uuid.UUID | None = None,
) -> ReviewSlate:
    """Create a draft slate for a subject.

    Raises:
        LookupError: Unknown subject employee / template / cycle.
        ValueError: Template not a published ``three_sixty`` instrument,
            or the subject already has an open slate.
    """
    from app.models.employee import Employee

    subject = await db.get(Employee, subject_employee_id)
    if subject is None or not subject.is_active:
        raise LookupError("Subject employee not found or inactive")
    template = await db.get(SurveyTemplate, template_id)
    if template is None:
        raise LookupError("Template not found")
    if template.status != SurveyTemplateStatus.published:
        raise ValueError("360 slates require a published template")
    if template.instrument_type != SurveyInstrumentType.three_sixty:
        raise ValueError("360 slates require a three_sixty-instrument template")
    if cycle_id is not None:
        from app.models.performance import AppraisalCycle

        if await db.get(AppraisalCycle, cycle_id) is None:
            raise LookupError("Appraisal cycle not found")

    open_slate = (
        await db.execute(
            select(ReviewSlate.id).where(
                ReviewSlate.subject_employee_id == subject_employee_id,
                ReviewSlate.status != ReviewSlateStatus.closed,
            )
        )
    ).scalar_one_or_none()
    if open_slate is not None:
        raise ValueError("Subject already has an open 360 slate")

    slate = ReviewSlate(
        cycle_id=cycle_id,
        subject_employee_id=subject_employee_id,
        template_id=template_id,
        created_by=created_by,
    )
    db.add(slate)
    await db.commit()
    await db.refresh(slate)
    return slate


async def add_rater(
    db: AsyncSession,
    slate_id: uuid.UUID,
    *,
    rater_employee_id: uuid.UUID,
    relation: RaterRelation,
) -> ReviewSlateRater:
    """Nominate a rater onto a draft slate.

    Raises:
        LookupError: Unknown slate / rater.
        ValueError: Slate not draft, duplicate rater, or a non-self
            relation pointing at the subject.
    """
    from app.models.employee import Employee

    slate = await db.get(ReviewSlate, slate_id)
    if slate is None:
        raise LookupError("Slate not found")
    if slate.status != ReviewSlateStatus.draft:
        raise ValueError("Raters can only be nominated while the slate is draft")
    rater = await db.get(Employee, rater_employee_id)
    if rater is None or not rater.is_active:
        raise LookupError("Rater employee not found or inactive")
    if rater_employee_id == slate.subject_employee_id and relation != RaterRelation.self_review:
        raise ValueError("The subject can only appear on their own slate as the self relation")
    if rater_employee_id != slate.subject_employee_id and relation == RaterRelation.self_review:
        raise ValueError("The self relation must be the subject")

    existing = (
        await db.execute(
            select(ReviewSlateRater).where(
                ReviewSlateRater.slate_id == slate_id,
                ReviewSlateRater.rater_employee_id == rater_employee_id,
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise ValueError("This employee is already on the slate")

    row = ReviewSlateRater(
        slate_id=slate_id, rater_employee_id=rater_employee_id, relation=relation
    )
    db.add(row)
    await db.commit()
    await db.refresh(row)
    return row


async def approve_slate(db: AsyncSession, slate_id: uuid.UUID) -> ReviewSlate:
    """Lock the slate and open collection.

    1. Auto-adds cross-department raters from the service graph: one
       representative (lowest employee_code — deterministic) per active
       consumer department of the subject's department.
    2. Issues a token invitation to every rater with the subject,
       relation, and slate frozen in context — anonymity floors are
       applied per relation at aggregation, not collection.

    Raises:
        LookupError: Unknown slate.
        ValueError: Slate not draft, or it has no nominated raters.
    """
    from app.models.employee import Employee

    slate = (
        await db.execute(
            select(ReviewSlate)
            .where(ReviewSlate.id == slate_id)
            .options(selectinload(ReviewSlate.raters))
        )
    ).scalar_one_or_none()
    if slate is None:
        raise LookupError("Slate not found")
    if slate.status != ReviewSlateStatus.draft:
        raise ValueError("Only draft slates can be approved")
    if not slate.raters:
        raise ValueError("Nominate at least one rater before approving")

    subject = await db.get(Employee, slate.subject_employee_id)
    template = await db.get(SurveyTemplate, slate.template_id)
    on_slate = {r.rater_employee_id for r in slate.raters}

    # Auto-add graph raters: the departments the subject's department
    # serves get a voice (the HR-employee example in the design brief).
    if subject is not None and subject.department_id is not None:
        edges = (
            (
                await db.execute(
                    select(ServiceRelationship).where(
                        ServiceRelationship.provider_department_id == subject.department_id,
                        ServiceRelationship.is_active.is_(True),
                    )
                )
            )
            .scalars()
            .all()
        )
        for edge in edges:
            representative = (
                await db.execute(
                    select(Employee)
                    .where(
                        Employee.department_id == edge.consumer_department_id,
                        Employee.is_active.is_(True),
                        Employee.id.not_in(on_slate | {slate.subject_employee_id}),
                    )
                    .order_by(Employee.employee_code)
                    .limit(1)
                )
            ).scalar_one_or_none()
            if representative is not None:
                rater = ReviewSlateRater(
                    slate_id=slate.id,
                    rater_employee_id=representative.id,
                    relation=RaterRelation.cross_department,
                )
                db.add(rater)
                slate.raters.append(rater)
                on_slate.add(representative.id)

    now = datetime.now(timezone.utc)
    for rater in slate.raters:
        invitation = FeedbackInvitation(
            token=secrets.token_urlsafe(32),
            template_id=slate.template_id,
            respondent_type=RespondentType.employee,
            employee_id=rater.rater_employee_id,
            context={
                "modules": [],
                "slate_id": str(slate.id),
                "subject_employee_id": str(slate.subject_employee_id),
                "relation": rater.relation.value,
            },
            channel=FeedbackChannel.portal,
            issued_at=now,
            deliver_at=now,
            remind_at=now + timedelta(days=template.remind_after_days),
            expires_at=now + timedelta(days=template.expiry_days),
        )
        db.add(invitation)
        await db.flush()
        rater.invitation_id = invitation.id

    slate.status = ReviewSlateStatus.approved
    await db.commit()
    await db.refresh(slate)
    log.info("feedback_360_slate_approved", slate_id=str(slate.id), raters=len(slate.raters))
    return slate


async def get_slate_detail(db: AsyncSession, slate_id: uuid.UUID) -> dict:
    """Admin/manager view: slate + per-rater collection progress."""
    from app.models.employee import Employee

    slate = (
        await db.execute(
            select(ReviewSlate)
            .where(ReviewSlate.id == slate_id)
            .options(selectinload(ReviewSlate.raters))
        )
    ).scalar_one_or_none()
    if slate is None:
        raise LookupError("Slate not found")

    raters = []
    for rater in slate.raters:
        employee = await db.get(Employee, rater.rater_employee_id)
        invitation_status = None
        if rater.invitation_id is not None:
            invitation = await db.get(FeedbackInvitation, rater.invitation_id)
            invitation_status = invitation.status.value if invitation else None
        raters.append(
            {
                "id": rater.id,
                "rater_employee_id": rater.rater_employee_id,
                "rater_name": employee.full_name if employee else "—",
                "relation": rater.relation.value,
                "invitation_status": invitation_status,
            }
        )
    return {
        "id": slate.id,
        "cycle_id": slate.cycle_id,
        "subject_employee_id": slate.subject_employee_id,
        "template_id": slate.template_id,
        "status": slate.status.value,
        "synthesis_status": slate.synthesis_status,
        "synthesis_draft": slate.synthesis_draft,
        "raters": raters,
    }


async def _slate_responses(
    db: AsyncSession, slate: ReviewSlate
) -> list[tuple[RaterRelation, FeedbackResponse, list[tuple[FeedbackQuestion, FeedbackAnswer]]]]:
    """Collected responses for a slate, tagged with the rater relation."""
    collected = []
    for rater in slate.raters:
        if rater.invitation_id is None:
            continue
        response = (
            await db.execute(
                select(FeedbackResponse).where(
                    FeedbackResponse.invitation_id == rater.invitation_id
                )
            )
        ).scalar_one_or_none()
        if response is None:
            continue
        answers = (
            await db.execute(
                select(FeedbackQuestion, FeedbackAnswer)
                .join(FeedbackAnswer, FeedbackAnswer.question_id == FeedbackQuestion.id)
                .where(FeedbackAnswer.response_id == response.id)
            )
        ).all()
        collected.append((rater.relation, response, list(answers)))
    return collected


async def subject_summary(db: AsyncSession, employee_id: uuid.UUID) -> list[dict]:
    """The subject's own 360 view — thresholds enforced in the query layer.

    Per slate: numeric averages per relation (suppressed below the
    relation's anonymity floor) and the synthesis narrative ONLY when a
    human accepted it. Raw verbatims are never included.
    """
    slates = (
        (
            await db.execute(
                select(ReviewSlate)
                .where(
                    ReviewSlate.subject_employee_id == employee_id,
                    ReviewSlate.status != ReviewSlateStatus.draft,
                )
                .options(selectinload(ReviewSlate.raters))
                .order_by(ReviewSlate.created_at.desc())
            )
        )
        .scalars()
        .all()
    )

    result = []
    for slate in slates:
        collected = await _slate_responses(db, slate)
        by_relation: dict[RaterRelation, list[float]] = {}
        for relation, _response, answers in collected:
            for question, answer in answers:
                if question.scale_type == FeedbackScaleType.likert5 and answer.score is not None:
                    by_relation.setdefault(relation, []).append(answer.score)

        relations = []
        for relation, floor in _RELATION_K.items():
            scores = by_relation.get(relation, [])
            responders = sum(1 for rel, _r, _a in collected if rel == relation)
            suppressed = responders < floor
            relations.append(
                {
                    "relation": relation.value,
                    "responses": responders,
                    "suppressed": suppressed,
                    "avg_score": (
                        round(sum(scores) / len(scores), 2)
                        if scores and not suppressed
                        else None
                    ),
                }
            )
        result.append(
            {
                "slate_id": slate.id,
                "status": slate.status.value,
                "relations": relations,
                # HITL gate: pending/rejected drafts are invisible here.
                "synthesis": (
                    slate.synthesis_draft
                    if slate.synthesis_status == "accepted"
                    else None
                ),
            }
        )
    return result


# ── HITL synthesis ────────────────────────────────────────────────────────────

_SYNTHESIS_SYSTEM = (
    "You are an HR assistant summarising anonymous 360-degree feedback for a "
    "hospital employee. Write a short, constructive, theme-based summary "
    "(strengths, growth areas) in neutral language. Never name or identify "
    "any rater, never quote verbatims directly, and never invent themes not "
    "present in the input."
)


async def draft_synthesis(db: AsyncSession, slate_id: uuid.UUID) -> ReviewSlate:
    """AI-draft a synthesis of the slate's verbatims → ``pending``.

    Never auto-visible: the draft sits pending until a human accepts it
    (root rule #2). Uses the pluggable LLM client (DemoClient offline).

    Raises:
        LookupError: Unknown slate.
        ValueError: Slate still draft, or no verbatim/text material yet.
    """
    from app.ai import get_llm_client

    slate = (
        await db.execute(
            select(ReviewSlate)
            .where(ReviewSlate.id == slate_id)
            .options(selectinload(ReviewSlate.raters))
        )
    ).scalar_one_or_none()
    if slate is None:
        raise LookupError("Slate not found")
    if slate.status == ReviewSlateStatus.draft:
        raise ValueError("Approve the slate and collect responses before synthesising")

    collected = await _slate_responses(db, slate)
    material: list[str] = []
    for relation, _response, answers in collected:
        for question, answer in answers:
            if answer.value_text:
                material.append(f"[{relation.value}] {question.code}: {answer.value_text}")
            elif answer.score is not None:
                material.append(f"[{relation.value}] {question.code}: {answer.score:g}/5")
    if not material:
        raise ValueError("No collected responses to synthesise yet")

    client = get_llm_client()
    draft = await client.complete(
        system=_SYNTHESIS_SYSTEM,
        messages=[{"role": "user", "content": "\n".join(material[:200])}],
        max_tokens=400,
        intent="feedback_360_synthesis",
    )

    slate.synthesis_draft = draft
    slate.synthesis_status = "pending"
    await db.commit()
    await db.refresh(slate)
    return slate


async def decide_synthesis(db: AsyncSession, slate_id: uuid.UUID, *, accept: bool) -> ReviewSlate:
    """Human accept/reject of the pending synthesis (the HITL gate).

    Raises:
        LookupError: Unknown slate.
        ValueError: No pending draft to decide on.
    """
    slate = await db.get(ReviewSlate, slate_id)
    if slate is None:
        raise LookupError("Slate not found")
    if slate.synthesis_status != "pending":
        raise ValueError("No pending synthesis draft to decide on")
    slate.synthesis_status = "accepted" if accept else "rejected"
    if not accept:
        slate.synthesis_draft = None
    await db.commit()
    await db.refresh(slate)
    log.info(
        "feedback_360_synthesis_decided",
        slate_id=str(slate.id),
        accepted=accept,
    )
    return slate


async def list_slates(db: AsyncSession) -> list[dict]:
    """Admin list view with subject names + rater/response counts."""
    from app.models.employee import Employee

    slates = (
        (
            await db.execute(
                select(ReviewSlate)
                .options(selectinload(ReviewSlate.raters))
                .order_by(ReviewSlate.created_at.desc())
            )
        )
        .scalars()
        .all()
    )
    result = []
    for slate in slates:
        subject = await db.get(Employee, slate.subject_employee_id)
        completed = 0
        for rater in slate.raters:
            if rater.invitation_id is None:
                continue
            invitation = await db.get(FeedbackInvitation, rater.invitation_id)
            if invitation and invitation.status == InvitationStatus.completed:
                completed += 1
        result.append(
            {
                "id": slate.id,
                "subject_name": subject.full_name if subject else "—",
                "status": slate.status.value,
                "synthesis_status": slate.synthesis_status,
                "rater_count": len(slate.raters),
                "completed_count": completed,
            }
        )
    return result
