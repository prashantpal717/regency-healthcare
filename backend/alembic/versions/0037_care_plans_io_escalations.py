"""Nursing care plans, intake/output, clinical escalations.

Nurse-portal Phase 4. Three records that round out bedside care:

    - ``care_plan_items``       — goal / intervention checklist per admission.
    - ``intake_output_events``  — fluid I/O measurements (ml) for balance charting.
    - ``clinical_escalations``  — nurse-raised escalations to the attending doctor.

All types are portable SQLAlchemy generics (SQLite-safe); enums stored as
VARCHAR (``native_enum=False``) so new values need no migration.

Rollback:
    ``downgrade()`` drops all three tables. Data is not preserved.

Revision ID: 0037_care_plans_io_escalations
Revises: 0036_medication_administrations
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0037_care_plans_io_escalations"
down_revision = "0036_medication_administrations"
branch_labels = None
depends_on = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "care_plan_items",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("admission_id", _UUID, sa.ForeignKey("admissions.id"), nullable=False),
        sa.Column("patient_id", _UUID, sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("category", sa.String(20), server_default="intervention", nullable=False),
        sa.Column("description", sa.String(300), nullable=False),
        sa.Column("status", sa.String(12), server_default="open", nullable=False),
        sa.Column("created_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("met_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_care_plan_items_admission_id", "care_plan_items", ["admission_id"])
    op.create_index("ix_care_plan_items_patient_id", "care_plan_items", ["patient_id"])
    op.create_index("ix_care_plan_items_status", "care_plan_items", ["status"])

    op.create_table(
        "intake_output_events",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("admission_id", _UUID, sa.ForeignKey("admissions.id"), nullable=False),
        sa.Column("patient_id", _UUID, sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("kind", sa.String(8), nullable=False),
        sa.Column("event_type", sa.String(40), nullable=False),
        sa.Column("volume_ml", sa.Integer(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("recorded_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("notes", sa.String(200), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_intake_output_events_admission_id", "intake_output_events", ["admission_id"])
    op.create_index("ix_intake_output_events_patient_id", "intake_output_events", ["patient_id"])
    op.create_index("ix_intake_output_events_kind", "intake_output_events", ["kind"])
    op.create_index("ix_intake_output_events_recorded_at", "intake_output_events", ["recorded_at"])

    op.create_table(
        "clinical_escalations",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("admission_id", _UUID, sa.ForeignKey("admissions.id"), nullable=False),
        sa.Column("patient_id", _UUID, sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("attending_doctor_id", _UUID, sa.ForeignKey("doctors.id"), nullable=True),
        sa.Column("severity", sa.String(10), server_default="medium", nullable=False),
        sa.Column("reason", sa.String(300), nullable=False),
        sa.Column("vitals_summary", sa.String(200), nullable=True),
        sa.Column("status", sa.String(12), server_default="open", nullable=False),
        sa.Column("raised_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("acknowledged_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("acknowledged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_clinical_escalations_admission_id", "clinical_escalations", ["admission_id"])
    op.create_index("ix_clinical_escalations_patient_id", "clinical_escalations", ["patient_id"])
    op.create_index("ix_clinical_escalations_status", "clinical_escalations", ["status"])


def downgrade() -> None:
    op.drop_table("clinical_escalations")
    op.drop_table("intake_output_events")
    op.drop_table("care_plan_items")
