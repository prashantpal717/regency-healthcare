"""HR programme S4.1 — TDS (employee tax regime + declarations).

Revision ID: 0032_tax_regime
Revises: 0031_statutory
Create Date: 2026-06-07 13:00:00.000000

Adds tax_regime + declared_deductions_paise to employees, used by TDS
computation. See ``docs/employee-hr-erp-portal-design.md`` §6.
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0032_tax_regime"
down_revision: str | None = "0031_statutory"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "employees",
        sa.Column("tax_regime", sa.String(10), server_default="new", nullable=False),
    )
    op.add_column(
        "employees",
        sa.Column("declared_deductions_paise", sa.Integer(), server_default="0", nullable=False),
    )


def downgrade() -> None:
    op.drop_column("employees", "declared_deductions_paise")
    op.drop_column("employees", "tax_regime")
