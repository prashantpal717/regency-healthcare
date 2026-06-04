"""Lab L2-A — analyzer-result landing table.

Revision ID: 0023_lab_analyzer
Revises: 0022_lab_report_order_item
Create Date: 2026-06-04 09:00:00.000000

Adds ``analyzer_results`` — the landing table for inbound HL7/ASTM (or
simulated) machine messages. The ingest service parses the raw payload,
matches the barcode to a specimen/order, and populates structured results.

Portable types only; enum columns stored as VARCHAR (native_enum=False).
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "0023_lab_analyzer"
down_revision: Union[str, None] = "0022_lab_report_order_item"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "analyzer_results",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("worklist_id", _UUID, sa.ForeignKey("lab_worklists.id"), nullable=True),
        sa.Column("barcode", sa.String(64), nullable=False),
        sa.Column("protocol", sa.String(20), server_default="simulator", nullable=False),
        sa.Column("analyzer_name", sa.String(120), nullable=True),
        sa.Column("raw_payload", sa.JSON(), server_default="{}", nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("matched_order_id", _UUID, sa.ForeignKey("lab_orders.id"), nullable=True),
        sa.Column("status", sa.String(20), server_default="pending", nullable=False),
        sa.Column("result_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("message", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_analyzer_results_barcode", "analyzer_results", ["barcode"])
    op.create_index("ix_analyzer_results_status", "analyzer_results", ["status"])


def downgrade() -> None:
    op.drop_table("analyzer_results")
