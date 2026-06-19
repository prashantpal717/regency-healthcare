"""Inventory portal Phase 2 — vendors + goods receipt (GRN).

Revision ID: 0055_inventory_vendors_grn
Revises: 0054_inventory_portal_tables
Create Date: 2026-06-19 00:00:00.000000

New tables
~~~~~~~~~~
- ``inventory_vendors``               — supplier master (GSTIN / licence / GLN)
- ``inventory_goods_receipts``        — GRN header (delivery into a store)
- ``inventory_goods_receipt_lines``   — received lines → upsert supply batches

Portable types only; boolean defaults via ``sa.text(...)``.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "0055_inventory_vendors_grn"
down_revision: Union[str, None] = "0054_inventory_portal_tables"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    # ── inventory_vendors ─────────────────────────────────────────────────
    op.create_table(
        "inventory_vendors",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("code", sa.String(40), nullable=False),
        sa.Column("name_en", sa.String(160), nullable=False),
        sa.Column("name_hi", sa.String(160), nullable=True),
        sa.Column("gstin", sa.String(15), nullable=True),
        sa.Column("drug_license_no", sa.String(40), nullable=True),
        sa.Column("gln", sa.String(13), nullable=True),
        sa.Column("contact_person", sa.String(120), nullable=True),
        sa.Column("phone", sa.String(15), nullable=True),
        sa.Column("email", sa.String(120), nullable=True),
        sa.Column("address", sa.Text(), nullable=True),
        sa.Column("lead_time_days", sa.Integer(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("code", name="uq_inventory_vendors_code"),
    )
    op.create_index("ix_inventory_vendors_code", "inventory_vendors", ["code"])
    op.create_index("ix_inventory_vendors_name_en", "inventory_vendors", ["name_en"])

    # ── inventory_goods_receipts ──────────────────────────────────────────
    op.create_table(
        "inventory_goods_receipts",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("grn_number", sa.String(30), nullable=False),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=False),
        sa.Column("store_id", _UUID, sa.ForeignKey("inventory_stores.id"), nullable=False),
        sa.Column("vendor_id", _UUID, sa.ForeignKey("inventory_vendors.id"), nullable=True),
        sa.Column("invoice_number", sa.String(60), nullable=True),
        sa.Column("invoice_date", sa.Date(), nullable=True),
        sa.Column("status", sa.String(20), server_default="received", nullable=False),
        sa.Column("total_value_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("received_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("grn_number", name="uq_inventory_goods_receipts_number"),
    )
    op.create_index("ix_inventory_goods_receipts_grn_number", "inventory_goods_receipts", ["grn_number"])
    op.create_index("ix_inventory_goods_receipts_hospital_id", "inventory_goods_receipts", ["hospital_id"])
    op.create_index("ix_inventory_goods_receipts_store_id", "inventory_goods_receipts", ["store_id"])
    op.create_index("ix_inventory_goods_receipts_vendor_id", "inventory_goods_receipts", ["vendor_id"])

    # ── inventory_goods_receipt_lines ─────────────────────────────────────
    op.create_table(
        "inventory_goods_receipt_lines",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("grn_id", _UUID, sa.ForeignKey("inventory_goods_receipts.id"), nullable=False),
        sa.Column("item_id", _UUID, sa.ForeignKey("inventory_items.id"), nullable=False),
        sa.Column("batch_number", sa.String(40), nullable=False),
        sa.Column("mfg_date", sa.Date(), nullable=True),
        sa.Column("expiry_date", sa.Date(), nullable=True),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("cost_price_paise", sa.Integer(), nullable=True),
        sa.Column("mrp_paise", sa.Integer(), nullable=True),
        sa.Column("supply_batch_id", _UUID, sa.ForeignKey("inventory_supply_batches.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_inventory_goods_receipt_lines_grn_id", "inventory_goods_receipt_lines", ["grn_id"])
    op.create_index("ix_inventory_goods_receipt_lines_item_id", "inventory_goods_receipt_lines", ["item_id"])


def downgrade() -> None:
    op.drop_table("inventory_goods_receipt_lines")
    op.drop_table("inventory_goods_receipts")
    op.drop_table("inventory_vendors")
