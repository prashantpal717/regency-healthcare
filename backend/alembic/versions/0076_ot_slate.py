"""ot_theatres + ot_bookings — the slim OT slate (IPD portal Phase 3, D8).

Theatres + surgery bookings tied to an admission (date, theatre, surgeon,
anaesthetist, status), feeding the doctor's rounding list and the discharge
EDD. Deliberately slim — pre-op checklist, anaesthesia record, and CSSD
stay with the future dedicated OT portal, which takes ownership of these
`ot_*` tables without migration churn (doc §3.1/§9 D8).

Revision ID: 0076_ot_slate
Revises: 0075_insurance_claim_preauth_fields
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0076_ot_slate"
down_revision: str | None = "0075_insurance_claim_preauth_fields"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "ot_theatres",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=False),
        sa.Column("code", sa.String(20), nullable=False),
        sa.Column("name_en", sa.String(100), nullable=False),
        sa.Column("name_hi", sa.String(100), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.UniqueConstraint("hospital_id", "code", name="uq_ot_theatres_hospital_code"),
    )

    op.create_table(
        "ot_bookings",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("admission_id", _UUID, sa.ForeignKey("admissions.id"), nullable=False),
        sa.Column("theatre_id", _UUID, sa.ForeignKey("ot_theatres.id"), nullable=False),
        sa.Column("surgeon_id", _UUID, sa.ForeignKey("doctors.id"), nullable=False),
        sa.Column("anaesthetist_id", _UUID, sa.ForeignKey("doctors.id"), nullable=True),
        sa.Column("procedure_name", sa.String(300), nullable=False),
        sa.Column("scheduled_start", sa.DateTime(timezone=True), nullable=False),
        sa.Column("scheduled_end", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(20), server_default="scheduled", nullable=False),
        sa.Column("notes", sa.String(1000), nullable=True),
        sa.Column("created_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_ot_bookings_admission_id", "ot_bookings", ["admission_id"])
    op.create_index("ix_ot_bookings_theatre_id", "ot_bookings", ["theatre_id"])
    op.create_index("ix_ot_bookings_surgeon_id", "ot_bookings", ["surgeon_id"])
    op.create_index("ix_ot_bookings_scheduled_start", "ot_bookings", ["scheduled_start"])


def downgrade() -> None:
    op.drop_index("ix_ot_bookings_scheduled_start", table_name="ot_bookings")
    op.drop_index("ix_ot_bookings_surgeon_id", table_name="ot_bookings")
    op.drop_index("ix_ot_bookings_theatre_id", table_name="ot_bookings")
    op.drop_index("ix_ot_bookings_admission_id", table_name="ot_bookings")
    op.drop_table("ot_bookings")
    op.drop_table("ot_theatres")
