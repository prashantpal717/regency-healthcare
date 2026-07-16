"""feedback_foundation — shared feedback-engine schema (Phase 0).

Creates the three schema groups of the feedback ecosystem
(``docs/feedback-ecosystem-design.md``) in one migration so later phases
only add columns/tables, never rework:

- Definition: ``feedback_questions`` (bilingual bank), ``survey_templates``
  + ``survey_template_questions`` (versioned instruments), and
  ``feedback_trigger_rules`` (data-driven event → template wiring).
- Collection: ``feedback_invitations`` (single-use token lifecycle with
  nullable episode-context FKs) and ``feedback_responses`` /
  ``feedback_answers`` (DPDP consent version + timestamp captured on the
  response).
- Derived: ``feedback_signals`` (polymorphic-subject analytics grain,
  empty until Phase 5 jobs populate it).

All enums are VARCHAR (``native_enum=False`` convention) and all types are
portable generics — no ``sqlalchemy.dialects.postgresql`` imports.

Revision ID: 0077_feedback_foundation
Revises: 0076_ot_slate

Rollback:
    ``downgrade()`` drops all eight tables (children first). Data is not
    preserved on downgrade.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0077_feedback_foundation"
down_revision: str | None = "0076_ot_slate"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "feedback_questions",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("text_en", sa.Text(), nullable=False),
        sa.Column("text_hi", sa.Text(), nullable=True),
        sa.Column("scale_type", sa.String(20), nullable=False),
        sa.Column("domain", sa.String(40), nullable=True),
        sa.Column("population", sa.String(20), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("code", "version", name="uq_feedback_questions_code_version"),
    )
    op.create_index("ix_feedback_questions_code", "feedback_questions", ["code"])

    op.create_table(
        "survey_templates",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("code", sa.String(64), nullable=False),
        sa.Column("version", sa.Integer(), server_default="1", nullable=False),
        sa.Column("name_en", sa.String(160), nullable=False),
        sa.Column("name_hi", sa.String(160), nullable=True),
        sa.Column("instrument_type", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), server_default="draft", nullable=False),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expiry_days", sa.Integer(), server_default="7", nullable=False),
        sa.Column("remind_after_days", sa.Integer(), server_default="3", nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("code", "version", name="uq_survey_templates_code_version"),
    )
    op.create_index("ix_survey_templates_code", "survey_templates", ["code"])

    op.create_table(
        "survey_template_questions",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column(
            "template_id", _UUID, sa.ForeignKey("survey_templates.id"), nullable=False
        ),
        sa.Column(
            "question_id", _UUID, sa.ForeignKey("feedback_questions.id"), nullable=False
        ),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        sa.Column("module", sa.String(40), nullable=True),
        sa.Column("is_required", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("template_id", "question_id", name="uq_survey_template_questions_pair"),
    )
    op.create_index(
        "ix_survey_template_questions_template_id", "survey_template_questions", ["template_id"]
    )

    op.create_table(
        "feedback_trigger_rules",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("event_type", sa.String(30), nullable=False),
        sa.Column(
            "template_id", _UUID, sa.ForeignKey("survey_templates.id"), nullable=False
        ),
        sa.Column("delay_minutes", sa.Integer(), server_default="120", nullable=False),
        sa.Column("channel", sa.String(20), server_default="portal", nullable=False),
        sa.Column("frequency_cap_days", sa.Integer(), server_default="7", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index(
        "ix_feedback_trigger_rules_event_type", "feedback_trigger_rules", ["event_type"]
    )

    op.create_table(
        "feedback_invitations",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("token", sa.String(64), nullable=False),
        sa.Column(
            "template_id", _UUID, sa.ForeignKey("survey_templates.id"), nullable=False
        ),
        sa.Column(
            "trigger_rule_id", _UUID, sa.ForeignKey("feedback_trigger_rules.id"), nullable=True
        ),
        sa.Column("respondent_type", sa.String(20), nullable=False),
        sa.Column("patient_id", _UUID, sa.ForeignKey("patients.id"), nullable=True),
        sa.Column("employee_id", _UUID, sa.ForeignKey("employees.id"), nullable=True),
        sa.Column("doctor_id", _UUID, sa.ForeignKey("doctors.id"), nullable=True),
        sa.Column("appointment_id", _UUID, sa.ForeignKey("appointments.id"), nullable=True),
        sa.Column("encounter_id", _UUID, sa.ForeignKey("encounters.id"), nullable=True),
        sa.Column("admission_id", _UUID, sa.ForeignKey("admissions.id"), nullable=True),
        sa.Column(
            "grievance_ticket_id", _UUID, sa.ForeignKey("grievance_tickets.id"), nullable=True
        ),
        sa.Column("context", sa.JSON(), nullable=True),
        sa.Column("channel", sa.String(20), server_default="portal", nullable=False),
        sa.Column("status", sa.String(20), server_default="issued", nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("deliver_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("remind_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("token", name="uq_feedback_invitations_token"),
    )
    op.create_index("ix_feedback_invitations_token", "feedback_invitations", ["token"])
    op.create_index("ix_feedback_invitations_status", "feedback_invitations", ["status"])
    op.create_index("ix_feedback_invitations_patient_id", "feedback_invitations", ["patient_id"])
    op.create_index("ix_feedback_invitations_employee_id", "feedback_invitations", ["employee_id"])
    op.create_index("ix_feedback_invitations_doctor_id", "feedback_invitations", ["doctor_id"])

    op.create_table(
        "feedback_responses",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column(
            "invitation_id", _UUID, sa.ForeignKey("feedback_invitations.id"), nullable=False
        ),
        sa.Column(
            "template_id", _UUID, sa.ForeignKey("survey_templates.id"), nullable=False
        ),
        sa.Column("language", sa.String(5), server_default="en", nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("consent_policy_version", sa.String(20), nullable=True),
        sa.Column("consent_granted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("department_id", _UUID, sa.ForeignKey("departments.id"), nullable=True),
        sa.Column("doctor_id", _UUID, sa.ForeignKey("doctors.id"), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("invitation_id", name="uq_feedback_responses_invitation_id"),
    )
    op.create_index(
        "ix_feedback_responses_department_id", "feedback_responses", ["department_id"]
    )
    op.create_index("ix_feedback_responses_doctor_id", "feedback_responses", ["doctor_id"])

    op.create_table(
        "feedback_answers",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column(
            "response_id", _UUID, sa.ForeignKey("feedback_responses.id"), nullable=False
        ),
        sa.Column(
            "question_id", _UUID, sa.ForeignKey("feedback_questions.id"), nullable=False
        ),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("value_text", sa.Text(), nullable=True),
        sa.Column("value_json", sa.JSON(), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("response_id", "question_id", name="uq_feedback_answers_pair"),
    )
    op.create_index("ix_feedback_answers_response_id", "feedback_answers", ["response_id"])

    op.create_table(
        "feedback_signals",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column(
            "response_id", _UUID, sa.ForeignKey("feedback_responses.id"), nullable=True
        ),
        sa.Column("source", sa.String(20), server_default="survey", nullable=False),
        sa.Column("subject_type", sa.String(20), nullable=False),
        sa.Column("subject_id", _UUID, nullable=True),
        sa.Column("metric", sa.String(40), nullable=False),
        sa.Column("score", sa.Float(), nullable=True),
        sa.Column("sentiment", sa.String(16), nullable=True),
        sa.Column("themes", sa.JSON(), nullable=True),
        sa.Column("occurred_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_feedback_signals_subject_type", "feedback_signals", ["subject_type"])
    op.create_index("ix_feedback_signals_subject_id", "feedback_signals", ["subject_id"])


def downgrade() -> None:
    op.drop_index("ix_feedback_signals_subject_id", table_name="feedback_signals")
    op.drop_index("ix_feedback_signals_subject_type", table_name="feedback_signals")
    op.drop_table("feedback_signals")
    op.drop_index("ix_feedback_answers_response_id", table_name="feedback_answers")
    op.drop_table("feedback_answers")
    op.drop_index("ix_feedback_responses_doctor_id", table_name="feedback_responses")
    op.drop_index("ix_feedback_responses_department_id", table_name="feedback_responses")
    op.drop_table("feedback_responses")
    op.drop_index("ix_feedback_invitations_doctor_id", table_name="feedback_invitations")
    op.drop_index("ix_feedback_invitations_employee_id", table_name="feedback_invitations")
    op.drop_index("ix_feedback_invitations_patient_id", table_name="feedback_invitations")
    op.drop_index("ix_feedback_invitations_status", table_name="feedback_invitations")
    op.drop_index("ix_feedback_invitations_token", table_name="feedback_invitations")
    op.drop_table("feedback_invitations")
    op.drop_index("ix_feedback_trigger_rules_event_type", table_name="feedback_trigger_rules")
    op.drop_table("feedback_trigger_rules")
    op.drop_index(
        "ix_survey_template_questions_template_id", table_name="survey_template_questions"
    )
    op.drop_table("survey_template_questions")
    op.drop_index("ix_survey_templates_code", table_name="survey_templates")
    op.drop_table("survey_templates")
    op.drop_index("ix_feedback_questions_code", table_name="feedback_questions")
    op.drop_table("feedback_questions")
