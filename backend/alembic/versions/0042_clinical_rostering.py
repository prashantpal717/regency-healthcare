"""HR programme P3.S2 — Clinical rostering & skill-mix safety.

Revision ID: 0042_clinical_rostering
Revises: 0041_credentialing
Create Date: 2026-06-16 07:00:00.000000

Adds a ``department_id`` to ``shift_assignments`` (which ward a duty is for)
and the ``staffing_requirements`` table (per department × shift skill-mix
policy). See ``docs/employee-hr-erp-portal-design.md`` §9.
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0042_clinical_rostering"
down_revision: str | None = "0041_credentialing"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    # batch_alter_table → plain ALTER on Postgres, copy-and-move on SQLite
    # (SQLite cannot ALTER-add a column carrying a FOREIGN KEY otherwise).
    with op.batch_alter_table("shift_assignments") as batch:
        batch.add_column(
            sa.Column("department_id", _UUID, sa.ForeignKey("departments.id"), nullable=True)
        )
    op.create_index(
        "ix_shift_assignments_department_id", "shift_assignments", ["department_id"]
    )

    op.create_table(
        "staffing_requirements",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("department_id", _UUID, sa.ForeignKey("departments.id"), nullable=False),
        sa.Column("shift_id", _UUID, sa.ForeignKey("shifts.id"), nullable=False),
        sa.Column("min_total", sa.Integer(), server_default="1", nullable=False),
        sa.Column("min_nurses", sa.Integer(), server_default="0", nullable=False),
        sa.Column("min_doctors", sa.Integer(), server_default="0", nullable=False),
        sa.Column("required_privilege_id", _UUID, sa.ForeignKey("clinical_privileges.id"), nullable=True),
        sa.Column("notes", sa.String(300), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_staffing_requirements_department_id", "staffing_requirements", ["department_id"])
    op.create_index("ix_staffing_requirements_shift_id", "staffing_requirements", ["shift_id"])


def downgrade() -> None:
    op.drop_table("staffing_requirements")
    op.drop_index("ix_shift_assignments_department_id", table_name="shift_assignments")
    with op.batch_alter_table("shift_assignments") as batch:
        batch.drop_column("department_id")
