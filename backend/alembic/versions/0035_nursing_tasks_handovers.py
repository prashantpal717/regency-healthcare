"""Nursing workflow — nursing_tasks + shift_handovers.

Nurse-portal Phase 2. Adds the bedside-execution records on top of the IPD
foundation:

    - ``nursing_tasks``   — assign → start → complete units of bedside work.
    - ``shift_handovers`` — SBAR handover notes (draft → submitted → ack).

All types are portable SQLAlchemy generics (SQLite-safe). Enums are stored as
VARCHAR (``native_enum=False``) so new values need no migration.

Rollback:
    ``downgrade()`` drops both tables. Data is not preserved.

Revision ID: 0035_nursing_tasks_handovers
Revises: 0034_vitals_temperature_notes
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0035_nursing_tasks_handovers"
down_revision = "0034_vitals_temperature_notes"
branch_labels = None
depends_on = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "nursing_tasks",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("admission_id", _UUID, sa.ForeignKey("admissions.id"), nullable=False),
        sa.Column("patient_id", _UUID, sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("description", sa.String(300), nullable=False),
        sa.Column("task_type", sa.String(20), server_default="other", nullable=False),
        sa.Column("priority", sa.String(10), server_default="medium", nullable=False),
        sa.Column("status", sa.String(12), server_default="pending", nullable=False),
        sa.Column("due_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("assigned_to", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_nursing_tasks_admission_id", "nursing_tasks", ["admission_id"])
    op.create_index("ix_nursing_tasks_patient_id", "nursing_tasks", ["patient_id"])
    op.create_index("ix_nursing_tasks_status", "nursing_tasks", ["status"])

    op.create_table(
        "shift_handovers",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("ward_id", _UUID, sa.ForeignKey("wards.id"), nullable=True),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=True),
        sa.Column("shift", sa.String(10), nullable=False),
        sa.Column("from_nurse_id", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("to_nurse_id", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("situation", sa.Text(), nullable=True),
        sa.Column("background", sa.Text(), nullable=True),
        sa.Column("assessment", sa.Text(), nullable=True),
        sa.Column("recommendation", sa.Text(), nullable=True),
        sa.Column("status", sa.String(12), server_default="draft", nullable=False),
        sa.Column("ai_assisted", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("submitted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_shift_handovers_ward_id", "shift_handovers", ["ward_id"])
    op.create_index("ix_shift_handovers_hospital_id", "shift_handovers", ["hospital_id"])
    op.create_index("ix_shift_handovers_status", "shift_handovers", ["status"])


def downgrade() -> None:
    op.drop_table("shift_handovers")
    op.drop_table("nursing_tasks")
