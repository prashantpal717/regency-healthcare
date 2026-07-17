"""Pydantic schemas for the feedback ecosystem (Phase 0).

Request/response shapes for the admin survey-builder surface
(``/api/feedback/admin/*``) and the public tokenised survey endpoints
(``/api/feedback/invitations/{token}``). Enum values are re-used from
``app.models.feedback`` so the API contract and the DB stay in lockstep.

The public survey payload intentionally exposes **no respondent identity**
— only the template content and invitation timing — because the token link
may travel over WhatsApp (no PHI in transit, DPDP data minimisation).
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field

from app.models.feedback import (
    FeedbackChannel,
    FeedbackEventType,
    FeedbackScaleType,
    InvitationStatus,
    RespondentType,
    SurveyInstrumentType,
    SurveyTemplateStatus,
)

# ── Question bank ─────────────────────────────────────────────────────────────


class QuestionCreate(BaseModel):
    """Request body for ``POST /api/feedback/admin/questions``."""

    code: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9_]+$")
    text_en: str = Field(min_length=3)
    text_hi: Optional[str] = None
    scale_type: FeedbackScaleType
    domain: Optional[str] = Field(default=None, max_length=40)
    population: Optional[RespondentType] = None

    model_config = ConfigDict(str_strip_whitespace=True)


class QuestionUpdate(BaseModel):
    """Partial update — only supplied fields change."""

    text_en: Optional[str] = Field(default=None, min_length=3)
    text_hi: Optional[str] = None
    domain: Optional[str] = Field(default=None, max_length=40)
    is_active: Optional[bool] = None

    model_config = ConfigDict(str_strip_whitespace=True)


class QuestionResponse(BaseModel):
    id: uuid.UUID
    code: str
    version: int
    text_en: str
    text_hi: Optional[str]
    scale_type: FeedbackScaleType
    domain: Optional[str]
    population: Optional[RespondentType]
    is_active: bool

    model_config = ConfigDict(from_attributes=True)


# ── Survey templates ──────────────────────────────────────────────────────────


class TemplateCreate(BaseModel):
    """Request body for ``POST /api/feedback/admin/templates``."""

    code: str = Field(min_length=2, max_length=64, pattern=r"^[a-z0-9_]+$")
    name_en: str = Field(min_length=3, max_length=160)
    name_hi: Optional[str] = Field(default=None, max_length=160)
    instrument_type: SurveyInstrumentType
    expiry_days: int = Field(default=7, ge=1, le=90)
    remind_after_days: int = Field(default=3, ge=1, le=89)

    model_config = ConfigDict(str_strip_whitespace=True)


class TemplateQuestionAttach(BaseModel):
    """Request body for ``POST /api/feedback/admin/templates/{id}/questions``."""

    question_id: uuid.UUID
    sort_order: int = 0
    module: Optional[str] = Field(default=None, max_length=40)
    is_required: bool = True


class TemplateQuestionResponse(BaseModel):
    id: uuid.UUID
    question_id: uuid.UUID
    sort_order: int
    module: Optional[str]
    is_required: bool
    question: Optional[QuestionResponse] = None

    model_config = ConfigDict(from_attributes=True)


class TemplateResponse(BaseModel):
    id: uuid.UUID
    code: str
    version: int
    name_en: str
    name_hi: Optional[str]
    instrument_type: SurveyInstrumentType
    status: SurveyTemplateStatus
    published_at: Optional[datetime]
    expiry_days: int
    remind_after_days: int
    question_count: int = 0

    model_config = ConfigDict(from_attributes=True)


class TemplateDetailResponse(TemplateResponse):
    questions: list[TemplateQuestionResponse] = []


# ── Trigger rules ─────────────────────────────────────────────────────────────


class TriggerRuleCreate(BaseModel):
    """Request body for ``POST /api/feedback/admin/trigger-rules``."""

    name: str = Field(min_length=3, max_length=120)
    event_type: FeedbackEventType
    template_id: uuid.UUID
    delay_minutes: int = Field(default=120, ge=0, le=20160)  # ≤ 14 days
    channel: FeedbackChannel = FeedbackChannel.portal
    frequency_cap_days: int = Field(default=7, ge=0, le=365)

    model_config = ConfigDict(str_strip_whitespace=True)


class TriggerRuleUpdate(BaseModel):
    name: Optional[str] = Field(default=None, min_length=3, max_length=120)
    delay_minutes: Optional[int] = Field(default=None, ge=0, le=20160)
    channel: Optional[FeedbackChannel] = None
    frequency_cap_days: Optional[int] = Field(default=None, ge=0, le=365)
    is_active: Optional[bool] = None

    model_config = ConfigDict(str_strip_whitespace=True)


class TriggerRuleResponse(BaseModel):
    id: uuid.UUID
    name: str
    event_type: FeedbackEventType
    template_id: uuid.UUID
    delay_minutes: int
    channel: FeedbackChannel
    frequency_cap_days: int
    is_active: bool

    model_config = ConfigDict(from_attributes=True)


# ── Events (manual fire) + invitations ────────────────────────────────────────


class EventFireRequest(BaseModel):
    """Request body for ``POST /api/feedback/admin/events``.

    Manual event injection for demos/tests — the same payload shape the
    Phase 1+ domain hooks will pass to ``feedback_service.handle_event``.
    """

    event_type: FeedbackEventType
    respondent_type: RespondentType
    patient_id: Optional[uuid.UUID] = None
    employee_id: Optional[uuid.UUID] = None
    doctor_id: Optional[uuid.UUID] = None
    appointment_id: Optional[uuid.UUID] = None
    encounter_id: Optional[uuid.UUID] = None
    admission_id: Optional[uuid.UUID] = None
    grievance_ticket_id: Optional[uuid.UUID] = None
    context: Optional[dict[str, Any]] = None


class InvitationResponse(BaseModel):
    id: uuid.UUID
    token: str
    template_id: uuid.UUID
    trigger_rule_id: Optional[uuid.UUID]
    respondent_type: RespondentType
    channel: FeedbackChannel
    status: InvitationStatus
    issued_at: datetime
    deliver_at: datetime
    remind_at: Optional[datetime]
    expires_at: datetime
    completed_at: Optional[datetime]

    model_config = ConfigDict(from_attributes=True)


class PortalInvitationItem(BaseModel):
    """One pending survey on the patient-portal feedback card.

    Carries the token (the portal deep-links into the public wizard) and
    bilingual template naming — but no other patient data; the card is
    already inside the authenticated portal.
    """

    token: str
    template_name_en: str
    template_name_hi: Optional[str]
    instrument_type: SurveyInstrumentType
    question_count: int
    status: InvitationStatus
    issued_at: datetime
    expires_at: datetime


# ── Phase 3: service graph, summaries, ESS, recognition ──────────────────────


class ServiceEdgeCreate(BaseModel):
    """Request body for ``POST /api/feedback/admin/service-edges``."""

    provider_department_id: uuid.UUID
    consumer_department_id: uuid.UUID
    template_id: uuid.UUID
    cadence_days: int = Field(default=30, ge=1, le=365)


class ServiceEdgeUpdate(BaseModel):
    is_active: Optional[bool] = None


class ServiceEdgeResponse(BaseModel):
    id: uuid.UUID
    provider_department_id: uuid.UUID
    consumer_department_id: uuid.UUID
    template_id: uuid.UUID
    cadence_days: int
    is_active: bool
    last_run_at: Optional[datetime]

    model_config = ConfigDict(from_attributes=True)


class DepartmentAggregateRow(BaseModel):
    """One department row in a k-anonymous employee-feedback summary.
    ``suppressed=True`` ⇒ metric fields are nulled (n < FEEDBACK_K_MIN)."""

    department_id: uuid.UUID
    department_name: str
    responses: int
    suppressed: bool
    avg_score: Optional[float]
    enps: Optional[int]


class RecognitionCreate(BaseModel):
    """Request body for ``POST /api/feedback/employee/recognitions``."""

    to_employee_id: uuid.UUID
    message: str = Field(min_length=3, max_length=280)

    model_config = ConfigDict(str_strip_whitespace=True)


class RecognitionItem(BaseModel):
    id: uuid.UUID
    from_name: str
    to_name: str
    message: str
    created_at: datetime


class ColleagueItem(BaseModel):
    """Minimal picker row for the high-five form — name only, no PII."""

    id: uuid.UUID
    full_name: str
    department_name: Optional[str]


# ── Phase 4: 360 slates, doctor ops-flags + digest ───────────────────────────


class SlateCreate(BaseModel):
    """Request body for ``POST /api/feedback/admin/review-slates``."""

    subject_employee_id: uuid.UUID
    template_id: uuid.UUID
    cycle_id: Optional[uuid.UUID] = None


class SlateRaterAdd(BaseModel):
    """Nominate one rater onto a draft slate."""

    rater_employee_id: uuid.UUID
    relation: str = Field(pattern=r"^(self|manager|peer|upward|cross_department)$")


class SlateRaterRow(BaseModel):
    id: uuid.UUID
    rater_employee_id: uuid.UUID
    rater_name: str
    relation: str
    invitation_status: Optional[str]


class SlateListItem(BaseModel):
    id: uuid.UUID
    subject_name: str
    status: str
    synthesis_status: str
    rater_count: int
    completed_count: int


class SlateDetail(BaseModel):
    id: uuid.UUID
    cycle_id: Optional[uuid.UUID]
    subject_employee_id: uuid.UUID
    template_id: uuid.UUID
    status: str
    synthesis_status: str
    synthesis_draft: Optional[str]
    raters: list[SlateRaterRow]


class SynthesisDecision(BaseModel):
    accept: bool


class My360Relation(BaseModel):
    relation: str
    responses: int
    suppressed: bool
    avg_score: Optional[float]


class My360Item(BaseModel):
    """One slate in the subject's own 360 view — aggregates + accepted
    synthesis only; never raw verbatims."""

    slate_id: uuid.UUID
    status: str
    relations: list[My360Relation]
    synthesis: Optional[str]


class OpsFlagCreate(BaseModel):
    """Request body for ``POST /api/feedback/doctor/ops-flags``."""

    category: str = Field(max_length=40)
    severity: str = Field(default="routine", pattern=r"^(routine|urgent)$")
    department_id: Optional[uuid.UUID] = None
    rating: Optional[float] = Field(default=None, ge=1, le=5)
    note: Optional[str] = Field(default=None, max_length=500)

    model_config = ConfigDict(str_strip_whitespace=True)


class OpsFlagResult(BaseModel):
    signal_id: uuid.UUID
    ticket_id: Optional[uuid.UUID]


class DoctorDigestDomain(BaseModel):
    domain: str
    avg_score: float
    n: int


class DoctorDigest(BaseModel):
    """Doctor monthly digest — aggregates only, no verbatims (those route
    via the medical director's queue). ``case_mix_caveat`` is always true
    and must be rendered prominently."""

    days: int
    response_count: int
    nps: Optional[int]
    specialty_nps: Optional[int]
    domains: list[DoctorDigestDomain]
    case_mix_caveat: bool


# ── Phase 5: leadership XM command centre ─────────────────────────────────────


class XmOverview(BaseModel):
    """Layer 1 — executive single-screen summary."""

    days: int
    patient_nps: Optional[int]
    enps: Optional[int]
    ops_score: Optional[float]
    invitations_sent: int
    responses: int
    response_rate: Optional[int]
    recovery_open: int
    recovery_breached: int


class XmMatrixRow(BaseModel):
    """Layer 2 — one department in the correlation matrix. Suppressed
    flags mean the k-anonymity floor nulled that column's value."""

    department_id: uuid.UUID
    department_name: str
    pulse_avg: Optional[float]
    pulse_suppressed: bool
    enps: Optional[int]
    scorecard_avg: Optional[float]
    scorecard_suppressed: bool
    ops_flag_avg: Optional[float]
    ops_flag_count: int
    patient_avg: Optional[float]


class XmTheme(BaseModel):
    theme: str
    count: int


class XmQueueItem(BaseModel):
    """Layer 3 — one open closed-loop work item."""

    ticket_id: uuid.UUID
    subject: str
    status: str
    assigned: bool
    age_hours: float
    sla_breached: bool


# ── Public tokenised survey ───────────────────────────────────────────────────


class SurveyQuestionPublic(BaseModel):
    """One question as rendered to the respondent — bilingual, no bank
    metadata beyond what the client needs to render and validate.

    ``module`` is ``None`` for normal flow questions (journey filtering
    already happened server-side) and ``"drilldown"`` for questions the
    wizard holds back until a low rating.
    """

    question_id: uuid.UUID
    text_en: str
    text_hi: Optional[str]
    scale_type: FeedbackScaleType
    is_required: bool
    sort_order: int
    module: Optional[str] = None


class SurveyPublicResponse(BaseModel):
    """Payload of ``GET /api/feedback/invitations/{token}`` — deliberately
    identity-free (see module docstring)."""

    token: str
    template_name_en: str
    template_name_hi: Optional[str]
    instrument_type: SurveyInstrumentType
    status: InvitationStatus
    expires_at: datetime
    questions: list[SurveyQuestionPublic]


class AnswerSubmit(BaseModel):
    """One answer — exactly one value field must match the question's scale
    (validated in the service layer against the template)."""

    question_id: uuid.UUID
    score: Optional[float] = None
    value_text: Optional[str] = None
    value_json: Optional[list[str]] = None


class ResponseSubmitRequest(BaseModel):
    """Request body for ``POST /api/feedback/invitations/{token}/responses``.

    ``consent_policy_version`` is mandatory for patient respondents (DPDP:
    consent captured with policy version; the grant timestamp is stamped
    server-side).
    """

    answers: list[AnswerSubmit] = Field(min_length=1)
    language: str = Field(default="en", pattern=r"^(en|hi)$")
    consent_policy_version: Optional[str] = Field(default=None, max_length=20)


class ResponseSubmitResult(BaseModel):
    response_id: uuid.UUID
    submitted_at: datetime
