"""Inventory portal Phase 5 — recall notices + cold-chain excursions.

Revision ID: 0058_inventory_compliance
Revises: 0057_inventory_purchasing
Create Date: 2026-06-20 00:00:00.000000

New tables
~~~~~~~~~~
- ``inventory_recall_notices``          — batch recall + impact snapshot
- ``inventory_cold_chain_excursions``   — temperature excursion register

Multi-tier expiry alerts and the controlled-substance register are read-only
(derived from existing tables) and need no schema change.

Portable types only; boolean/enum defaults via ``sa.text(...)`` / VARCHAR.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "0058_inventory_compliance"
down_revision: Union[str, None] = "0057_inventory_purchasing"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    # ── inventory_recall_notices ──────────────────────────────────────────
    op.create_table(
        "inventory_recall_notices",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("recall_number", sa.String(30), nullable=False),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=True),
        sa.Column("item_id", _UUID, sa.ForeignKey("inventory_items.id"), nullable=True),
        sa.Column("batch_number", sa.String(40), nullable=False),
        sa.Column("recall_class", sa.String(20), server_default="class_ii", nullable=False),
        sa.Column("status", sa.String(20), server_default="open", nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("affected_batch_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("affected_quantity", sa.Integer(), server_default="0", nullable=False),
        sa.Column("initiated_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("recall_number", name="uq_inventory_recall_notices_number"),
    )
    op.create_index("ix_inventory_recall_notices_recall_number", "inventory_recall_notices", ["recall_number"])
    op.create_index("ix_inventory_recall_notices_hospital_id", "inventory_recall_notices", ["hospital_id"])
    op.create_index("ix_inventory_recall_notices_item_id", "inventory_recall_notices", ["item_id"])
    op.create_index("ix_inventory_recall_notices_batch_number", "inventory_recall_notices", ["batch_number"])

    # ── inventory_cold_chain_excursions ───────────────────────────────────
    op.create_table(
        "inventory_cold_chain_excursions",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=False),
        sa.Column("store_id", _UUID, sa.ForeignKey("inventory_stores.id"), nullable=False),
        sa.Column("item_id", _UUID, sa.ForeignKey("inventory_items.id"), nullable=True),
        sa.Column("batch_id", _UUID, sa.ForeignKey("inventory_supply_batches.id"), nullable=True),
        sa.Column("temperature_c", sa.Float(), nullable=False),
        sa.Column("breach_type", sa.String(10), nullable=False),
        sa.Column("duration_minutes", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(20), server_default="open", nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("recorded_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_inventory_cold_chain_excursions_hospital_id", "inventory_cold_chain_excursions", ["hospital_id"])
    op.create_index("ix_inventory_cold_chain_excursions_store_id", "inventory_cold_chain_excursions", ["store_id"])
    op.create_index("ix_inventory_cold_chain_excursions_batch_id", "inventory_cold_chain_excursions", ["batch_id"])


def downgrade() -> None:
    op.drop_table("inventory_cold_chain_excursions")
    op.drop_table("inventory_recall_notices")
