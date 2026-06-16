"""Medication Administration Record — medication_administrations.

Nurse-portal Phase 3 (MAR). Each row is one scheduled medication dose for an
admitted patient, generated from active ``medications`` and signed off by a
nurse (given / held / missed) — closing the dispensed → administered gap.

Unique on ``(medication_id, scheduled_at)`` so re-generating a day's schedule
is idempotent. Portable SQLAlchemy generics (SQLite-safe); status stored as
VARCHAR (``native_enum=False``).

Rollback:
    ``downgrade()`` drops the table. Administration history is lost.

Revision ID: 0036_medication_administrations
Revises: 0035_nursing_tasks_handovers
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0036_medication_administrations"
down_revision = "0035_nursing_tasks_handovers"
branch_labels = None
depends_on = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "medication_administrations",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("admission_id", _UUID, sa.ForeignKey("admissions.id"), nullable=False),
        sa.Column("patient_id", _UUID, sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("medication_id", _UUID, sa.ForeignKey("medications.id"), nullable=False),
        sa.Column("drug_name", sa.String(200), nullable=False),
        sa.Column("dose", sa.String(80), nullable=False),
        sa.Column("route", sa.String(40), nullable=True),
        sa.Column("scheduled_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(10), server_default="due", nullable=False),
        sa.Column("administered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("given_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("reason", sa.String(300), nullable=True),
        sa.Column("notes", sa.String(300), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("medication_id", "scheduled_at", name="uq_mar_med_slot"),
    )
    op.create_index("ix_mar_admission_id", "medication_administrations", ["admission_id"])
    op.create_index("ix_mar_patient_id", "medication_administrations", ["patient_id"])
    op.create_index("ix_mar_medication_id", "medication_administrations", ["medication_id"])
    op.create_index("ix_mar_scheduled_at", "medication_administrations", ["scheduled_at"])
    op.create_index("ix_mar_status", "medication_administrations", ["status"])


def downgrade() -> None:
    op.drop_table("medication_administrations")
