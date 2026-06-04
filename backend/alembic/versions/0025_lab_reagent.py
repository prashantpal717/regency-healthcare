"""Lab L3-B — reagent-lot tracking.

Revision ID: 0025_lab_reagent
Revises: 0024_lab_qc
Create Date: 2026-06-04 12:00:00.000000

Adds ``reagent_lots`` — consumable traceability (lot, quantity, expiry,
analyte) for NABL, with FEFO-style near-expiry / low-stock signals.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "0025_lab_reagent"
down_revision: Union[str, None] = "0024_lab_qc"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "reagent_lots",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=True),
        sa.Column("test_id", _UUID, sa.ForeignKey("test_catalog.id"), nullable=True),
        sa.Column("name", sa.String(120), nullable=False),
        sa.Column("lot_number", sa.String(40), nullable=False),
        sa.Column("vendor", sa.String(120), nullable=True),
        sa.Column("unit", sa.String(30), nullable=True),
        sa.Column("quantity_on_hand", sa.Integer(), server_default="0", nullable=False),
        sa.Column("reorder_level", sa.Integer(), server_default="5", nullable=False),
        sa.Column("received_date", sa.Date(), nullable=True),
        sa.Column("expiry_date", sa.Date(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_reagent_lots_lot_number", "reagent_lots", ["lot_number"])
    op.create_index("ix_reagent_lots_expiry_date", "reagent_lots", ["expiry_date"])


def downgrade() -> None:
    op.drop_table("reagent_lots")
