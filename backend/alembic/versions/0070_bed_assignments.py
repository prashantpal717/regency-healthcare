"""bed_assignments — the ADT bed-occupancy event ledger (IPD portal G2).

Every admit and transfer writes a new open row (``released_at IS NULL``);
transfer/discharge closes the previously open row for that admission. This
is what makes "who was in bed X on date D" answerable (medico-legal) and
gives the future nightly room-rent accrual job (G7) a per-day, per-class
billing source instead of a single point-in-time `admissions.bed_id`.

``bed_class`` / ``tariff_item_id`` are snapshotted at assignment time so a
later tariff-rate change never rewrites already-accrued history.

Revision ID: 0070_bed_assignments
Revises: 0069_admission_desk_fields
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0070_bed_assignments"
down_revision: str | None = "0069_admission_desk_fields"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "bed_assignments",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("admission_id", _UUID, sa.ForeignKey("admissions.id"), nullable=False),
        sa.Column("bed_id", _UUID, sa.ForeignKey("beds.id"), nullable=False),
        sa.Column("bed_class", sa.String(20), nullable=True),
        sa.Column("tariff_item_id", _UUID, sa.ForeignKey("tariffs.id"), nullable=True),
        sa.Column("assigned_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reason", sa.String(200), nullable=True),
        sa.Column("assigned_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_bed_assignments_admission_id", "bed_assignments", ["admission_id"])
    op.create_index("ix_bed_assignments_bed_id", "bed_assignments", ["bed_id"])
    op.create_index("ix_bed_assignments_released_at", "bed_assignments", ["released_at"])


def downgrade() -> None:
    op.drop_index("ix_bed_assignments_released_at", table_name="bed_assignments")
    op.drop_index("ix_bed_assignments_bed_id", table_name="bed_assignments")
    op.drop_index("ix_bed_assignments_admission_id", table_name="bed_assignments")
    op.drop_table("bed_assignments")
