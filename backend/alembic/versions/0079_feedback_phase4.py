"""feedback_phase4 — 360 review slates (nomination → approval → HITL).

Phase 4 of the feedback ecosystem (``docs/feedback-ecosystem-design.md``):

- ``review_slates`` — one employee's 360 within (optionally) an HR
  appraisal cycle, with the HITL synthesis fields (AI draft is never
  auto-visible; a manager must accept it).
- ``review_slate_raters`` — the reviewer slate (self / manager / peer /
  upward / cross_department), linked to issued invitations.

Doctor ops-flags reuse ``feedback_signals`` (new VARCHAR source value —
no schema change needed).

Revision ID: 0079_feedback_phase4
Revises: 0078_feedback_phase3

Rollback:
    ``downgrade()`` drops both tables. Data is not preserved.
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0079_feedback_phase4"
down_revision: str | None = "0078_feedback_phase3"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "review_slates",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("cycle_id", _UUID, sa.ForeignKey("appraisal_cycles.id"), nullable=True),
        sa.Column(
            "subject_employee_id", _UUID, sa.ForeignKey("employees.id"), nullable=False
        ),
        sa.Column("template_id", _UUID, sa.ForeignKey("survey_templates.id"), nullable=False),
        sa.Column("status", sa.String(20), server_default="draft", nullable=False),
        sa.Column("synthesis_draft", sa.Text(), nullable=True),
        sa.Column("synthesis_status", sa.String(10), server_default="none", nullable=False),
        sa.Column("created_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index(
        "ix_review_slates_subject_employee_id", "review_slates", ["subject_employee_id"]
    )

    op.create_table(
        "review_slate_raters",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("slate_id", _UUID, sa.ForeignKey("review_slates.id"), nullable=False),
        sa.Column("rater_employee_id", _UUID, sa.ForeignKey("employees.id"), nullable=False),
        sa.Column("relation", sa.String(20), nullable=False),
        sa.Column(
            "invitation_id", _UUID, sa.ForeignKey("feedback_invitations.id"), nullable=True
        ),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("slate_id", "rater_employee_id", name="uq_review_slate_raters_pair"),
    )
    op.create_index("ix_review_slate_raters_slate_id", "review_slate_raters", ["slate_id"])


def downgrade() -> None:
    op.drop_index("ix_review_slate_raters_slate_id", table_name="review_slate_raters")
    op.drop_table("review_slate_raters")
    op.drop_index("ix_review_slates_subject_employee_id", table_name="review_slates")
    op.drop_table("review_slates")
