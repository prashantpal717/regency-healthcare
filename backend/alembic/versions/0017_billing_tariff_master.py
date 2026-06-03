"""Billing catalogue — rate_plans, tariffs, tariff_rates, payers.

Epic E2 of the Billing & Payments programme. Introduces the single source
of truth for prices: a payer-aware, GST-tagged tariff master.

All money columns are integer paise (E1 invariant). Every row carries a
``tenant_id`` (single-tenant default for now — locked decision #1). Boolean
defaults use ``sa.text("true")`` / ``sa.text("false")`` per the 0001 lesson.

Revision ID: 0017_billing_tariff_master
Revises: 0016_money_to_paise
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0017_billing_tariff_master"
down_revision = "0016_money_to_paise"
branch_labels = None
depends_on = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "rate_plans",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("tenant_id", _UUID, nullable=False),
        sa.Column("code", sa.String(40), nullable=False),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("description", sa.String(300), nullable=True),
        sa.Column("is_default", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("code", name="uq_rate_plans_code"),
    )
    op.create_index("ix_rate_plans_tenant_id", "rate_plans", ["tenant_id"])
    op.create_index("ix_rate_plans_code", "rate_plans", ["code"])

    op.create_table(
        "tariffs",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("tenant_id", _UUID, nullable=False),
        sa.Column("code", sa.String(40), nullable=False),
        sa.Column("name_en", sa.String(160), nullable=False),
        sa.Column("name_hi", sa.String(160), nullable=True),
        sa.Column("category", sa.String(20), nullable=False),
        sa.Column("base_price_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("hsn_sac", sa.String(10), nullable=True),
        sa.Column("gst_rate", sa.Float(), server_default="0", nullable=False),
        sa.Column("is_taxable", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("code", name="uq_tariffs_code"),
    )
    op.create_index("ix_tariffs_tenant_id", "tariffs", ["tenant_id"])
    op.create_index("ix_tariffs_code", "tariffs", ["code"])
    op.create_index("ix_tariffs_category", "tariffs", ["category"])

    op.create_table(
        "tariff_rates",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("tenant_id", _UUID, nullable=False),
        sa.Column("rate_plan_id", _UUID, sa.ForeignKey("rate_plans.id"), nullable=False),
        sa.Column("tariff_id", _UUID, sa.ForeignKey("tariffs.id"), nullable=False),
        sa.Column("price_paise", sa.Integer(), nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("effective_to", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_tariff_rates_tenant_id", "tariff_rates", ["tenant_id"])
    op.create_index("ix_tariff_rates_rate_plan_id", "tariff_rates", ["rate_plan_id"])
    op.create_index("ix_tariff_rates_tariff_id", "tariff_rates", ["tariff_id"])

    op.create_table(
        "payers",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("tenant_id", _UUID, nullable=False),
        sa.Column("code", sa.String(40), nullable=False),
        sa.Column("type", sa.String(20), nullable=False),
        sa.Column("name", sa.String(160), nullable=False),
        sa.Column("rate_plan_id", _UUID, sa.ForeignKey("rate_plans.id"), nullable=True),
        sa.Column("credit_terms_days", sa.Integer(), nullable=True),
        sa.Column("contact_person", sa.String(120), nullable=True),
        sa.Column("contact_phone", sa.String(15), nullable=True),
        sa.Column("contact_email", sa.String(160), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("code", name="uq_payers_code"),
    )
    op.create_index("ix_payers_tenant_id", "payers", ["tenant_id"])
    op.create_index("ix_payers_code", "payers", ["code"])
    op.create_index("ix_payers_type", "payers", ["type"])


def downgrade() -> None:
    op.drop_table("payers")
    op.drop_table("tariff_rates")
    op.drop_table("tariffs")
    op.drop_table("rate_plans")
