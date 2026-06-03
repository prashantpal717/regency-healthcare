"""IPD billing + packages — account_type/admit dates, nullable payment invoice,
packages + package_items.

Epic E5. IPD accrual bills live on a BillingAccount tagged ``account_type=ipd``
with admit/discharge stamps; deposits (advances) are account-level payments,
so ``payments.invoice_id`` becomes nullable. Packages are fixed-price bundles.

All money columns are integer paise (E1). ``tenant_id`` defaulted in the ORM.

Revision ID: 0019_ipd_and_packages
Revises: 0018_billing_accounts_charges
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0019_ipd_and_packages"
down_revision = "0018_billing_accounts_charges"
branch_labels = None
depends_on = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    # IPD fields on billing accounts.
    with op.batch_alter_table("billing_accounts") as batch_op:
        batch_op.add_column(
            sa.Column("account_type", sa.String(12), server_default="opd", nullable=False)
        )
        batch_op.add_column(sa.Column("admitted_at", sa.DateTime(timezone=True), nullable=True))
        batch_op.add_column(sa.Column("discharged_at", sa.DateTime(timezone=True), nullable=True))

    # Deposits are account-level payments (no invoice yet) → relax NOT NULL.
    with op.batch_alter_table("payments") as batch_op:
        batch_op.alter_column("invoice_id", existing_type=_UUID, nullable=True)

    op.create_table(
        "packages",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("tenant_id", _UUID, nullable=False),
        sa.Column("code", sa.String(40), nullable=False),
        sa.Column("name_en", sa.String(160), nullable=False),
        sa.Column("name_hi", sa.String(160), nullable=True),
        sa.Column("category", sa.String(20), nullable=False),
        sa.Column("price_paise", sa.Integer(), nullable=False),
        sa.Column("gst_rate", sa.Float(), server_default="0", nullable=False),
        sa.Column("is_taxable", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("description", sa.String(500), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("code", name="uq_packages_code"),
    )
    op.create_index("ix_packages_tenant_id", "packages", ["tenant_id"])
    op.create_index("ix_packages_code", "packages", ["code"])

    op.create_table(
        "package_items",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("tenant_id", _UUID, nullable=False),
        sa.Column("package_id", _UUID, sa.ForeignKey("packages.id"), nullable=False),
        sa.Column("tariff_id", _UUID, sa.ForeignKey("tariffs.id"), nullable=True),
        sa.Column("description", sa.String(255), nullable=False),
        sa.Column("quantity", sa.Integer(), server_default="1", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_package_items_package_id", "package_items", ["package_id"])


def downgrade() -> None:
    op.drop_table("package_items")
    op.drop_table("packages")
    with op.batch_alter_table("payments") as batch_op:
        batch_op.alter_column("invoice_id", existing_type=_UUID, nullable=False)
    with op.batch_alter_table("billing_accounts") as batch_op:
        batch_op.drop_column("discharged_at")
        batch_op.drop_column("admitted_at")
        batch_op.drop_column("account_type")
