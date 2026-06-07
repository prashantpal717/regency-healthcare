"""Payroll models (HR programme S3 — payroll engine).

A :class:`SalaryStructure` is a per-employee, effective-dated set of
:class:`SalaryComponent` rows (earning/deduction heads). A
:class:`PayrollRun` processes a month for many employees, producing one
:class:`Payslip` per employee with a frozen snapshot of its earning and
deduction line items.

Money invariant: every monetary column is an **integer number of paise**
(reuse ``app.services.billing.money``). Statutory components (PF/ESIC/PT/TDS)
are injected by S4 — S3 ships the generic engine + payslip only. See
``docs/employee-hr-erp-portal-design.md`` §5 (Payroll).
"""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.employee import Employee


class ComponentType(str, enum.Enum):
    earning = "earning"
    deduction = "deduction"


class CalcType(str, enum.Enum):
    """How a component's monthly amount is derived."""

    fixed = "fixed"                      # ``amount_paise`` per month
    percent_of_basic = "percent_of_basic"  # ``percent`` of the Basic earning
    percent_of_ctc = "percent_of_ctc"    # ``percent`` of monthly CTC (Basic driver)


class PayrollRunStatus(str, enum.Enum):
    draft = "draft"          # computed, editable, not visible to ESS
    finalised = "finalised"  # locked; payslips visible to employees
    paid = "paid"            # disbursed


class SalaryStructure(Base, TimestampMixin):
    """A per-employee, effective-dated salary template."""

    __tablename__ = "salary_structures"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("employees.id"), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(120), nullable=False, default="Default")
    # Monthly CTC in paise — the driver for percent_of_ctc components.
    ctc_monthly_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    effective_from: Mapped[date | None] = mapped_column(Date, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    employee: Mapped[Employee] = relationship("Employee", lazy="noload")
    components: Mapped[list[SalaryComponent]] = relationship(
        "SalaryComponent", back_populates="structure", lazy="noload"
    )


class SalaryComponent(Base, TimestampMixin):
    """One earning or deduction head within a salary structure."""

    __tablename__ = "salary_components"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    structure_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("salary_structures.id"),
        nullable=False,
        index=True,
    )
    code: Mapped[str] = mapped_column(String(20), nullable=False)
    name_en: Mapped[str] = mapped_column(String(80), nullable=False)
    name_hi: Mapped[str | None] = mapped_column(String(80), nullable=True)
    component_type: Mapped[ComponentType] = mapped_column(
        SAEnum(ComponentType, name="componenttype", native_enum=False), nullable=False
    )
    calc_type: Mapped[CalcType] = mapped_column(
        SAEnum(CalcType, name="calctype", native_enum=False), nullable=False
    )
    amount_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    percent: Mapped[float] = mapped_column(Float, default=0, nullable=False)
    is_taxable: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    sequence: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    structure: Mapped[SalaryStructure] = relationship(
        "SalaryStructure", back_populates="components", lazy="noload"
    )


class PayrollRun(Base, TimestampMixin):
    """A monthly payroll execution producing payslips for many employees."""

    __tablename__ = "payroll_runs"
    __table_args__ = (
        UniqueConstraint(
            "period_year", "period_month", "hospital_id", name="uq_payroll_run_period"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    hospital_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("hospitals.id"), nullable=True
    )
    period_month: Mapped[int] = mapped_column(Integer, nullable=False)
    period_year: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[PayrollRunStatus] = mapped_column(
        SAEnum(PayrollRunStatus, name="payrollrunstatus", native_enum=False),
        default=PayrollRunStatus.draft,
        nullable=False,
    )
    run_date: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    gross_total_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    deductions_total_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    net_total_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    employee_count: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )


class Payslip(Base, TimestampMixin):
    """One employee's payslip within a run — frozen line-item snapshot."""

    __tablename__ = "payslips"
    __table_args__ = (
        UniqueConstraint("payroll_run_id", "employee_id", name="uq_payslip_run_emp"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    payroll_run_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("payroll_runs.id"),
        nullable=False,
        index=True,
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("employees.id"), nullable=False, index=True
    )
    employee_name: Mapped[str] = mapped_column(String(160), nullable=False)
    period_month: Mapped[int] = mapped_column(Integer, nullable=False)
    period_year: Mapped[int] = mapped_column(Integer, nullable=False)
    total_calendar_days: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    paid_days: Mapped[float] = mapped_column(Float, default=0, nullable=False)
    lop_days: Mapped[float] = mapped_column(Float, default=0, nullable=False)
    gross_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    deductions_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    net_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # Frozen line items: [{code, name_en, name_hi, amount_paise}].
    earnings: Mapped[list[Any]] = mapped_column(JSON, server_default="[]", nullable=False)
    deductions: Mapped[list[Any]] = mapped_column(JSON, server_default="[]", nullable=False)
    # Employer-side statutory contributions (PF/ESIC employer share) — not
    # deducted from the employee; captured for compliance reporting (S4).
    employer_contributions: Mapped[list[Any]] = mapped_column(
        JSON, server_default="[]", nullable=False
    )

    employee: Mapped[Employee] = relationship("Employee", lazy="noload")
