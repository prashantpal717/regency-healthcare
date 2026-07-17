"""Feedback ecosystem foundation models (Phase 0).

One shared feedback engine backs all four portal surfaces (patient,
employee, doctor, leadership command centre) — see
``docs/feedback-ecosystem-design.md``. Phase 0 ships the schema in three
groups so later phases only widen coverage, never rework tables:

* **Definition** — :class:`FeedbackQuestion` (versioned bilingual question
  bank), :class:`SurveyTemplate` + :class:`SurveyTemplateQuestion`
  (assembled instruments with a ``draft → published → retired`` lifecycle),
  :class:`FeedbackTriggerRule` (data-driven ``event → template`` wiring:
  delay, channel, frequency cap — tunable without releases).
* **Collection** — :class:`FeedbackInvitation` (single-use tokenised
  request with lifecycle ``issued → reminded → completed | expired |
  cancelled`` and nullable episode-context FKs) and
  :class:`FeedbackResponse` / :class:`FeedbackAnswer` (submission with
  DPDP consent capture: policy version + timestamp).
* **Derived** — :class:`FeedbackSignal`, the normalised analytics grain
  (one row per scored dimension, polymorphic subject). Created empty in
  Phase 0; populated by the analytics jobs from Phase 5.

i18n parity: bilingual text lives in paired ``*_en`` / ``*_hi`` columns.
``*_hi`` is nullable so drafts can be authored incrementally, but the
service-layer publish gate refuses to publish a template with any missing
Hindi string (root ``CLAUDE.md`` rule #6 applied to survey content).

Portable types only (``sa.Uuid`` / ``sa.JSON`` / ``sa.String`` /
``sa.Float``; enums stored as VARCHAR via ``native_enum=False``) so the
SQLite test suite matches Postgres behaviour. Row mutations are captured
by ``AuditMiddleware`` — no explicit audit calls in service CRUD.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    JSON as SAJSON,
)
from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy import (
    Enum as SAEnum,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin

_UUID = Uuid(as_uuid=True, native_uuid=True)


class FeedbackScaleType(str, enum.Enum):
    """Answer format of a question bank item."""

    likert5 = "likert5"  # 1–5, matches the HR appraisal rating scale
    nps = "nps"          # 0–10 recommend score
    yes_no = "yes_no"    # 0 | 1
    text = "text"        # free-text verbatim
    tags = "tags"        # multi-select tag list (JSON array)


class RespondentType(str, enum.Enum):
    """Population a question or invitation targets."""

    patient = "patient"
    employee = "employee"
    doctor = "doctor"


class SurveyInstrumentType(str, enum.Enum):
    """Instrument class — drives portal surfacing and analytics grouping."""

    micro = "micro"              # 2–5 item touchpoint pulse
    opd = "opd"                  # outpatient visit instrument
    ipd = "ipd"                  # post-discharge inpatient instrument
    pulse = "pulse"              # employee engagement pulse
    three_sixty = "three_sixty"  # individual 360 (Phase 4)
    scorecard = "scorecard"      # cross-department service scorecard (Phase 3)


class SurveyTemplateStatus(str, enum.Enum):
    draft = "draft"
    published = "published"
    retired = "retired"


class FeedbackEventType(str, enum.Enum):
    """Domain events the trigger engine understands.

    Phase 0 wires no producers — rules are exercised via the admin
    manual-fire endpoint and tests. Phase 1+ hooks the real state
    machines (``Appointment``, ``Encounter``, ``DischargeWorkflow``,
    ``GrievanceTicket``) to :func:`feedback_service.handle_event`.
    """

    appointment_completed = "appointment_completed"
    encounter_closed = "encounter_closed"
    discharge_completed = "discharge_completed"
    grievance_resolved = "grievance_resolved"
    manual = "manual"
    # Phase 3 — employee cycles (issued by the cycle sweep, not domain events).
    pulse_cycle = "pulse_cycle"        # fortnightly engagement pulse + eNPS
    service_cycle = "service_cycle"    # cross-department scorecard (graph edges)


class FeedbackChannel(str, enum.Enum):
    portal = "portal"      # in-app card / feedback tab
    whatsapp = "whatsapp"  # tokenised deep link (delivery lands in Phase 1)


class InvitationStatus(str, enum.Enum):
    """Invitation lifecycle — advanced by submission + the sweep job."""

    issued = "issued"
    reminded = "reminded"
    completed = "completed"
    expired = "expired"
    cancelled = "cancelled"


class FeedbackSignalSource(str, enum.Enum):
    """Origin of a derived signal row (Medallia-style implicit + explicit)."""

    survey = "survey"
    grievance = "grievance"
    voice = "voice"
    ops_flag = "ops_flag"  # Phase 4 — doctor facility-support flags


class ReviewSlateStatus(str, enum.Enum):
    """360 review slate lifecycle (Phase 4)."""

    draft = "draft"        # raters being nominated
    approved = "approved"  # slate locked; invitations issued; collecting
    closed = "closed"      # collection over


class RaterRelation(str, enum.Enum):
    """How a rater relates to the 360 subject — drives anonymity floors."""

    self_review = "self"
    manager = "manager"
    peer = "peer"
    upward = "upward"                    # direct report rating their manager
    cross_department = "cross_department"  # auto-added from the service graph


class FeedbackQuestion(Base, TimestampMixin):
    """Versioned bilingual question-bank item.

    ``code`` is the stable identity across versions (e.g.
    ``nurse_responsiveness``); bumping ``version`` creates a new row so
    published templates keep pointing at the exact wording respondents saw.
    """

    __tablename__ = "feedback_questions"
    __table_args__ = (
        UniqueConstraint("code", "version", name="uq_feedback_questions_code_version"),
    )

    id: Mapped[uuid.UUID] = mapped_column(_UUID, primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    text_en: Mapped[str] = mapped_column(Text, nullable=False)
    # Nullable while drafting; the template publish gate enforces presence.
    text_hi: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    scale_type: Mapped[FeedbackScaleType] = mapped_column(
        SAEnum(FeedbackScaleType, name="feedbackscaletype", native_enum=False), nullable=False
    )
    # CAHPS/NABH-style experience domain tag (e.g. "communication",
    # "responsiveness", "cleanliness") — the benchmarkable analytics axis.
    domain: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    # Null = usable for any population.
    population: Mapped[Optional[RespondentType]] = mapped_column(
        SAEnum(RespondentType, name="respondenttype", native_enum=False), nullable=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class SurveyTemplate(Base, TimestampMixin):
    """Versioned survey instrument assembled from question-bank items.

    Lifecycle: ``draft → published → retired``. Only published templates
    are eligible for trigger rules; the publish gate (service layer)
    enforces ≥1 question and full en/hi parity across the template name
    and every attached question.
    """

    __tablename__ = "survey_templates"
    __table_args__ = (UniqueConstraint("code", "version", name="uq_survey_templates_code_version"),)

    id: Mapped[uuid.UUID] = mapped_column(_UUID, primary_key=True, default=uuid.uuid4)
    code: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    name_en: Mapped[str] = mapped_column(String(160), nullable=False)
    name_hi: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    instrument_type: Mapped[SurveyInstrumentType] = mapped_column(
        SAEnum(SurveyInstrumentType, name="surveyinstrumenttype", native_enum=False),
        nullable=False,
    )
    status: Mapped[SurveyTemplateStatus] = mapped_column(
        SAEnum(SurveyTemplateStatus, name="surveytemplatestatus", native_enum=False),
        nullable=False,
        default=SurveyTemplateStatus.draft,
        server_default="draft",
    )
    published_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # Invitation timing defaults — copied onto invitations at issue time so
    # later template edits never mutate in-flight invitations.
    expiry_days: Mapped[int] = mapped_column(Integer, nullable=False, default=7)
    remind_after_days: Mapped[int] = mapped_column(Integer, nullable=False, default=3)

    questions: Mapped[list["SurveyTemplateQuestion"]] = relationship(
        "SurveyTemplateQuestion",
        back_populates="template",
        order_by="SurveyTemplateQuestion.sort_order",
        lazy="noload",
    )


class SurveyTemplateQuestion(Base, TimestampMixin):
    """Ordered attachment of a question-bank item to a template."""

    __tablename__ = "survey_template_questions"
    __table_args__ = (
        UniqueConstraint("template_id", "question_id", name="uq_survey_template_questions_pair"),
    )

    id: Mapped[uuid.UUID] = mapped_column(_UUID, primary_key=True, default=uuid.uuid4)
    template_id: Mapped[uuid.UUID] = mapped_column(
        _UUID, ForeignKey("survey_templates.id"), nullable=False, index=True
    )
    question_id: Mapped[uuid.UUID] = mapped_column(
        _UUID, ForeignKey("feedback_questions.id"), nullable=False
    )
    sort_order: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # Journey-assembly module tag (e.g. "surgical_communication") — the
    # Phase 2 assembler selects modules by journey context.
    module: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    is_required: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    template: Mapped[SurveyTemplate] = relationship("SurveyTemplate", back_populates="questions")
    question: Mapped[FeedbackQuestion] = relationship("FeedbackQuestion", lazy="noload")


class FeedbackTriggerRule(Base, TimestampMixin):
    """Data-driven ``event → survey`` wiring.

    Admins tune delay/channel/frequency-cap without a release. A rule only
    fires when active *and* its template is published (checked at fire
    time, so retiring a template silently disables its rules).
    """

    __tablename__ = "feedback_trigger_rules"

    id: Mapped[uuid.UUID] = mapped_column(_UUID, primary_key=True, default=uuid.uuid4)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    event_type: Mapped[FeedbackEventType] = mapped_column(
        SAEnum(FeedbackEventType, name="feedbackeventtype", native_enum=False),
        nullable=False,
        index=True,
    )
    template_id: Mapped[uuid.UUID] = mapped_column(
        _UUID, ForeignKey("survey_templates.id"), nullable=False
    )
    # Deliver-after delay (e.g. +120 min post-OPD, +2880 min post-discharge).
    delay_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=120)
    channel: Mapped[FeedbackChannel] = mapped_column(
        SAEnum(FeedbackChannel, name="feedbackchannel", native_enum=False),
        nullable=False,
        default=FeedbackChannel.portal,
    )
    # Survey-fatigue governor: min days between invitations to the same
    # respondent from this rule. 0 disables the cap. For pulse_cycle rules
    # this doubles as the cycle cadence.
    frequency_cap_days: Mapped[int] = mapped_column(Integer, nullable=False, default=7)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    # Cycle bookkeeping (Phase 3): when the cycle sweep last fired this rule
    # (pulse_cycle only; event-driven rules leave it NULL).
    last_fired_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    template: Mapped[SurveyTemplate] = relationship("SurveyTemplate", lazy="noload")


class FeedbackInvitation(Base, TimestampMixin):
    """One issued feedback request with a single-use capability token.

    The token IS the auth for the public survey endpoints — no login —
    so it must stay unguessable (``secrets.token_urlsafe``) and single-use
    (submission flips status to ``completed``). Context FKs are all
    nullable and populated per touchpoint; ``context`` JSON carries any
    extra journey data for the Phase 2 assembler.
    """

    __tablename__ = "feedback_invitations"

    id: Mapped[uuid.UUID] = mapped_column(_UUID, primary_key=True, default=uuid.uuid4)
    token: Mapped[str] = mapped_column(String(64), nullable=False, unique=True, index=True)
    template_id: Mapped[uuid.UUID] = mapped_column(
        _UUID, ForeignKey("survey_templates.id"), nullable=False
    )
    trigger_rule_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        _UUID, ForeignKey("feedback_trigger_rules.id"), nullable=True
    )

    respondent_type: Mapped[RespondentType] = mapped_column(
        SAEnum(RespondentType, name="respondenttype", native_enum=False), nullable=False
    )
    patient_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        _UUID, ForeignKey("patients.id"), nullable=True, index=True
    )
    employee_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        _UUID, ForeignKey("employees.id"), nullable=True, index=True
    )
    doctor_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        _UUID, ForeignKey("doctors.id"), nullable=True, index=True
    )

    # Episode-context links (what the feedback is about) — nullable, one or
    # more set depending on touchpoint.
    appointment_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        _UUID, ForeignKey("appointments.id"), nullable=True
    )
    encounter_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        _UUID, ForeignKey("encounters.id"), nullable=True
    )
    admission_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        _UUID, ForeignKey("admissions.id"), nullable=True
    )
    grievance_ticket_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        _UUID, ForeignKey("grievance_tickets.id"), nullable=True
    )
    context: Mapped[Optional[dict]] = mapped_column(SAJSON, nullable=True)

    channel: Mapped[FeedbackChannel] = mapped_column(
        SAEnum(FeedbackChannel, name="feedbackchannel", native_enum=False),
        nullable=False,
        default=FeedbackChannel.portal,
    )
    status: Mapped[InvitationStatus] = mapped_column(
        SAEnum(InvitationStatus, name="invitationstatus", native_enum=False),
        nullable=False,
        default=InvitationStatus.issued,
        server_default="issued",
        index=True,
    )
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    # Rule delay applied: portals/channels surface the invitation only from
    # this instant; remind/expiry windows are anchored to it.
    deliver_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    remind_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    template: Mapped[SurveyTemplate] = relationship("SurveyTemplate", lazy="noload")


class FeedbackResponse(Base, TimestampMixin):
    """A completed submission against one invitation (1:1).

    DPDP: for patient respondents the consent policy version + grant
    timestamp are captured on the row (root rule #4). Subject-attribution
    FKs let analytics pivot on the department hub dimension without
    re-walking episode joins.
    """

    __tablename__ = "feedback_responses"

    id: Mapped[uuid.UUID] = mapped_column(_UUID, primary_key=True, default=uuid.uuid4)
    invitation_id: Mapped[uuid.UUID] = mapped_column(
        _UUID, ForeignKey("feedback_invitations.id"), nullable=False, unique=True
    )
    template_id: Mapped[uuid.UUID] = mapped_column(
        _UUID, ForeignKey("survey_templates.id"), nullable=False
    )
    language: Mapped[str] = mapped_column(String(5), nullable=False, default="en")
    submitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    consent_policy_version: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    consent_granted_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Subject attribution (who/what is rated) — denormalised for analytics.
    department_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        _UUID, ForeignKey("departments.id"), nullable=True, index=True
    )
    doctor_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        _UUID, ForeignKey("doctors.id"), nullable=True, index=True
    )

    answers: Mapped[list["FeedbackAnswer"]] = relationship(
        "FeedbackAnswer", back_populates="response", lazy="noload"
    )


class FeedbackAnswer(Base, TimestampMixin):
    """One answer within a response. Exactly one value field is used per
    scale type: ``score`` (likert5/nps/yes_no), ``value_text`` (text),
    ``value_json`` (tags)."""

    __tablename__ = "feedback_answers"
    __table_args__ = (
        UniqueConstraint("response_id", "question_id", name="uq_feedback_answers_pair"),
    )

    id: Mapped[uuid.UUID] = mapped_column(_UUID, primary_key=True, default=uuid.uuid4)
    response_id: Mapped[uuid.UUID] = mapped_column(
        _UUID, ForeignKey("feedback_responses.id"), nullable=False, index=True
    )
    question_id: Mapped[uuid.UUID] = mapped_column(
        _UUID, ForeignKey("feedback_questions.id"), nullable=False
    )
    score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    value_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    value_json: Mapped[Optional[dict]] = mapped_column(SAJSON, nullable=True)

    response: Mapped[FeedbackResponse] = relationship("FeedbackResponse", back_populates="answers")


class ServiceRelationship(Base, TimestampMixin):
    """Directed "who serves whom" edge in the department service graph.

    ``provider`` is the department being rated (Facilities, IT, Stores…);
    ``consumer`` is the department whose employees rate them. The cycle
    sweep issues the edge's scorecard template to the consumer side every
    ``cadence_days``, freezing the provider as the subject — responses
    land on the provider's department scorecard. The same graph later
    powers doctor ops-flag attribution and 360 auto-rater selection
    (design §2.2/§3.2).
    """

    __tablename__ = "service_relationships"
    __table_args__ = (
        UniqueConstraint(
            "provider_department_id",
            "consumer_department_id",
            name="uq_service_relationships_edge",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(_UUID, primary_key=True, default=uuid.uuid4)
    provider_department_id: Mapped[uuid.UUID] = mapped_column(
        _UUID, ForeignKey("departments.id"), nullable=False, index=True
    )
    consumer_department_id: Mapped[uuid.UUID] = mapped_column(
        _UUID, ForeignKey("departments.id"), nullable=False, index=True
    )
    template_id: Mapped[uuid.UUID] = mapped_column(
        _UUID, ForeignKey("survey_templates.id"), nullable=False
    )
    cadence_days: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    last_run_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class EmployeeRecognition(Base, TimestampMixin):
    """Identified peer "high-five" — the positive, public counterweight to
    the anonymous critical channels (15Five pattern, design §1.2).

    Deliberately identified and org-visible by default; the anonymous
    instruments (pulse, upward 360) live elsewhere with k-anonymity.
    """

    __tablename__ = "employee_recognitions"

    id: Mapped[uuid.UUID] = mapped_column(_UUID, primary_key=True, default=uuid.uuid4)
    from_employee_id: Mapped[uuid.UUID] = mapped_column(
        _UUID, ForeignKey("employees.id"), nullable=False, index=True
    )
    to_employee_id: Mapped[uuid.UUID] = mapped_column(
        _UUID, ForeignKey("employees.id"), nullable=False, index=True
    )
    message: Mapped[str] = mapped_column(String(280), nullable=False)


class ReviewSlate(Base, TimestampMixin):
    """One employee's 360 review within (optionally) an appraisal cycle.

    Lifecycle: ``draft`` (nominating) → ``approved`` (locked; invitations
    issued to every rater) → ``closed``. Extends — never replaces — the
    existing appraisal machinery (Lattice pattern, design §2.2).

    HITL synthesis (root rule #2): ``synthesis_draft`` holds an
    AI-written summary of the slate's verbatims in ``pending`` state; the
    subject sees it ONLY after a manager/HR explicitly accepts it.
    """

    __tablename__ = "review_slates"

    id: Mapped[uuid.UUID] = mapped_column(_UUID, primary_key=True, default=uuid.uuid4)
    # Optional link into the HR appraisal cycle this 360 feeds.
    cycle_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        _UUID, ForeignKey("appraisal_cycles.id"), nullable=True
    )
    subject_employee_id: Mapped[uuid.UUID] = mapped_column(
        _UUID, ForeignKey("employees.id"), nullable=False, index=True
    )
    template_id: Mapped[uuid.UUID] = mapped_column(
        _UUID, ForeignKey("survey_templates.id"), nullable=False
    )
    status: Mapped[ReviewSlateStatus] = mapped_column(
        SAEnum(ReviewSlateStatus, name="reviewslatestatus", native_enum=False),
        nullable=False,
        default=ReviewSlateStatus.draft,
        server_default="draft",
    )
    synthesis_draft: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # "none" | "pending" | "accepted" | "rejected" — plain string, tiny state.
    synthesis_status: Mapped[str] = mapped_column(
        String(10), nullable=False, default="none", server_default="none"
    )
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        _UUID, ForeignKey("users.id"), nullable=True
    )

    raters: Mapped[list["ReviewSlateRater"]] = relationship(
        "ReviewSlateRater", back_populates="slate", lazy="noload"
    )


class ReviewSlateRater(Base, TimestampMixin):
    """One rater on a 360 slate; links to the invitation once issued."""

    __tablename__ = "review_slate_raters"
    __table_args__ = (
        UniqueConstraint("slate_id", "rater_employee_id", name="uq_review_slate_raters_pair"),
    )

    id: Mapped[uuid.UUID] = mapped_column(_UUID, primary_key=True, default=uuid.uuid4)
    slate_id: Mapped[uuid.UUID] = mapped_column(
        _UUID, ForeignKey("review_slates.id"), nullable=False, index=True
    )
    rater_employee_id: Mapped[uuid.UUID] = mapped_column(
        _UUID, ForeignKey("employees.id"), nullable=False
    )
    relation: Mapped[RaterRelation] = mapped_column(
        SAEnum(RaterRelation, name="raterrelation", native_enum=False), nullable=False
    )
    invitation_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        _UUID, ForeignKey("feedback_invitations.id"), nullable=True
    )

    slate: Mapped[ReviewSlate] = relationship("ReviewSlate", back_populates="raters")


class FeedbackSignal(Base, TimestampMixin):
    """Derived analytics grain — one row per scored dimension.

    Polymorphic subject (``subject_type`` + ``subject_id``) so patient,
    employee, and doctor feedback aggregate on the same department hub.
    Also ingests implicit signals (grievance/voice sentiment) via
    ``source``. Schema-only in Phase 0 — populated by Phase 5 analytics
    jobs; ``sentiment``/``themes`` are AI-attached *metadata* (automatic),
    never AI-written narrative (which stays HITL-gated).
    """

    __tablename__ = "feedback_signals"

    id: Mapped[uuid.UUID] = mapped_column(_UUID, primary_key=True, default=uuid.uuid4)
    response_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        _UUID, ForeignKey("feedback_responses.id"), nullable=True
    )
    source: Mapped[FeedbackSignalSource] = mapped_column(
        SAEnum(FeedbackSignalSource, name="feedbacksignalsource", native_enum=False),
        nullable=False,
        default=FeedbackSignalSource.survey,
        server_default="survey",
    )
    # Polymorphic subject: "department" | "doctor" | "employee" | "ward" | "facility".
    subject_type: Mapped[str] = mapped_column(String(20), nullable=False, index=True)
    subject_id: Mapped[Optional[uuid.UUID]] = mapped_column(_UUID, nullable=True, index=True)
    metric: Mapped[str] = mapped_column(String(40), nullable=False)
    score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    sentiment: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)
    themes: Mapped[Optional[dict]] = mapped_column(SAJSON, nullable=True)
    occurred_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
