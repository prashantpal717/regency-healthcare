"""Add checked_in_at to appointments (M19.10 Front Desk Portal).

Reception marks a patient "arrived" when they check in at the hospital.
``checked_in_at`` is nullable — null means not yet checked in.

Revision ID: 0014_appointment_checkin
Revises:     0013_dual_mode_scheduling
Create Date: 2026-06-02
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0014_appointment_checkin"
down_revision = "0013_dual_mode_scheduling"
branch_labels = None
depends_on = None


def upgrade() -> None:
    with op.batch_alter_table("appointments", schema=None) as batch:
        batch.add_column(
            sa.Column("checked_in_at", sa.DateTime(timezone=True), nullable=True)
        )


def downgrade() -> None:
    with op.batch_alter_table("appointments", schema=None) as batch:
        batch.drop_column("checked_in_at")
