"""HR programme P3.S3 — On-call duty & CME/CPD tracking.

Revision ID: 0043_oncall_cme
Revises: 0042_clinical_rostering
Create Date: 2026-06-16 07:12:00.000000

Adds the on-call/emergency-duty rota (``on_call_assignments``) and CME/CPD
credit capture (``cme_records``). See ``docs/employee-hr-erp-portal-design.md``
§9.
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0043_oncall_cme"
down_revision: str | None = "0042_clinical_rostering"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "on_call_assignments",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("department_id", _UUID, sa.ForeignKey("departments.id"), nullable=False),
        sa.Column("employee_id", _UUID, sa.ForeignKey("employees.id"), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("role", sa.String(20), server_default="primary", nullable=False),
        sa.Column("contact_phone", sa.String(15), nullable=True),
        sa.Column("notes", sa.String(300), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("department_id", "date", "role", name="uq_oncall_dept_date_role"),
    )
    op.create_index("ix_on_call_assignments_department_id", "on_call_assignments", ["department_id"])
    op.create_index("ix_on_call_assignments_employee_id", "on_call_assignments", ["employee_id"])
    op.create_index("ix_on_call_assignments_date", "on_call_assignments", ["date"])

    op.create_table(
        "cme_records",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("employee_id", _UUID, sa.ForeignKey("employees.id"), nullable=False),
        sa.Column("title", sa.String(200), nullable=False),
        sa.Column("provider", sa.String(160), nullable=True),
        sa.Column("category", sa.String(20), server_default="other", nullable=False),
        sa.Column("credits", sa.Float(), server_default="0", nullable=False),
        sa.Column("activity_date", sa.Date(), nullable=False),
        sa.Column("license_type", sa.String(30), nullable=True),
        sa.Column("certificate_url", sa.String(500), nullable=True),
        sa.Column("is_verified", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_cme_records_employee_id", "cme_records", ["employee_id"])
    op.create_index("ix_cme_records_activity_date", "cme_records", ["activity_date"])


def downgrade() -> None:
    op.drop_table("cme_records")
    op.drop_table("on_call_assignments")
