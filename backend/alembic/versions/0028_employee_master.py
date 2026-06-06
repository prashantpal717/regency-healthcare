"""HR programme S1 — Employee Master.

Revision ID: 0028_employee_master
Revises: 0027_lab_histopath
Create Date: 2026-06-06 12:00:00.000000

Adds the Employee/HR domain: departments, designations, employees (the NABH
personal file), employee_documents, and employee_licenses. See
``docs/employee-hr-erp-portal-design.md`` §5.3.
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0028_employee_master"
down_revision: str | None = "0027_lab_histopath"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "departments",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=False),
        sa.Column("name_en", sa.String(120), nullable=False),
        sa.Column("name_hi", sa.String(120), nullable=True),
        sa.Column("code", sa.String(20), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_departments_hospital_id", "departments", ["hospital_id"])

    op.create_table(
        "designations",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("name_en", sa.String(120), nullable=False),
        sa.Column("name_hi", sa.String(120), nullable=True),
        sa.Column("grade", sa.String(20), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    op.create_table(
        "employees",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("employee_code", sa.String(20), nullable=False),
        sa.Column("user_id", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("doctor_id", _UUID, sa.ForeignKey("doctors.id"), nullable=True),
        # Personal
        sa.Column("full_name", sa.String(160), nullable=False),
        sa.Column("date_of_birth", sa.Date(), nullable=True),
        sa.Column("gender", sa.String(20), nullable=True),
        sa.Column("blood_group", sa.String(5), nullable=True),
        sa.Column("personal_email", sa.String(160), nullable=True),
        sa.Column("personal_phone", sa.String(15), nullable=True),
        sa.Column("emergency_contact", sa.JSON(), nullable=True),
        # Professional / org
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=False),
        sa.Column("department_id", _UUID, sa.ForeignKey("departments.id"), nullable=True),
        sa.Column("designation_id", _UUID, sa.ForeignKey("designations.id"), nullable=True),
        sa.Column("reporting_manager_id", _UUID, sa.ForeignKey("employees.id"), nullable=True),
        sa.Column("employment_type", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("date_of_joining", sa.Date(), nullable=True),
        sa.Column("date_of_exit", sa.Date(), nullable=True),
        sa.Column("qualifications", sa.JSON(), server_default="[]", nullable=False),
        # Statutory IDs (minimised — see model docstring)
        sa.Column("uan", sa.String(20), nullable=True),
        sa.Column("esic_number", sa.String(20), nullable=True),
        sa.Column("pan", sa.String(10), nullable=True),
        sa.Column("aadhaar_last4", sa.String(4), nullable=True),
        sa.Column("bank_account_last4", sa.String(4), nullable=True),
        sa.Column("bank_ifsc", sa.String(15), nullable=True),
        sa.Column("bank_name", sa.String(80), nullable=True),
        # Staff health (NABH HRM.9)
        sa.Column("immunizations", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("last_health_check", sa.Date(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("employee_code", name="uq_employees_employee_code"),
    )
    op.create_index("ix_employees_employee_code", "employees", ["employee_code"])
    op.create_index("ix_employees_user_id", "employees", ["user_id"])
    op.create_index("ix_employees_hospital_id", "employees", ["hospital_id"])
    op.create_index("ix_employees_department_id", "employees", ["department_id"])

    op.create_table(
        "employee_documents",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("employee_id", _UUID, sa.ForeignKey("employees.id"), nullable=False),
        sa.Column("doc_type", sa.String(40), nullable=False),
        sa.Column("title", sa.String(160), nullable=False),
        sa.Column("file_url", sa.String(500), nullable=True),
        sa.Column("is_verified", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_employee_documents_employee_id", "employee_documents", ["employee_id"])

    op.create_table(
        "employee_licenses",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("employee_id", _UUID, sa.ForeignKey("employees.id"), nullable=False),
        sa.Column("license_type", sa.String(30), nullable=False),
        sa.Column("license_number", sa.String(40), nullable=True),
        sa.Column("issuing_authority", sa.String(160), nullable=True),
        sa.Column("issued_on", sa.Date(), nullable=True),
        sa.Column("expires_on", sa.Date(), nullable=True),
        sa.Column("status", sa.String(20), server_default="active", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_employee_licenses_employee_id", "employee_licenses", ["employee_id"])
    op.create_index("ix_employee_licenses_expires_on", "employee_licenses", ["expires_on"])


def downgrade() -> None:
    op.drop_table("employee_licenses")
    op.drop_table("employee_documents")
    op.drop_table("employees")
    op.drop_table("designations")
    op.drop_table("departments")
