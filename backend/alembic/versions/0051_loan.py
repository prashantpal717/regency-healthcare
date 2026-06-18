"""HR programme Phase 2 — Loans.

Adds employee loans (``employee_loans``) and their EMI schedule
(``loan_repayments``). Money is integer paise; interest is a simple flat rate.
Portable SQLAlchemy 2 types only. See ``docs/employee-hr-erp-portal-design.md`` §8.
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0051_loan"
down_revision: str | None = "0050_reimbursement"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "employee_loans",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("employee_id", _UUID, sa.ForeignKey("employees.id"), nullable=False),
        sa.Column("employee_name", sa.String(160), nullable=False),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=True),
        sa.Column("loan_type", sa.String(16), server_default="salary_advance", nullable=False),
        sa.Column("principal_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("interest_rate", sa.Float(), server_default="0", nullable=False),
        sa.Column("tenure_months", sa.Integer(), server_default="1", nullable=False),
        sa.Column("emi_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("total_payable_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("outstanding_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("status", sa.String(12), server_default="requested", nullable=False),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column("approved_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("disbursed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_employee_loans_employee_id", "employee_loans", ["employee_id"])

    op.create_table(
        "loan_repayments",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("loan_id", _UUID, sa.ForeignKey("employee_loans.id"), nullable=False),
        sa.Column("installment_no", sa.Integer(), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("amount_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("status", sa.String(12), server_default="scheduled", nullable=False),
        sa.Column("paid_on", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_loan_repayments_loan_id", "loan_repayments", ["loan_id"])


def downgrade() -> None:
    op.drop_index("ix_loan_repayments_loan_id", table_name="loan_repayments")
    op.drop_table("loan_repayments")
    op.drop_index("ix_employee_loans_employee_id", table_name="employee_loans")
    op.drop_table("employee_loans")
