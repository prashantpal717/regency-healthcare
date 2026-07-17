"""Feedback ecosystem endpoints (Phase 0 — foundation).

Admin survey-builder surface (``get_current_admin``-gated):
- ``GET/POST  /api/feedback/admin/questions``          — question bank
- ``PATCH     /api/feedback/admin/questions/{id}``
- ``GET/POST  /api/feedback/admin/templates``          — survey templates
- ``GET       /api/feedback/admin/templates/{id}``
- ``POST      /api/feedback/admin/templates/{id}/questions``
- ``POST      /api/feedback/admin/templates/{id}/publish``  — i18n-parity gate
- ``GET/POST  /api/feedback/admin/trigger-rules``      — event → survey wiring
- ``PATCH     /api/feedback/admin/trigger-rules/{id}``
- ``POST      /api/feedback/admin/events``             — manual event fire (demo)
- ``GET       /api/feedback/admin/invitations``        — recent invitations

Public tokenised survey flow (**no login** — the unguessable single-use
token is the capability, so links can travel over WhatsApp without PHI):
- ``GET   /api/feedback/invitations/{token}``            — render payload
- ``POST  /api/feedback/invitations/{token}/responses``  — submit

Error mapping (thin-router contract): ``LookupError`` → 404;
``ValueError`` → 410 Gone on the token endpoints (dead/expired/duplicate
submission), 422 elsewhere (builder validation, publish-gate messages).

Compliance: data category is patient-experience feedback; patient
submissions are consent-gated in the service (policy version required,
timestamp stamped server-side). Mutations are audited by
``AuditMiddleware`` automatically.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import get_active_patient_id, get_current_admin
from app.schemas.feedback import (
    EventFireRequest,
    InvitationResponse,
    PortalInvitationItem,
    QuestionCreate,
    QuestionResponse,
    QuestionUpdate,
    ResponseSubmitRequest,
    ResponseSubmitResult,
    SurveyPublicResponse,
    SurveyQuestionPublic,
    TemplateCreate,
    TemplateDetailResponse,
    TemplateQuestionAttach,
    TemplateQuestionResponse,
    TemplateResponse,
    TriggerRuleCreate,
    TriggerRuleResponse,
    TriggerRuleUpdate,
)
from app.services import feedback_admin_service, feedback_service

admin_router = APIRouter(prefix="/api/feedback/admin", tags=["feedback-admin"])
public_router = APIRouter(prefix="/api/feedback", tags=["feedback"])


def _template_detail_payload(template) -> TemplateDetailResponse:
    """Assemble the detail schema (relationships are noload by default)."""
    return TemplateDetailResponse(
        id=template.id,
        code=template.code,
        version=template.version,
        name_en=template.name_en,
        name_hi=template.name_hi,
        instrument_type=template.instrument_type,
        status=template.status,
        published_at=template.published_at,
        expiry_days=template.expiry_days,
        remind_after_days=template.remind_after_days,
        question_count=len(template.questions),
        questions=[
            TemplateQuestionResponse(
                id=link.id,
                question_id=link.question_id,
                sort_order=link.sort_order,
                module=link.module,
                is_required=link.is_required,
                question=QuestionResponse.model_validate(link.question),
            )
            for link in template.questions
        ],
    )


# ── Admin: question bank ──────────────────────────────────────────────────────


@admin_router.get("/questions", response_model=list[QuestionResponse])
async def list_questions(
    db: AsyncSession = Depends(get_db),
    _admin=Depends(get_current_admin),
) -> list[QuestionResponse]:
    rows = await feedback_admin_service.list_questions(db)
    return [QuestionResponse.model_validate(r) for r in rows]


@admin_router.post(
    "/questions", response_model=QuestionResponse, status_code=status.HTTP_201_CREATED
)
async def create_question(
    body: QuestionCreate,
    db: AsyncSession = Depends(get_db),
    _admin=Depends(get_current_admin),
) -> QuestionResponse:
    """Create a bank item; a repeated code auto-bumps the version."""
    question = await feedback_admin_service.create_question(db, body)
    return QuestionResponse.model_validate(question)


@admin_router.patch("/questions/{question_id}", response_model=QuestionResponse)
async def update_question(
    question_id: UUID,
    body: QuestionUpdate,
    db: AsyncSession = Depends(get_db),
    _admin=Depends(get_current_admin),
) -> QuestionResponse:
    """Patch texts/domain/active flag. Text edits are refused (422) while
    the question sits on a published template — version instead."""
    try:
        question = await feedback_admin_service.update_question(db, question_id, body)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    return QuestionResponse.model_validate(question)


# ── Admin: templates ──────────────────────────────────────────────────────────


@admin_router.get("/templates", response_model=list[TemplateResponse])
async def list_templates(
    db: AsyncSession = Depends(get_db),
    _admin=Depends(get_current_admin),
) -> list[TemplateResponse]:
    rows = await feedback_admin_service.list_templates(db)
    return [
        TemplateResponse.model_validate(t).model_copy(update={"question_count": count})
        for t, count in rows
    ]


@admin_router.post(
    "/templates", response_model=TemplateResponse, status_code=status.HTTP_201_CREATED
)
async def create_template(
    body: TemplateCreate,
    db: AsyncSession = Depends(get_db),
    _admin=Depends(get_current_admin),
) -> TemplateResponse:
    template = await feedback_admin_service.create_template(db, body)
    return TemplateResponse.model_validate(template).model_copy(update={"question_count": 0})


@admin_router.get("/templates/{template_id}", response_model=TemplateDetailResponse)
async def get_template(
    template_id: UUID,
    db: AsyncSession = Depends(get_db),
    _admin=Depends(get_current_admin),
) -> TemplateDetailResponse:
    try:
        template = await feedback_admin_service.get_template_detail(db, template_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return _template_detail_payload(template)


@admin_router.post(
    "/templates/{template_id}/questions",
    response_model=TemplateQuestionResponse,
    status_code=status.HTTP_201_CREATED,
)
async def attach_question(
    template_id: UUID,
    body: TemplateQuestionAttach,
    db: AsyncSession = Depends(get_db),
    _admin=Depends(get_current_admin),
) -> TemplateQuestionResponse:
    try:
        link = await feedback_admin_service.attach_question(db, template_id, body)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    return TemplateQuestionResponse.model_validate(link)


@admin_router.post("/templates/{template_id}/publish", response_model=TemplateDetailResponse)
async def publish_template(
    template_id: UUID,
    db: AsyncSession = Depends(get_db),
    _admin=Depends(get_current_admin),
) -> TemplateDetailResponse:
    """Publish a draft template.

    The i18n-parity gate rejects (422, human-readable message naming the
    offending question codes) when any en/hi string is missing — the
    builder UI surfaces the message verbatim.
    """
    try:
        await feedback_admin_service.publish_template(db, template_id)
        template = await feedback_admin_service.get_template_detail(db, template_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    return _template_detail_payload(template)


# ── Admin: trigger rules ──────────────────────────────────────────────────────


@admin_router.get("/trigger-rules", response_model=list[TriggerRuleResponse])
async def list_trigger_rules(
    db: AsyncSession = Depends(get_db),
    _admin=Depends(get_current_admin),
) -> list[TriggerRuleResponse]:
    rows = await feedback_admin_service.list_trigger_rules(db)
    return [TriggerRuleResponse.model_validate(r) for r in rows]


@admin_router.post(
    "/trigger-rules", response_model=TriggerRuleResponse, status_code=status.HTTP_201_CREATED
)
async def create_trigger_rule(
    body: TriggerRuleCreate,
    db: AsyncSession = Depends(get_db),
    _admin=Depends(get_current_admin),
) -> TriggerRuleResponse:
    try:
        rule = await feedback_admin_service.create_trigger_rule(db, body)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    return TriggerRuleResponse.model_validate(rule)


@admin_router.patch("/trigger-rules/{rule_id}", response_model=TriggerRuleResponse)
async def update_trigger_rule(
    rule_id: UUID,
    body: TriggerRuleUpdate,
    db: AsyncSession = Depends(get_db),
    _admin=Depends(get_current_admin),
) -> TriggerRuleResponse:
    try:
        rule = await feedback_admin_service.update_trigger_rule(db, rule_id, body)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return TriggerRuleResponse.model_validate(rule)


# ── Admin: manual event fire + invitation visibility ──────────────────────────


@admin_router.post(
    "/events", response_model=list[InvitationResponse], status_code=status.HTTP_201_CREATED
)
async def fire_event(
    body: EventFireRequest,
    db: AsyncSession = Depends(get_db),
    _admin=Depends(get_current_admin),
) -> list[InvitationResponse]:
    """Inject a domain event into the trigger engine (demo/testing).

    Returns the invitations created — an empty list is a valid outcome
    (every rule skipped by the frequency cap or context dedupe).
    """
    try:
        invitations = await feedback_service.handle_event(db, body)
    except ValueError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    return [InvitationResponse.model_validate(i) for i in invitations]


@admin_router.get("/invitations", response_model=list[InvitationResponse])
async def list_invitations(
    db: AsyncSession = Depends(get_db),
    _admin=Depends(get_current_admin),
) -> list[InvitationResponse]:
    rows = await feedback_service.list_recent_invitations(db)
    return [InvitationResponse.model_validate(r) for r in rows]


# ── Patient portal: pending surveys card ──────────────────────────────────────


@public_router.get("/portal/invitations", response_model=list[PortalInvitationItem])
async def list_portal_invitations(
    db: AsyncSession = Depends(get_db),
    patient_id=Depends(get_active_patient_id),
) -> list[PortalInvitationItem]:
    """Pending surveys for the signed-in patient's feedback card.

    Auth: patient JWT. **Respects** the caregiver ``X-Acting-For`` header —
    a caregiver sees (and may answer) the dependent's pending surveys; the
    submission itself still travels through the token endpoints.

    Data category: patient-experience feedback (read-only list; no
    clinical data). Consent-gated at submission, not here.
    """
    rows = await feedback_service.list_portal_invitations(db, patient_id)
    return [
        PortalInvitationItem(
            token=invitation.token,
            template_name_en=template.name_en,
            template_name_hi=template.name_hi,
            instrument_type=template.instrument_type,
            question_count=qcount,
            status=invitation.status,
            issued_at=invitation.issued_at,
            expires_at=invitation.expires_at,
        )
        for invitation, template, qcount in rows
    ]


# ── Public: tokenised survey flow ─────────────────────────────────────────────


@public_router.get("/invitations/{token}", response_model=SurveyPublicResponse)
async def get_survey(
    token: str,
    db: AsyncSession = Depends(get_db),
) -> SurveyPublicResponse:
    """Render payload for a survey link.

    Auth: the token itself (unguessable, single-use). Deliberately
    identity-free — no respondent PII in the payload.

    Raises:
        HTTP 404: Unknown token.
        HTTP 410: Invitation completed, cancelled, or expired.
    """
    try:
        invitation, template, links = await feedback_service.get_survey_by_token(db, token)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_410_GONE, str(exc)) from exc

    return SurveyPublicResponse(
        token=invitation.token,
        template_name_en=template.name_en,
        template_name_hi=template.name_hi,
        instrument_type=template.instrument_type,
        status=invitation.status,
        expires_at=invitation.expires_at,
        # `links` is already journey-filtered (core + selected modules) and
        # includes drill-down questions flagged by their module tag.
        questions=[
            SurveyQuestionPublic(
                question_id=link.question_id,
                text_en=link.question.text_en,
                text_hi=link.question.text_hi,
                scale_type=link.question.scale_type,
                is_required=link.is_required,
                sort_order=link.sort_order,
                module=link.module,
            )
            for link in links
        ],
    )


@public_router.post(
    "/invitations/{token}/responses",
    response_model=ResponseSubmitResult,
    status_code=status.HTTP_201_CREATED,
)
async def submit_survey(
    token: str,
    body: ResponseSubmitRequest,
    db: AsyncSession = Depends(get_db),
) -> ResponseSubmitResult:
    """Submit answers for a live invitation (single-use — completes it).

    DPDP: patient respondents must send ``consent_policy_version``; the
    grant timestamp is stamped server-side. Missing consent → 422.

    Raises:
        HTTP 404: Unknown token.
        HTTP 410: Invitation no longer answerable.
        HTTP 422: Validation failure (bad answers / missing consent).
    """
    try:
        response = await feedback_service.submit_response(
            db,
            token,
            body.answers,
            language=body.language,
            consent_policy_version=body.consent_policy_version,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        message = str(exc)
        # Dead-invitation states are 410 (link is gone); everything else is
        # a fixable validation error → 422.
        dead = message.startswith("Invitation is")
        raise HTTPException(
            status.HTTP_410_GONE if dead else status.HTTP_422_UNPROCESSABLE_ENTITY,
            message,
        ) from exc
    return ResponseSubmitResult(response_id=response.id, submitted_at=response.submitted_at)
