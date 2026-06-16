"""HR programme P3.S1 — Credentialing & Privileging (healthcare moat).

Revision ID: 0041_credentialing
Revises: 0040_blood_camps
Create Date: 2026-06-16 06:40:00.000000

Adds the NABH credentialing/privileging tables: clinical_privileges (the
grantable catalogue), credentialing_records (per-clinician verification
dossier), and privilege_grants (employee × privilege HITL lifecycle). See
``docs/employee-hr-erp-portal-design.md`` §9.
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0041_credentialing"
down_revision: str | None = "0040_blood_camps"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "clinical_privileges",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("code", sa.String(40), nullable=False),
        sa.Column("name_en", sa.String(160), nullable=False),
        sa.Column("name_hi", sa.String(160), nullable=True),
        sa.Column("category", sa.String(20), nullable=False),
        sa.Column("description", sa.String(500), nullable=True),
        sa.Column("department_id", _UUID, sa.ForeignKey("departments.id"), nullable=True),
        sa.Column("specialty_id", _UUID, sa.ForeignKey("specialties.id"), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("code", name="uq_clinical_privileges_code"),
    )
    op.create_index("ix_clinical_privileges_code", "clinical_privileges", ["code"])

    op.create_table(
        "credentialing_records",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("employee_id", _UUID, sa.ForeignKey("employees.id"), nullable=False),
        sa.Column("status", sa.String(20), server_default="draft", nullable=False),
        sa.Column("verified_qualifications", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("primary_source_verified", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("notes", sa.String(1000), nullable=True),
        sa.Column("reviewed_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("valid_until", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_credentialing_records_employee_id", "credentialing_records", ["employee_id"])
    op.create_index("ix_credentialing_records_valid_until", "credentialing_records", ["valid_until"])

    op.create_table(
        "privilege_grants",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("employee_id", _UUID, sa.ForeignKey("employees.id"), nullable=False),
        sa.Column("privilege_id", _UUID, sa.ForeignKey("clinical_privileges.id"), nullable=False),
        sa.Column("status", sa.String(20), server_default="requested", nullable=False),
        sa.Column("scope", sa.JSON(), nullable=True),
        sa.Column("requested_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("decided_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("granted_on", sa.Date(), nullable=True),
        sa.Column("expires_on", sa.Date(), nullable=True),
        sa.Column("notes", sa.String(1000), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_privilege_grants_employee_id", "privilege_grants", ["employee_id"])
    op.create_index("ix_privilege_grants_privilege_id", "privilege_grants", ["privilege_id"])
    op.create_index("ix_privilege_grants_expires_on", "privilege_grants", ["expires_on"])


def downgrade() -> None:
    op.drop_table("privilege_grants")
    op.drop_table("credentialing_records")
    op.drop_table("clinical_privileges")
