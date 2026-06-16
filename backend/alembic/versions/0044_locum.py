"""HR programme P3.S4 — Locum / contract clinician management.

Revision ID: 0044_locum
Revises: 0043_oncall_cme
Create Date: 2026-06-16 11:20:00.000000

Adds the locum engagement lifecycle (``locum_engagements``) and the worked
sessions that drive per-session pay (``locum_sessions``). Money in integer
paise. See ``docs/employee-hr-erp-portal-design.md`` §9.
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0044_locum"
down_revision: str | None = "0043_oncall_cme"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "locum_engagements",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("employee_id", _UUID, sa.ForeignKey("employees.id"), nullable=False),
        sa.Column("department_id", _UUID, sa.ForeignKey("departments.id"), nullable=True),
        sa.Column("agency", sa.String(160), nullable=True),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=True),
        sa.Column("rate_basis", sa.String(20), server_default="per_shift", nullable=False),
        sa.Column("rate_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("status", sa.String(20), server_default="proposed", nullable=False),
        sa.Column("notes", sa.String(500), nullable=True),
        sa.Column("created_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("activated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_locum_engagements_employee_id", "locum_engagements", ["employee_id"])

    op.create_table(
        "locum_sessions",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("engagement_id", _UUID, sa.ForeignKey("locum_engagements.id"), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("units", sa.Float(), server_default="1", nullable=False),
        sa.Column("amount_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("notes", sa.String(300), nullable=True),
        sa.Column("is_paid", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_locum_sessions_engagement_id", "locum_sessions", ["engagement_id"])
    op.create_index("ix_locum_sessions_date", "locum_sessions", ["date"])


def downgrade() -> None:
    op.drop_table("locum_sessions")
    op.drop_table("locum_engagements")
