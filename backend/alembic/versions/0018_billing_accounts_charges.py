"""Billing accrual ledger — billing_accounts + charges (+ invoice/payment links).

Epic E3. Introduces the accrual model: modules post charges to a
billing_account; invoices are generated from accounts. Adds nullable
``account_id`` links on invoices and payments.

All money columns are integer paise (E1). ``tenant_id`` defaulted in the
ORM (decision #1). Boolean defaults use ``sa.text(...)`` per the 0001 lesson.

Revision ID: 0018_billing_accounts_charges
Revises: 0017_billing_tariff_master
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0018_billing_accounts_charges"
down_revision = "0017_billing_tariff_master"
branch_labels = None
depends_on = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "billing_accounts",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("tenant_id", _UUID, nullable=False),
        sa.Column("account_number", sa.String(40), nullable=True),
        sa.Column("patient_id", _UUID, sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("appointment_id", _UUID, sa.ForeignKey("appointments.id"), nullable=True),
        sa.Column("encounter_id", _UUID, sa.ForeignKey("encounters.id"), nullable=True),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=True),
        sa.Column("payer_id", _UUID, sa.ForeignKey("payers.id"), nullable=True),
        sa.Column("rate_plan_id", _UUID, sa.ForeignKey("rate_plans.id"), nullable=True),
        sa.Column("status", sa.String(20), server_default="open", nullable=False),
        sa.Column("advance_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("account_number", name="uq_billing_accounts_number"),
    )
    op.create_index("ix_billing_accounts_tenant_id", "billing_accounts", ["tenant_id"])
    op.create_index("ix_billing_accounts_patient_id", "billing_accounts", ["patient_id"])
    op.create_index("ix_billing_accounts_appointment_id", "billing_accounts", ["appointment_id"])
    op.create_index("ix_billing_accounts_encounter_id", "billing_accounts", ["encounter_id"])
    op.create_index("ix_billing_accounts_status", "billing_accounts", ["status"])

    op.create_table(
        "charges",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("tenant_id", _UUID, nullable=False),
        sa.Column("account_id", _UUID, sa.ForeignKey("billing_accounts.id"), nullable=False),
        sa.Column("tariff_id", _UUID, sa.ForeignKey("tariffs.id"), nullable=True),
        sa.Column("source", sa.String(20), nullable=False),
        sa.Column("description", sa.String(255), nullable=False),
        sa.Column("description_hi", sa.String(255), nullable=True),
        sa.Column("category", sa.String(20), nullable=False),
        sa.Column("quantity", sa.Integer(), server_default="1", nullable=False),
        sa.Column("unit_price_paise", sa.Integer(), nullable=False),
        sa.Column("discount_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("gst_rate", sa.Float(), server_default="0", nullable=False),
        sa.Column("gst_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("total_paise", sa.Integer(), nullable=False),
        sa.Column("invoice_id", _UUID, sa.ForeignKey("invoices.id"), nullable=True),
        sa.Column("posted_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("is_reversed", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("reversed_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("reversed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_charges_tenant_id", "charges", ["tenant_id"])
    op.create_index("ix_charges_account_id", "charges", ["account_id"])
    op.create_index("ix_charges_source", "charges", ["source"])
    op.create_index("ix_charges_invoice_id", "charges", ["invoice_id"])

    with op.batch_alter_table("invoices") as batch_op:
        batch_op.add_column(sa.Column("account_id", _UUID, nullable=True))
        batch_op.create_index("ix_invoices_account_id", ["account_id"])
        batch_op.create_foreign_key(
            "fk_invoices_account_id", "billing_accounts", ["account_id"], ["id"]
        )

    with op.batch_alter_table("payments") as batch_op:
        batch_op.add_column(sa.Column("account_id", _UUID, nullable=True))
        batch_op.create_index("ix_payments_account_id", ["account_id"])
        batch_op.create_foreign_key(
            "fk_payments_account_id", "billing_accounts", ["account_id"], ["id"]
        )


def downgrade() -> None:
    with op.batch_alter_table("payments") as batch_op:
        batch_op.drop_constraint("fk_payments_account_id", type_="foreignkey")
        batch_op.drop_index("ix_payments_account_id")
        batch_op.drop_column("account_id")
    with op.batch_alter_table("invoices") as batch_op:
        batch_op.drop_constraint("fk_invoices_account_id", type_="foreignkey")
        batch_op.drop_index("ix_invoices_account_id")
        batch_op.drop_column("account_id")
    op.drop_table("charges")
    op.drop_table("billing_accounts")
