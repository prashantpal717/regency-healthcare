"""HR programme — Payroll anomaly detection (AI-assisted, HITL-gated).

Adds ``payroll_anomalies``: one suspicious finding per payslip within a run
(net-pay swing, peer outlier, negative net, missing/oversized deductions).
Findings are created ``flagged`` and a payroll admin acknowledges or dismisses
each (the HITL gate). Portable SQLAlchemy 2 types only; numeric evidence in the
``detail`` JSON, money in integer paise. See
``docs/employee-hr-erp-portal-design.md`` §8.
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0046_payroll_anomaly"
down_revision: str | None = "0045_recruitment"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    op.create_table(
        "payroll_anomalies",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("payroll_run_id", _UUID, sa.ForeignKey("payroll_runs.id"), nullable=False),
        sa.Column("payslip_id", _UUID, sa.ForeignKey("payslips.id"), nullable=True),
        sa.Column("employee_id", _UUID, sa.ForeignKey("employees.id"), nullable=False),
        sa.Column("employee_name", sa.String(160), nullable=False),
        sa.Column("anomaly_type", sa.String(30), nullable=False),
        sa.Column("severity", sa.String(10), nullable=False),
        sa.Column("score", sa.Float(), server_default="0", nullable=False),
        sa.Column("detail", sa.JSON(), server_default="{}", nullable=False),
        sa.Column("status", sa.String(15), server_default="flagged", nullable=False),
        sa.Column("reviewed_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_payroll_anomalies_run_id", "payroll_anomalies", ["payroll_run_id"])
    op.create_index("ix_payroll_anomalies_employee_id", "payroll_anomalies", ["employee_id"])


def downgrade() -> None:
    op.drop_index("ix_payroll_anomalies_employee_id", table_name="payroll_anomalies")
    op.drop_index("ix_payroll_anomalies_run_id", table_name="payroll_anomalies")
    op.drop_table("payroll_anomalies")
