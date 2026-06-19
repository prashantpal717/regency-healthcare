"""Inventory portal Phase 4 — purchase requisitions, POs, vendor returns.

Revision ID: 0057_inventory_purchasing
Revises: 0056_inventory_indents_counts
Create Date: 2026-06-19 18:00:00.000000

New tables
~~~~~~~~~~
- ``inventory_purchase_orders`` / ``..._lines``        — POs to vendors
- ``inventory_purchase_requisitions`` / ``..._lines``  — intent to procure
- ``inventory_vendor_returns`` / ``..._lines``         — returns (debit note)

Schema change
~~~~~~~~~~~~~
- ``inventory_goods_receipts`` gains ``po_id`` so receiving can fulfil a PO.

Portable types only; ``po_id`` added as a plain column (no batch ALTER) so
the migration runs identically on Postgres and SQLite.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "0057_inventory_purchasing"
down_revision: Union[str, None] = "0056_inventory_indents_counts"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    # ── inventory_purchase_orders ─────────────────────────────────────────
    op.create_table(
        "inventory_purchase_orders",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("po_number", sa.String(30), nullable=False),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=False),
        sa.Column("store_id", _UUID, sa.ForeignKey("inventory_stores.id"), nullable=False),
        sa.Column("vendor_id", _UUID, sa.ForeignKey("inventory_vendors.id"), nullable=False),
        sa.Column("status", sa.String(20), server_default="draft", nullable=False),
        sa.Column("expected_date", sa.Date(), nullable=True),
        sa.Column("total_value_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("raised_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("approved_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("po_number", name="uq_inventory_purchase_orders_number"),
    )
    op.create_index("ix_inventory_purchase_orders_po_number", "inventory_purchase_orders", ["po_number"])
    op.create_index("ix_inventory_purchase_orders_hospital_id", "inventory_purchase_orders", ["hospital_id"])
    op.create_index("ix_inventory_purchase_orders_vendor_id", "inventory_purchase_orders", ["vendor_id"])
    op.create_index("ix_inventory_purchase_orders_store_id", "inventory_purchase_orders", ["store_id"])

    op.create_table(
        "inventory_purchase_order_lines",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("po_id", _UUID, sa.ForeignKey("inventory_purchase_orders.id"), nullable=False),
        sa.Column("item_id", _UUID, sa.ForeignKey("inventory_items.id"), nullable=False),
        sa.Column("quantity_ordered", sa.Integer(), nullable=False),
        sa.Column("quantity_received", sa.Integer(), server_default="0", nullable=False),
        sa.Column("unit_cost_paise", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_inventory_purchase_order_lines_po_id", "inventory_purchase_order_lines", ["po_id"])
    op.create_index("ix_inventory_purchase_order_lines_item_id", "inventory_purchase_order_lines", ["item_id"])

    # ── inventory_purchase_requisitions ───────────────────────────────────
    op.create_table(
        "inventory_purchase_requisitions",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("requisition_number", sa.String(30), nullable=False),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=False),
        sa.Column("store_id", _UUID, sa.ForeignKey("inventory_stores.id"), nullable=False),
        sa.Column("status", sa.String(20), server_default="pending", nullable=False),
        sa.Column("raised_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("approved_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("po_id", _UUID, sa.ForeignKey("inventory_purchase_orders.id"), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("requisition_number", name="uq_inventory_purchase_requisitions_number"),
    )
    op.create_index("ix_inventory_purchase_requisitions_requisition_number", "inventory_purchase_requisitions", ["requisition_number"])
    op.create_index("ix_inventory_purchase_requisitions_hospital_id", "inventory_purchase_requisitions", ["hospital_id"])
    op.create_index("ix_inventory_purchase_requisitions_store_id", "inventory_purchase_requisitions", ["store_id"])

    op.create_table(
        "inventory_purchase_requisition_lines",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("requisition_id", _UUID, sa.ForeignKey("inventory_purchase_requisitions.id"), nullable=False),
        sa.Column("item_id", _UUID, sa.ForeignKey("inventory_items.id"), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("suggested_vendor_id", _UUID, sa.ForeignKey("inventory_vendors.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_inventory_purchase_requisition_lines_requisition_id", "inventory_purchase_requisition_lines", ["requisition_id"])
    op.create_index("ix_inventory_purchase_requisition_lines_item_id", "inventory_purchase_requisition_lines", ["item_id"])

    # ── inventory_vendor_returns ──────────────────────────────────────────
    op.create_table(
        "inventory_vendor_returns",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("return_number", sa.String(30), nullable=False),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=False),
        sa.Column("store_id", _UUID, sa.ForeignKey("inventory_stores.id"), nullable=False),
        sa.Column("vendor_id", _UUID, sa.ForeignKey("inventory_vendors.id"), nullable=True),
        sa.Column("reason", sa.String(20), server_default="other", nullable=False),
        sa.Column("total_value_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("return_number", name="uq_inventory_vendor_returns_number"),
    )
    op.create_index("ix_inventory_vendor_returns_return_number", "inventory_vendor_returns", ["return_number"])
    op.create_index("ix_inventory_vendor_returns_hospital_id", "inventory_vendor_returns", ["hospital_id"])
    op.create_index("ix_inventory_vendor_returns_store_id", "inventory_vendor_returns", ["store_id"])
    op.create_index("ix_inventory_vendor_returns_vendor_id", "inventory_vendor_returns", ["vendor_id"])

    op.create_table(
        "inventory_vendor_return_lines",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("return_id", _UUID, sa.ForeignKey("inventory_vendor_returns.id"), nullable=False),
        sa.Column("item_id", _UUID, sa.ForeignKey("inventory_items.id"), nullable=False),
        sa.Column("batch_id", _UUID, sa.ForeignKey("inventory_supply_batches.id"), nullable=True),
        sa.Column("quantity", sa.Integer(), nullable=False),
        sa.Column("unit_cost_paise", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_inventory_vendor_return_lines_return_id", "inventory_vendor_return_lines", ["return_id"])
    op.create_index("ix_inventory_vendor_return_lines_item_id", "inventory_vendor_return_lines", ["item_id"])

    # ── inventory_goods_receipts.po_id (plain column — portable ALTER) ─────
    op.add_column("inventory_goods_receipts", sa.Column("po_id", _UUID, nullable=True))
    op.create_index("ix_inventory_goods_receipts_po_id", "inventory_goods_receipts", ["po_id"])


def downgrade() -> None:
    op.drop_index("ix_inventory_goods_receipts_po_id", table_name="inventory_goods_receipts")
    with op.batch_alter_table("inventory_goods_receipts") as batch:
        batch.drop_column("po_id")
    op.drop_table("inventory_vendor_return_lines")
    op.drop_table("inventory_vendor_returns")
    op.drop_table("inventory_purchase_requisition_lines")
    op.drop_table("inventory_purchase_requisitions")
    op.drop_table("inventory_purchase_order_lines")
    op.drop_table("inventory_purchase_orders")
