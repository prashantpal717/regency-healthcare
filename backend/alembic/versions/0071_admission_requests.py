"""admission_requests — doctor-raised pre-admission queue (IPD portal G3).

Today a doctor cannot "advise admission" from an OPD/ER encounter; the
Front Desk / IPD coordinator has no pre-admission queue to work. This table
is the gap: a doctor raises a request (urgency, preferred ward/class,
provisional diagnosis); Front Desk/IPD approve or cancel it, and an
approved request is turned into a real ``Admission`` via the admit wizard
(``ipd_admission_service``), which stamps ``admission_id`` back onto the
request for traceability.

Revision ID: 0071_admission_requests
Revises: 0070_bed_assignments
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0071_admission_requests"
down_revision: str | None = "0070_bed_assignments"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "admission_requests",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("patient_id", _UUID, sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("encounter_id", _UUID, sa.ForeignKey("encounters.id"), nullable=True),
        sa.Column("requested_by", _UUID, sa.ForeignKey("doctors.id"), nullable=False),
        sa.Column("urgency", sa.String(20), server_default="routine", nullable=False),
        sa.Column("preferred_ward_type", sa.String(20), nullable=True),
        sa.Column("preferred_bed_class", sa.String(20), nullable=True),
        sa.Column("provisional_diagnosis", sa.String(500), nullable=True),
        sa.Column("status", sa.String(20), server_default="requested", nullable=False),
        sa.Column("decided_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("admission_id", _UUID, sa.ForeignKey("admissions.id"), nullable=True),
        sa.Column("notes", sa.String(500), nullable=True),
        sa.Column(
            "created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
        sa.Column(
            "updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False
        ),
    )
    op.create_index("ix_admission_requests_patient_id", "admission_requests", ["patient_id"])
    op.create_index("ix_admission_requests_requested_by", "admission_requests", ["requested_by"])
    op.create_index("ix_admission_requests_status", "admission_requests", ["status"])


def downgrade() -> None:
    op.drop_index("ix_admission_requests_status", table_name="admission_requests")
    op.drop_index("ix_admission_requests_requested_by", table_name="admission_requests")
    op.drop_index("ix_admission_requests_patient_id", table_name="admission_requests")
    op.drop_table("admission_requests")
