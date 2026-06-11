"""Blood Bank portal (Phase 0–1) — donors, donations, screening, unit inventory.

Adds the self-contained blood-bank subsystem:

    - ``blood_donors``               — donor registry + eligibility/deferral.
    - ``blood_donations``            — whole-blood collection events + vitals.
    - ``blood_donation_screenings``  — confirmatory ABO + 5 mandatory TTI markers.
    - ``blood_units``                — issuable components (inventory line items).

All types are portable SQLAlchemy generics (SQLite-safe). Enums are stored as
VARCHAR (``native_enum=False``) so new values need no migration. New blood-bank
``UserRole`` members (``blood_bank_technician`` / ``blood_bank_officer``) are
also VARCHAR-backed and need no schema change.

Rollback:
    ``downgrade()`` drops all four tables (children first). Data is not preserved.

Revision ID: 0038_blood_bank
Revises: 0037_care_plans_io_escalations
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op

revision = "0038_blood_bank"
down_revision = "0037_care_plans_io_escalations"
branch_labels = None
depends_on = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "blood_donors",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("donor_code", sa.String(20), nullable=False),
        sa.Column("patient_id", _UUID, sa.ForeignKey("patients.id"), nullable=True),
        sa.Column("full_name", sa.String(120), nullable=False),
        sa.Column("date_of_birth", sa.Date(), nullable=True),
        sa.Column("gender", sa.String(10), nullable=True),
        sa.Column("blood_group", sa.String(4), nullable=True),
        sa.Column("mobile", sa.String(15), nullable=True),
        sa.Column("email", sa.String(120), nullable=True),
        sa.Column("address_line1", sa.String(200), nullable=True),
        sa.Column("city", sa.String(100), nullable=True),
        sa.Column("district", sa.String(100), nullable=True),
        sa.Column("state", sa.String(100), nullable=True),
        sa.Column("pincode", sa.String(10), nullable=True),
        sa.Column("occupation", sa.String(120), nullable=True),
        sa.Column("weight_kg", sa.Numeric(5, 2), nullable=True),
        sa.Column("last_donation_date", sa.Date(), nullable=True),
        sa.Column("total_donations", sa.Integer(), server_default="0", nullable=False),
        sa.Column("status", sa.String(12), server_default="active", nullable=False),
        sa.Column("deferral_type", sa.String(12), server_default="none", nullable=False),
        sa.Column("deferral_reason", sa.String(300), nullable=True),
        sa.Column("deferred_until", sa.Date(), nullable=True),
        sa.Column(
            "registered_hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=True
        ),
        sa.Column(
            "consent_data_processing",
            sa.Boolean(),
            server_default=sa.text("false"),
            nullable=False,
        ),
        sa.Column("consent_data_processing_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("consent_policy_version", sa.String(20), nullable=True),
        sa.Column("registered_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_blood_donors_donor_code", "blood_donors", ["donor_code"], unique=True)
    op.create_index("ix_blood_donors_patient_id", "blood_donors", ["patient_id"])
    op.create_index("ix_blood_donors_blood_group", "blood_donors", ["blood_group"])
    op.create_index("ix_blood_donors_mobile", "blood_donors", ["mobile"])
    op.create_index("ix_blood_donors_status", "blood_donors", ["status"])
    op.create_index(
        "ix_blood_donors_registered_hospital_id", "blood_donors", ["registered_hospital_id"]
    )

    op.create_table(
        "blood_donations",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("donation_code", sa.String(20), nullable=False),
        sa.Column("donor_id", _UUID, sa.ForeignKey("blood_donors.id"), nullable=False),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=True),
        sa.Column("donation_type", sa.String(12), server_default="voluntary", nullable=False),
        sa.Column("donation_date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("bag_number", sa.String(40), nullable=True),
        sa.Column("blood_group", sa.String(4), nullable=True),
        sa.Column("volume_ml", sa.Integer(), nullable=True),
        sa.Column("hemoglobin", sa.Numeric(4, 1), nullable=True),
        sa.Column("bp_systolic", sa.Integer(), nullable=True),
        sa.Column("bp_diastolic", sa.Integer(), nullable=True),
        sa.Column("pulse", sa.Integer(), nullable=True),
        sa.Column("weight_kg", sa.Numeric(5, 2), nullable=True),
        sa.Column("temperature_c", sa.Numeric(4, 1), nullable=True),
        sa.Column("status", sa.String(12), server_default="collected", nullable=False),
        sa.Column("camp_name", sa.String(120), nullable=True),
        sa.Column("collected_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_blood_donations_donation_code", "blood_donations", ["donation_code"], unique=True)
    op.create_index("ix_blood_donations_donor_id", "blood_donations", ["donor_id"])
    op.create_index("ix_blood_donations_hospital_id", "blood_donations", ["hospital_id"])
    op.create_index("ix_blood_donations_blood_group", "blood_donations", ["blood_group"])
    op.create_index("ix_blood_donations_status", "blood_donations", ["status"])

    op.create_table(
        "blood_donation_screenings",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("donation_id", _UUID, sa.ForeignKey("blood_donations.id"), nullable=False),
        sa.Column("abo_group", sa.String(4), nullable=True),
        sa.Column("hiv", sa.String(14), server_default="pending", nullable=False),
        sa.Column("hbsag", sa.String(14), server_default="pending", nullable=False),
        sa.Column("hcv", sa.String(14), server_default="pending", nullable=False),
        sa.Column("syphilis", sa.String(14), server_default="pending", nullable=False),
        sa.Column("malaria", sa.String(14), server_default="pending", nullable=False),
        sa.Column("status", sa.String(10), server_default="pending", nullable=False),
        sa.Column("tested_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("tested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("remarks", sa.String(300), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index(
        "ix_blood_donation_screenings_donation_id",
        "blood_donation_screenings",
        ["donation_id"],
        unique=True,
    )
    op.create_index(
        "ix_blood_donation_screenings_status", "blood_donation_screenings", ["status"]
    )

    op.create_table(
        "blood_units",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("unit_number", sa.String(30), nullable=False),
        sa.Column("donation_id", _UUID, sa.ForeignKey("blood_donations.id"), nullable=False),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=True),
        sa.Column("component_type", sa.String(20), nullable=False),
        sa.Column("blood_group", sa.String(4), nullable=False),
        sa.Column("volume_ml", sa.Integer(), nullable=True),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expiry_date", sa.DateTime(timezone=True), nullable=False),
        sa.Column("status", sa.String(14), server_default="quarantine", nullable=False),
        sa.Column("storage_location", sa.String(60), nullable=True),
        sa.Column("discard_reason", sa.String(200), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_blood_units_unit_number", "blood_units", ["unit_number"], unique=True)
    op.create_index("ix_blood_units_donation_id", "blood_units", ["donation_id"])
    op.create_index("ix_blood_units_hospital_id", "blood_units", ["hospital_id"])
    op.create_index("ix_blood_units_component_type", "blood_units", ["component_type"])
    op.create_index("ix_blood_units_blood_group", "blood_units", ["blood_group"])
    op.create_index("ix_blood_units_status", "blood_units", ["status"])
    op.create_index("ix_blood_units_expiry_date", "blood_units", ["expiry_date"])


def downgrade() -> None:
    op.drop_table("blood_units")
    op.drop_table("blood_donation_screenings")
    op.drop_table("blood_donations")
    op.drop_table("blood_donors")
