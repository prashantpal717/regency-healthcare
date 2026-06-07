"""HR programme S3 — Payroll engine.

Revision ID: 0030_payroll
Revises: 0029_attendance_leave
Create Date: 2026-06-07 09:00:00.000000

Adds salary_structures, salary_components, payroll_runs and payslips. Money
columns are integer paise. See ``docs/employee-hr-erp-portal-design.md`` §5
(Payroll).
"""
from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0030_payroll"
down_revision: str | None = "0029_attendance_leave"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)
_TS = sa.DateTime(timezone=True)
_NOW = sa.func.now()


def upgrade() -> None:
    op.create_table(
        "salary_structures",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("employee_id", _UUID, sa.ForeignKey("employees.id"), nullable=False),
        sa.Column("name", sa.String(120), server_default="Default", nullable=False),
        sa.Column("ctc_monthly_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("effective_from", sa.Date(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", _TS, server_default=_NOW, nullable=False),
        sa.Column("updated_at", _TS, server_default=_NOW, nullable=False),
    )
    op.create_index("ix_salary_structures_employee_id", "salary_structures", ["employee_id"])

    op.create_table(
        "salary_components",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("structure_id", _UUID, sa.ForeignKey("salary_structures.id"), nullable=False),
        sa.Column("code", sa.String(20), nullable=False),
        sa.Column("name_en", sa.String(80), nullable=False),
        sa.Column("name_hi", sa.String(80), nullable=True),
        sa.Column("component_type", sa.String(20), nullable=False),
        sa.Column("calc_type", sa.String(20), nullable=False),
        sa.Column("amount_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("percent", sa.Float(), server_default="0", nullable=False),
        sa.Column("is_taxable", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("sequence", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", _TS, server_default=_NOW, nullable=False),
        sa.Column("updated_at", _TS, server_default=_NOW, nullable=False),
    )
    op.create_index("ix_salary_components_structure_id", "salary_components", ["structure_id"])

    op.create_table(
        "payroll_runs",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=True),
        sa.Column("period_month", sa.Integer(), nullable=False),
        sa.Column("period_year", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), server_default="draft", nullable=False),
        sa.Column("run_date", _TS, nullable=True),
        sa.Column("gross_total_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("deductions_total_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("net_total_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("employee_count", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", _TS, server_default=_NOW, nullable=False),
        sa.Column("updated_at", _TS, server_default=_NOW, nullable=False),
        sa.UniqueConstraint(
            "period_year", "period_month", "hospital_id", name="uq_payroll_run_period"
        ),
    )

    op.create_table(
        "payslips",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("payroll_run_id", _UUID, sa.ForeignKey("payroll_runs.id"), nullable=False),
        sa.Column("employee_id", _UUID, sa.ForeignKey("employees.id"), nullable=False),
        sa.Column("employee_name", sa.String(160), nullable=False),
        sa.Column("period_month", sa.Integer(), nullable=False),
        sa.Column("period_year", sa.Integer(), nullable=False),
        sa.Column("total_calendar_days", sa.Integer(), server_default="0", nullable=False),
        sa.Column("paid_days", sa.Float(), server_default="0", nullable=False),
        sa.Column("lop_days", sa.Float(), server_default="0", nullable=False),
        sa.Column("gross_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("deductions_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("net_paise", sa.Integer(), server_default="0", nullable=False),
        sa.Column("earnings", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("deductions", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("created_at", _TS, server_default=_NOW, nullable=False),
        sa.Column("updated_at", _TS, server_default=_NOW, nullable=False),
        sa.UniqueConstraint("payroll_run_id", "employee_id", name="uq_payslip_run_emp"),
    )
    op.create_index("ix_payslips_payroll_run_id", "payslips", ["payroll_run_id"])
    op.create_index("ix_payslips_employee_id", "payslips", ["employee_id"])


def downgrade() -> None:
    op.drop_table("payslips")
    op.drop_table("payroll_runs")
    op.drop_table("salary_components")
    op.drop_table("salary_structures")
