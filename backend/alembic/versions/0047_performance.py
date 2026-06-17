"""HR programme Phase 2 — Performance / PMS (appraisals).

Adds the appraisal cycle (``appraisal_cycles``), per-employee appraisals
(``appraisals``, with the AI-summary HITL draft) and their goals/KRAs
(``appraisal_goals``). Completed appraisals feed the NABH HRM appraisal
evidence element (A3). Portable SQLAlchemy 2 types only; ratings on a 1–5 scale.
See ``docs/employee-hr-erp-portal-design.md`` §8.
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0047_performance"
down_revision: str | None = "0046_payroll_anomaly"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "appraisal_cycles",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("period_label", sa.String(40), nullable=True),
        sa.Column("status", sa.String(10), server_default="draft", nullable=False),
        sa.Column("starts_on", sa.Date(), nullable=True),
        sa.Column("ends_on", sa.Date(), nullable=True),
        sa.Column("created_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "appraisals",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("cycle_id", _UUID, sa.ForeignKey("appraisal_cycles.id"), nullable=False),
        sa.Column("employee_id", _UUID, sa.ForeignKey("employees.id"), nullable=False),
        sa.Column("employee_name", sa.String(160), nullable=False),
        sa.Column("manager_id", _UUID, sa.ForeignKey("employees.id"), nullable=True),
        sa.Column("status", sa.String(20), server_default="self_review", nullable=False),
        sa.Column("self_rating", sa.Float(), nullable=True),
        sa.Column("self_comments", sa.Text(), nullable=True),
        sa.Column("self_submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("manager_rating", sa.Float(), nullable=True),
        sa.Column("manager_comments", sa.Text(), nullable=True),
        sa.Column("overall_rating", sa.Float(), nullable=True),
        sa.Column("reviewed_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("finalized_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ai_summary_draft", sa.Text(), nullable=True),
        sa.Column("ai_summary_status", sa.String(12), server_default="none", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_appraisals_cycle_id", "appraisals", ["cycle_id"])
    op.create_index("ix_appraisals_employee_id", "appraisals", ["employee_id"])

    op.create_table(
        "appraisal_goals",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("appraisal_id", _UUID, sa.ForeignKey("appraisals.id"), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("weight", sa.Float(), server_default="1", nullable=False),
        sa.Column("self_rating", sa.Float(), nullable=True),
        sa.Column("manager_rating", sa.Float(), nullable=True),
        sa.Column("comments", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_appraisal_goals_appraisal_id", "appraisal_goals", ["appraisal_id"])


def downgrade() -> None:
    op.drop_index("ix_appraisal_goals_appraisal_id", table_name="appraisal_goals")
    op.drop_table("appraisal_goals")
    op.drop_index("ix_appraisals_employee_id", table_name="appraisals")
    op.drop_index("ix_appraisals_cycle_id", table_name="appraisals")
    op.drop_table("appraisals")
    op.drop_table("appraisal_cycles")
