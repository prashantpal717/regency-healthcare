"""Lab L3-C — home-collection + referral/send-out columns.

Revision ID: 0026_lab_outreach
Revises: 0025_lab_reagent
Create Date: 2026-06-04 13:00:00.000000

- ``lab_orders``: ``collection_type`` (lab/home), ``home_address``,
  ``scheduled_at`` (home-collection slot).
- ``lab_order_items``: ``referred_to`` (external lab name for send-outs).

All nullable / defaulted so existing rows stay valid. Plain ``add_column``
(no FK) — SQLite-batch-safe.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "0026_lab_outreach"
down_revision: Union[str, None] = "0025_lab_reagent"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    with op.batch_alter_table("lab_orders") as batch:
        batch.add_column(sa.Column("collection_type", sa.String(10), server_default="lab", nullable=False))
        batch.add_column(sa.Column("home_address", sa.Text(), nullable=True))
        batch.add_column(sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=True))
    with op.batch_alter_table("lab_order_items") as batch:
        batch.add_column(sa.Column("referred_to", sa.String(120), nullable=True))


def downgrade() -> None:
    with op.batch_alter_table("lab_order_items") as batch:
        batch.drop_column("referred_to")
    with op.batch_alter_table("lab_orders") as batch:
        batch.drop_column("scheduled_at")
        batch.drop_column("home_address")
        batch.drop_column("collection_type")
