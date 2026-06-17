"""HR programme Phase 2 — Onboarding.

Adds onboarding cases (``onboarding_cases``) and their checklist tasks
(``onboarding_tasks``). A case converts into an employee on completion
(``employee_id`` back-link). Document tasks store only a filename label, never
the PII value (DPDP). Portable SQLAlchemy 2 types only. See
``docs/employee-hr-erp-portal-design.md`` §8.
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0049_onboarding"
down_revision: str | None = "0048_training"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "onboarding_cases",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("full_name", sa.String(160), nullable=False),
        sa.Column("email", sa.String(160), nullable=True),
        sa.Column("phone", sa.String(15), nullable=True),
        sa.Column("designation_title", sa.String(120), nullable=True),
        sa.Column("department_id", _UUID, sa.ForeignKey("departments.id"), nullable=True),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=False),
        sa.Column("join_date", sa.Date(), nullable=True),
        sa.Column("employment_type", sa.String(20), server_default="full_time", nullable=False),
        sa.Column("status", sa.String(12), server_default="invited", nullable=False),
        sa.Column("assigned_hr_id", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("source_application_id", _UUID, nullable=True),
        sa.Column("employee_id", _UUID, sa.ForeignKey("employees.id"), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_onboarding_cases_hospital_id", "onboarding_cases", ["hospital_id"])

    op.create_table(
        "onboarding_tasks",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("case_id", _UUID, sa.ForeignKey("onboarding_cases.id"), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("category", sa.String(12), server_default="document", nullable=False),
        sa.Column("is_required", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("assignee", sa.String(12), server_default="candidate", nullable=False),
        sa.Column("status", sa.String(12), server_default="pending", nullable=False),
        sa.Column("document_name", sa.String(200), nullable=True),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column("reviewer_id", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("order_index", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_onboarding_tasks_case_id", "onboarding_tasks", ["case_id"])


def downgrade() -> None:
    op.drop_index("ix_onboarding_tasks_case_id", table_name="onboarding_tasks")
    op.drop_table("onboarding_tasks")
    op.drop_index("ix_onboarding_cases_hospital_id", table_name="onboarding_cases")
    op.drop_table("onboarding_cases")
