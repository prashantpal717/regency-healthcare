"""HR programme Phase 2 — Reimbursements.

Adds expense claims (``reimbursement_claims``) and their line items
(``reimbursement_items``). Money is integer paise; receipts are filename
labels only (DPDP). Portable SQLAlchemy 2 types only. See
``docs/employee-hr-erp-portal-design.md`` §8.
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0050_reimbursement"
down_revision: str | None = "0049_onboarding"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "reimbursement_claims",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("employee_id", _UUID, sa.ForeignKey("employees.id"), nullable=False),
        sa.Column("employee_name", sa.String(160), nullable=False),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=True),
        sa.Column("category", sa.String(16), server_default="other", nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("total_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("approved_paise", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(12), server_default="draft", nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("review_note", sa.Text(), nullable=True),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("payment_ref", sa.String(80), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_reimbursement_claims_employee_id", "reimbursement_claims", ["employee_id"])

    op.create_table(
        "reimbursement_items",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("claim_id", _UUID, sa.ForeignKey("reimbursement_claims.id"), nullable=False),
        sa.Column("expense_date", sa.Date(), nullable=True),
        sa.Column("description", sa.String(200), nullable=False),
        sa.Column("amount_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("receipt_name", sa.String(200), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_reimbursement_items_claim_id", "reimbursement_items", ["claim_id"])


def downgrade() -> None:
    op.drop_index("ix_reimbursement_items_claim_id", table_name="reimbursement_items")
    op.drop_table("reimbursement_items")
    op.drop_index("ix_reimbursement_claims_employee_id", table_name="reimbursement_claims")
    op.drop_table("reimbursement_claims")
