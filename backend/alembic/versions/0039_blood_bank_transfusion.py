"""Blood Bank portal (Phase 2) — clinical transfusion loop.

Adds the requisition → crossmatch → issue → transfusion → haemovigilance tables:

    - ``blood_requests``         — clinical requests for blood for a recipient.
    - ``blood_crossmatches``     — unit-vs-recipient compatibility (HITL gate).
    - ``blood_transfusions``     — issued unit + bedside administration record.
    - ``transfusion_reactions``  — adverse-reaction (haemovigilance) reports.

All types are portable SQLAlchemy generics (SQLite-safe). Enums are stored as
VARCHAR (``native_enum=False``) so new values need no migration. The new
``ChargeSource.blood_bank`` member is also VARCHAR-backed (no schema change).

Rollback:
    ``downgrade()`` drops all four tables (children first). Data is not preserved.

Revision ID: 0039_blood_bank_transfusion
Revises: 0038_blood_bank
"""

from __future__ import annotations

import sqlalchemy as sa

from alembic import op

revision = "0039_blood_bank_transfusion"
down_revision = "0038_blood_bank"
branch_labels = None
depends_on = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "blood_requests",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("request_code", sa.String(20), nullable=False),
        sa.Column("patient_id", _UUID, sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("ordered_by", _UUID, sa.ForeignKey("doctors.id"), nullable=True),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=True),
        sa.Column("component_type", sa.String(20), nullable=False),
        sa.Column("blood_group", sa.String(4), nullable=False),
        sa.Column("units_required", sa.Integer(), server_default="1", nullable=False),
        sa.Column("priority", sa.String(12), server_default="routine", nullable=False),
        sa.Column("indication", sa.String(300), nullable=True),
        sa.Column("status", sa.String(14), server_default="pending", nullable=False),
        sa.Column("required_by", sa.DateTime(timezone=True), nullable=True),
        sa.Column("account_id", _UUID, sa.ForeignKey("billing_accounts.id"), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_blood_requests_request_code", "blood_requests", ["request_code"], unique=True)
    op.create_index("ix_blood_requests_patient_id", "blood_requests", ["patient_id"])
    op.create_index("ix_blood_requests_hospital_id", "blood_requests", ["hospital_id"])
    op.create_index("ix_blood_requests_blood_group", "blood_requests", ["blood_group"])
    op.create_index("ix_blood_requests_priority", "blood_requests", ["priority"])
    op.create_index("ix_blood_requests_status", "blood_requests", ["status"])

    op.create_table(
        "blood_crossmatches",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("request_id", _UUID, sa.ForeignKey("blood_requests.id"), nullable=False),
        sa.Column("unit_id", _UUID, sa.ForeignKey("blood_units.id"), nullable=False),
        sa.Column("patient_id", _UUID, sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("method", sa.String(16), server_default="immediate_spin", nullable=False),
        sa.Column("result", sa.String(14), server_default="pending", nullable=False),
        sa.Column("status", sa.String(10), server_default="pending", nullable=False),
        sa.Column("crossmatched_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("crossmatched_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviewed_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("remarks", sa.String(300), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_blood_crossmatches_request_id", "blood_crossmatches", ["request_id"])
    op.create_index("ix_blood_crossmatches_unit_id", "blood_crossmatches", ["unit_id"])
    op.create_index("ix_blood_crossmatches_status", "blood_crossmatches", ["status"])

    op.create_table(
        "blood_transfusions",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("transfusion_code", sa.String(20), nullable=False),
        sa.Column("request_id", _UUID, sa.ForeignKey("blood_requests.id"), nullable=False),
        sa.Column("unit_id", _UUID, sa.ForeignKey("blood_units.id"), nullable=False),
        sa.Column("patient_id", _UUID, sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("status", sa.String(12), server_default="issued", nullable=False),
        sa.Column("issued_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("administered_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("charge_paise", sa.Integer(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_blood_transfusions_transfusion_code", "blood_transfusions", ["transfusion_code"], unique=True)
    op.create_index("ix_blood_transfusions_request_id", "blood_transfusions", ["request_id"])
    op.create_index("ix_blood_transfusions_unit_id", "blood_transfusions", ["unit_id"])
    op.create_index("ix_blood_transfusions_status", "blood_transfusions", ["status"])

    op.create_table(
        "transfusion_reactions",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("transfusion_id", _UUID, sa.ForeignKey("blood_transfusions.id"), nullable=False),
        sa.Column("patient_id", _UUID, sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("reaction_type", sa.String(16), nullable=False),
        sa.Column("severity", sa.String(18), nullable=False),
        sa.Column("onset_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("symptoms", sa.Text(), nullable=True),
        sa.Column("action_taken", sa.Text(), nullable=True),
        sa.Column("reported_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("reported_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_transfusion_reactions_transfusion_id", "transfusion_reactions", ["transfusion_id"])
    op.create_index("ix_transfusion_reactions_patient_id", "transfusion_reactions", ["patient_id"])


def downgrade() -> None:
    op.drop_table("transfusion_reactions")
    op.drop_table("blood_transfusions")
    op.drop_table("blood_crossmatches")
    op.drop_table("blood_requests")
