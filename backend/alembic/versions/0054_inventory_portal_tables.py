"""Inventory portal — item master, store hierarchy, batch-level stock.

Revision ID: 0054_inventory_portal_tables
Revises: 0053_attrition
Create Date: 2026-06-18 00:00:00.000000

What this migration does
------------------------
Adds the Phase 1 data foundation for the Inventory portal — the general
(non-drug) supply chain. Drug stock stays in the pharmacy tables; nothing
here touches ``drug_master`` / ``inventory_batches``.

New tables
~~~~~~~~~~
- ``inventory_items``           — SKU master for non-drug supplies
- ``inventory_stores``          — per-hospital store hierarchy (central →
                                  sub-store → ward), self-referential
- ``inventory_supply_batches``  — one physical lot of one item in one store
                                  (the atomic stock row; FEFO + recall base)

Portable types only — runs identically on Postgres (prod) and SQLite
(tests). Boolean defaults use ``sa.text("true")`` / ``sa.text("false")``.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "0054_inventory_portal_tables"
down_revision: Union[str, None] = "0053_attrition"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Portable UUID type — matches every other migration in this project.
_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    # ── inventory_items ───────────────────────────────────────────────────
    op.create_table(
        "inventory_items",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("item_code", sa.String(40), nullable=False),
        sa.Column("barcode", sa.String(64), nullable=True),
        sa.Column("name_en", sa.String(200), nullable=False),
        sa.Column("name_hi", sa.String(200), nullable=True),
        sa.Column("category", sa.String(20), nullable=False),
        sa.Column("uom", sa.String(20), server_default="piece", nullable=False),
        sa.Column("pack_size", sa.Integer(), server_default="1", nullable=False),
        sa.Column("hsn_code", sa.String(12), nullable=True),
        sa.Column("gst_rate", sa.Integer(), server_default="12", nullable=False),
        sa.Column("reorder_point", sa.Integer(), server_default="0", nullable=False),
        sa.Column("min_stock", sa.Integer(), server_default="0", nullable=False),
        sa.Column("max_stock", sa.Integer(), nullable=True),
        sa.Column("par_level", sa.Integer(), nullable=True),
        sa.Column("abc_class", sa.String(1), nullable=True),
        sa.Column("is_cold_chain", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("is_controlled", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("track_expiry", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("default_cost_paise", sa.Integer(), nullable=True),
        sa.Column("manufacturer", sa.String(120), nullable=True),
        sa.Column("description_en", sa.Text(), nullable=True),
        sa.Column("status", sa.String(20), server_default="active", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("item_code", name="uq_inventory_items_code"),
        sa.UniqueConstraint("barcode", name="uq_inventory_items_barcode"),
    )
    op.create_index("ix_inventory_items_item_code", "inventory_items", ["item_code"])
    op.create_index("ix_inventory_items_name_en", "inventory_items", ["name_en"])
    op.create_index("ix_inventory_items_category", "inventory_items", ["category"])

    # ── inventory_stores ──────────────────────────────────────────────────
    op.create_table(
        "inventory_stores",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=False),
        sa.Column("code", sa.String(40), nullable=False),
        sa.Column("name_en", sa.String(120), nullable=False),
        sa.Column("name_hi", sa.String(120), nullable=True),
        sa.Column("store_type", sa.String(20), server_default="central", nullable=False),
        sa.Column("parent_store_id", _UUID, sa.ForeignKey("inventory_stores.id"), nullable=True),
        sa.Column("location_desc", sa.String(200), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("hospital_id", "code", name="uq_inventory_stores_hospital_code"),
    )
    op.create_index("ix_inventory_stores_hospital_id", "inventory_stores", ["hospital_id"])
    op.create_index("ix_inventory_stores_parent_store_id", "inventory_stores", ["parent_store_id"])

    # ── inventory_supply_batches ──────────────────────────────────────────
    op.create_table(
        "inventory_supply_batches",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("item_id", _UUID, sa.ForeignKey("inventory_items.id"), nullable=False),
        sa.Column("store_id", _UUID, sa.ForeignKey("inventory_stores.id"), nullable=False),
        sa.Column("batch_number", sa.String(40), nullable=False),
        sa.Column("mfg_date", sa.Date(), nullable=True),
        sa.Column("expiry_date", sa.Date(), nullable=True),
        sa.Column("quantity_available", sa.Integer(), server_default="0", nullable=False),
        sa.Column("quantity_reserved", sa.Integer(), server_default="0", nullable=False),
        sa.Column("cost_price_paise", sa.Integer(), nullable=True),
        sa.Column("mrp_paise", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(20), server_default="active", nullable=False),
        sa.Column("vendor_name", sa.String(120), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint(
            "item_id", "store_id", "batch_number",
            name="uq_inventory_supply_batches_item_store_batch",
        ),
    )
    op.create_index("ix_inventory_supply_batches_item_id", "inventory_supply_batches", ["item_id"])
    op.create_index("ix_inventory_supply_batches_store_id", "inventory_supply_batches", ["store_id"])
    op.create_index("ix_inventory_supply_batches_expiry_date", "inventory_supply_batches", ["expiry_date"])


def downgrade() -> None:
    op.drop_table("inventory_supply_batches")
    op.drop_table("inventory_stores")
    op.drop_table("inventory_items")
