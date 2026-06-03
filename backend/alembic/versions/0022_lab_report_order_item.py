"""Lab L1-C — link a released report back to its order item.

Revision ID: 0022_lab_report_order_item
Revises: 0021_lab_orders
Create Date: 2026-06-03 20:00:00.000000

Result entry produces one ``lab_reports`` row per ordered test/panel
(one ``lab_order_items`` row). This adds the nullable FK so validation /
release can advance the exact order item and compute its turnaround,
without guessing by name. Nullable + un-backfilled so the existing
seeded/legacy reports stay valid.

FK added plain then bound via a named ``create_foreign_key`` — SQLite
batch mode rejects unnamed inline FK constraints (the proven 0018 / 0021
pattern).
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "0022_lab_report_order_item"
down_revision: Union[str, None] = "0021_lab_orders"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    with op.batch_alter_table("lab_reports") as batch:
        batch.add_column(sa.Column("lab_order_item_id", _UUID, nullable=True))
        batch.create_foreign_key(
            "fk_lab_reports_lab_order_item_id",
            "lab_order_items", ["lab_order_item_id"], ["id"],
        )


def downgrade() -> None:
    with op.batch_alter_table("lab_reports") as batch:
        batch.drop_constraint("fk_lab_reports_lab_order_item_id", type_="foreignkey")
        batch.drop_column("lab_order_item_id")
