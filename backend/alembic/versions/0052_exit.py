"""HR programme Phase 2 — Exit + auto-FnF.

Adds exit cases (``exit_cases``, with the FnF settlement snapshot in paise) and
their clearance checklist (``exit_clearance_items``). Portable SQLAlchemy 2
types only. See ``docs/employee-hr-erp-portal-design.md`` §8.
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0052_exit"
down_revision: str | None = "0051_loan"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "exit_cases",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("employee_id", _UUID, sa.ForeignKey("employees.id"), nullable=False),
        sa.Column("employee_name", sa.String(160), nullable=False),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=True),
        sa.Column("exit_type", sa.String(16), server_default="resignation", nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("notice_date", sa.Date(), nullable=True),
        sa.Column("last_working_day", sa.Date(), nullable=True),
        sa.Column("status", sa.String(12), server_default="initiated", nullable=False),
        sa.Column("assigned_hr_id", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("settlement_status", sa.String(12), server_default="pending", nullable=False),
        sa.Column("final_salary_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("leave_encashment_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("gratuity_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("bonus_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("reimbursement_payable_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("loan_recovery_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("notice_recovery_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("other_deduction_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("gross_settlement_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("net_settlement_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("settlement_note", sa.Text(), nullable=True),
        sa.Column("settled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_exit_cases_employee_id", "exit_cases", ["employee_id"])

    op.create_table(
        "exit_clearance_items",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("exit_case_id", _UUID, sa.ForeignKey("exit_cases.id"), nullable=False),
        sa.Column("department", sa.String(80), nullable=False),
        sa.Column("status", sa.String(12), server_default="pending", nullable=False),
        sa.Column("note", sa.Text(), nullable=True),
        sa.Column("cleared_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("order_index", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_exit_clearance_items_exit_case_id", "exit_clearance_items", ["exit_case_id"])


def downgrade() -> None:
    op.drop_index("ix_exit_clearance_items_exit_case_id", table_name="exit_clearance_items")
    op.drop_table("exit_clearance_items")
    op.drop_index("ix_exit_cases_employee_id", table_name="exit_cases")
    op.drop_table("exit_cases")
