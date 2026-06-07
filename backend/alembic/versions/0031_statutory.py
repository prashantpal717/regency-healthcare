"""HR programme S4 — Statutory compliance.

Revision ID: 0031_statutory
Revises: 0030_payroll
Create Date: 2026-06-07 11:00:00.000000

Adds statutory_configs (effective-dated PF/ESIC/PT/LWF/TDS parameters) and an
employer_contributions JSON column on payslips. See
``docs/employee-hr-erp-portal-design.md`` §6.
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0031_statutory"
down_revision: str | None = "0030_payroll"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)
_TS = sa.DateTime(timezone=True)
_NOW = sa.func.now()


def upgrade() -> None:
    op.create_table(
        "statutory_configs",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("statute", sa.String(10), nullable=False),
        sa.Column("state", sa.String(60), nullable=True),
        sa.Column("label", sa.String(120), nullable=False),
        sa.Column("params", sa.JSON(), server_default="{}", nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", _TS, server_default=_NOW, nullable=False),
        sa.Column("updated_at", _TS, server_default=_NOW, nullable=False),
    )
    op.create_index("ix_statutory_configs_statute", "statutory_configs", ["statute"])
    op.create_index("ix_statutory_configs_state", "statutory_configs", ["state"])

    op.add_column(
        "payslips",
        sa.Column("employer_contributions", sa.JSON(), server_default="[]", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("payslips", "employer_contributions")
    op.drop_table("statutory_configs")
