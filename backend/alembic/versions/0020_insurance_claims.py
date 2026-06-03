"""Insurance / TPA claims — insurance_claims + claim_events.

Epic E6. Cashless claim lifecycle against TPA/insurer/corporate/government
payers, with an append-only status history. Money columns are integer paise
(E1); ``tenant_id`` defaulted in the ORM.

Revision ID: 0020_insurance_claims
Revises: 0019_ipd_and_packages
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0020_insurance_claims"
down_revision = "0019_ipd_and_packages"
branch_labels = None
depends_on = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "insurance_claims",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("tenant_id", _UUID, nullable=False),
        sa.Column("account_id", _UUID, sa.ForeignKey("billing_accounts.id"), nullable=False),
        sa.Column("payer_id", _UUID, sa.ForeignKey("payers.id"), nullable=False),
        sa.Column("patient_id", _UUID, sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("claim_number", sa.String(40), nullable=True),
        sa.Column("policy_no", sa.String(60), nullable=True),
        sa.Column("member_id", sa.String(60), nullable=True),
        sa.Column("preauth_no", sa.String(60), nullable=True),
        sa.Column("payer_claim_no", sa.String(60), nullable=True),
        sa.Column("status", sa.String(20), server_default="eligibility", nullable=False),
        sa.Column("claimed_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("approved_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("settled_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("disallowed_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("copay_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("nhcx_payload", sa.JSON(), nullable=True),
        sa.Column("notes", sa.String(500), nullable=True),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("settled_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("claim_number", name="uq_insurance_claims_number"),
    )
    op.create_index("ix_insurance_claims_tenant_id", "insurance_claims", ["tenant_id"])
    op.create_index("ix_insurance_claims_account_id", "insurance_claims", ["account_id"])
    op.create_index("ix_insurance_claims_patient_id", "insurance_claims", ["patient_id"])
    op.create_index("ix_insurance_claims_status", "insurance_claims", ["status"])

    op.create_table(
        "claim_events",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("claim_id", _UUID, sa.ForeignKey("insurance_claims.id"), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("note", sa.String(500), nullable=True),
        sa.Column("actor_id", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_claim_events_claim_id", "claim_events", ["claim_id"])


def downgrade() -> None:
    op.drop_table("claim_events")
    op.drop_table("insurance_claims")
