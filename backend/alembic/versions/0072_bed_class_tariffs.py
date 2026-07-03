"""Bed.bed_class + bed_class_tariffs mapping (IPD portal G4).

A bed today has an occupancy status but no tariff-bearing class, so bed
choice doesn't imply a room-rent rate and TPA room-eligibility can't be
enforced. ``bed_class_tariffs`` maps a hospital's ``BedClass`` (General /
Semi-private / Private / HDU / ICU) to a priced row in the existing
``tariffs`` catalogue (``category='bed'``) — no new pricing mechanism, the
Billing E1 tariff engine already supports per-hospital items.

Revision ID: 0072_bed_class_tariffs
Revises: 0071_admission_requests
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0072_bed_class_tariffs"
down_revision: str | None = "0071_admission_requests"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.add_column("beds", sa.Column("bed_class", sa.String(20), nullable=True))
    op.create_index("ix_beds_bed_class", "beds", ["bed_class"])

    op.create_table(
        "bed_class_tariffs",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=False),
        sa.Column("bed_class", sa.String(20), nullable=False),
        sa.Column("tariff_id", _UUID, sa.ForeignKey("tariffs.id"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint(
            "hospital_id", "bed_class", name="uq_bed_class_tariffs_hospital_class"
        ),
    )
    op.create_index("ix_bed_class_tariffs_hospital_id", "bed_class_tariffs", ["hospital_id"])
    op.create_index("ix_bed_class_tariffs_bed_class", "bed_class_tariffs", ["bed_class"])


def downgrade() -> None:
    op.drop_index("ix_bed_class_tariffs_bed_class", table_name="bed_class_tariffs")
    op.drop_index("ix_bed_class_tariffs_hospital_id", table_name="bed_class_tariffs")
    op.drop_table("bed_class_tariffs")
    op.drop_index("ix_beds_bed_class", table_name="beds")
    op.drop_column("beds", "bed_class")
