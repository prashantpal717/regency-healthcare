"""IPD bed-management & admissions — wards, beds, admissions.

Nurse-portal Phase 0. Introduces the in-patient source of truth that the
nurse, doctor, billing, and front-desk portals all read:

    - ``wards``      — nursing units inside a hospital (ICU, General, …).
    - ``beds``       — bookable beds within a ward; carry occupancy status.
    - ``admissions`` — one in-patient episode linking patient ⇄ bed ⇄ doctor,
                       with optional joins to ``encounters`` + ``billing_accounts``.

All types use portable SQLAlchemy generics (no dialect-specific imports) to
preserve SQLite compatibility in tests. Enums are stored as VARCHAR (the ORM
uses ``native_enum=False``) so new values need no migration.

Rollback:
    ``downgrade()`` drops admissions → beds → wards (FK order). Data is not
    preserved on downgrade.

Revision ID: 0033_ipd_wards_beds_admissions
Revises: 0032_tax_regime
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0033_ipd_wards_beds_admissions"
down_revision = "0032_tax_regime"
branch_labels = None
depends_on = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "wards",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=False),
        sa.Column("code", sa.String(20), nullable=False),
        sa.Column("name_en", sa.String(120), nullable=False),
        sa.Column("name_hi", sa.String(120), nullable=True),
        sa.Column("ward_type", sa.String(20), server_default="general", nullable=False),
        sa.Column("floor", sa.String(20), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("hospital_id", "code", name="uq_wards_hospital_code"),
    )
    op.create_index("ix_wards_hospital_id", "wards", ["hospital_id"])

    op.create_table(
        "beds",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("ward_id", _UUID, sa.ForeignKey("wards.id"), nullable=False),
        sa.Column("bed_number", sa.String(20), nullable=False),
        sa.Column("status", sa.String(12), server_default="vacant", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("ward_id", "bed_number", name="uq_beds_ward_number"),
    )
    op.create_index("ix_beds_ward_id", "beds", ["ward_id"])
    op.create_index("ix_beds_status", "beds", ["status"])

    op.create_table(
        "admissions",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("patient_id", _UUID, sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=True),
        sa.Column("bed_id", _UUID, sa.ForeignKey("beds.id"), nullable=True),
        sa.Column("attending_doctor_id", _UUID, sa.ForeignKey("doctors.id"), nullable=True),
        sa.Column("encounter_id", _UUID, sa.ForeignKey("encounters.id"), nullable=True),
        sa.Column("billing_account_id", _UUID, sa.ForeignKey("billing_accounts.id"), nullable=True),
        sa.Column("status", sa.String(12), server_default="admitted", nullable=False),
        sa.Column("admission_diagnosis", sa.String(500), nullable=True),
        sa.Column("admitted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("discharged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_admissions_patient_id", "admissions", ["patient_id"])
    op.create_index("ix_admissions_hospital_id", "admissions", ["hospital_id"])
    op.create_index("ix_admissions_bed_id", "admissions", ["bed_id"])
    op.create_index("ix_admissions_attending_doctor_id", "admissions", ["attending_doctor_id"])
    op.create_index("ix_admissions_status", "admissions", ["status"])


def downgrade() -> None:
    op.drop_table("admissions")
    op.drop_table("beds")
    op.drop_table("wards")
