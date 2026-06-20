"""Inventory portal Phase 6 — AI demand forecasts (HITL).

Revision ID: 0059_inventory_forecasts
Revises: 0058_inventory_compliance
Create Date: 2026-06-20 06:00:00.000000

New table
~~~~~~~~~
- ``inventory_demand_forecasts`` — AI-assisted reorder suggestions, gated by
  a human accept/dismiss (accept raises a draft requisition; never orders).

Analytics + CSV exports + the at-risk digest are read-only (derived from
existing tables) and need no schema change.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "0059_inventory_forecasts"
down_revision: Union[str, None] = "0058_inventory_compliance"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "inventory_demand_forecasts",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=False),
        sa.Column("item_id", _UUID, sa.ForeignKey("inventory_items.id"), nullable=False),
        sa.Column("window_days", sa.Integer(), server_default="90", nullable=False),
        sa.Column("total_out", sa.Integer(), server_default="0", nullable=False),
        sa.Column("avg_daily_use", sa.Float(), server_default="0", nullable=False),
        sa.Column("on_hand", sa.Integer(), server_default="0", nullable=False),
        sa.Column("lead_time_days", sa.Integer(), server_default="7", nullable=False),
        sa.Column("suggested_order_qty", sa.Integer(), server_default="0", nullable=False),
        sa.Column("rationale", sa.Text(), nullable=True),
        sa.Column("status", sa.String(20), server_default="pending", nullable=False),
        sa.Column("created_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("decided_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("requisition_id", _UUID, sa.ForeignKey("inventory_purchase_requisitions.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_inventory_demand_forecasts_hospital_id", "inventory_demand_forecasts", ["hospital_id"])
    op.create_index("ix_inventory_demand_forecasts_item_id", "inventory_demand_forecasts", ["item_id"])


def downgrade() -> None:
    op.drop_table("inventory_demand_forecasts")
