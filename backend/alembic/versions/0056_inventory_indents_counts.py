"""Inventory portal Phase 3 — indents/transfers + cycle counts.

Revision ID: 0056_inventory_indents_counts
Revises: 0055_inventory_vendors_grn
Create Date: 2026-06-19 12:00:00.000000

New tables
~~~~~~~~~~
- ``inventory_indents``            — requisition header (requesting ↔ source)
- ``inventory_indent_lines``       — requested / approved / issued qty per item
- ``inventory_stock_counts``       — cycle-count header per store
- ``inventory_stock_count_lines``  — system vs counted qty per batch + variance

Portable types only; boolean defaults via ``sa.text(...)``.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "0056_inventory_indents_counts"
down_revision: Union[str, None] = "0055_inventory_vendors_grn"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    # ── inventory_indents ─────────────────────────────────────────────────
    op.create_table(
        "inventory_indents",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("indent_number", sa.String(30), nullable=False),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=False),
        sa.Column("requesting_store_id", _UUID, sa.ForeignKey("inventory_stores.id"), nullable=False),
        sa.Column("source_store_id", _UUID, sa.ForeignKey("inventory_stores.id"), nullable=False),
        sa.Column("status", sa.String(20), server_default="pending", nullable=False),
        sa.Column("priority", sa.String(20), server_default="routine", nullable=False),
        sa.Column("raised_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("approved_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("issued_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("indent_number", name="uq_inventory_indents_number"),
    )
    op.create_index("ix_inventory_indents_indent_number", "inventory_indents", ["indent_number"])
    op.create_index("ix_inventory_indents_hospital_id", "inventory_indents", ["hospital_id"])
    op.create_index("ix_inventory_indents_requesting_store_id", "inventory_indents", ["requesting_store_id"])
    op.create_index("ix_inventory_indents_source_store_id", "inventory_indents", ["source_store_id"])

    # ── inventory_indent_lines ────────────────────────────────────────────
    op.create_table(
        "inventory_indent_lines",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("indent_id", _UUID, sa.ForeignKey("inventory_indents.id"), nullable=False),
        sa.Column("item_id", _UUID, sa.ForeignKey("inventory_items.id"), nullable=False),
        sa.Column("quantity_requested", sa.Integer(), nullable=False),
        sa.Column("quantity_approved", sa.Integer(), nullable=True),
        sa.Column("quantity_issued", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_inventory_indent_lines_indent_id", "inventory_indent_lines", ["indent_id"])
    op.create_index("ix_inventory_indent_lines_item_id", "inventory_indent_lines", ["item_id"])

    # ── inventory_stock_counts ────────────────────────────────────────────
    op.create_table(
        "inventory_stock_counts",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("count_number", sa.String(30), nullable=False),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=False),
        sa.Column("store_id", _UUID, sa.ForeignKey("inventory_stores.id"), nullable=False),
        sa.Column("status", sa.String(20), server_default="in_progress", nullable=False),
        sa.Column("counted_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("count_number", name="uq_inventory_stock_counts_number"),
    )
    op.create_index("ix_inventory_stock_counts_count_number", "inventory_stock_counts", ["count_number"])
    op.create_index("ix_inventory_stock_counts_hospital_id", "inventory_stock_counts", ["hospital_id"])
    op.create_index("ix_inventory_stock_counts_store_id", "inventory_stock_counts", ["store_id"])

    # ── inventory_stock_count_lines ───────────────────────────────────────
    op.create_table(
        "inventory_stock_count_lines",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("count_id", _UUID, sa.ForeignKey("inventory_stock_counts.id"), nullable=False),
        sa.Column("batch_id", _UUID, sa.ForeignKey("inventory_supply_batches.id"), nullable=False),
        sa.Column("item_id", _UUID, sa.ForeignKey("inventory_items.id"), nullable=False),
        sa.Column("system_qty", sa.Integer(), nullable=False),
        sa.Column("counted_qty", sa.Integer(), nullable=True),
        sa.Column("variance", sa.Integer(), nullable=True),
        sa.Column("reason_code", sa.String(40), nullable=True),
        sa.Column("applied", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_inventory_stock_count_lines_count_id", "inventory_stock_count_lines", ["count_id"])
    op.create_index("ix_inventory_stock_count_lines_batch_id", "inventory_stock_count_lines", ["batch_id"])


def downgrade() -> None:
    op.drop_table("inventory_stock_count_lines")
    op.drop_table("inventory_stock_counts")
    op.drop_table("inventory_indent_lines")
    op.drop_table("inventory_indents")
