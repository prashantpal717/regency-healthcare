"""Employee loan / salary-advance models (HR programme Phase 2).

Employees request a loan or salary advance; HR/finance approves (fixing the
interest rate, tenure and EMI), disburses it — which generates an EMI schedule
— and records repayments until the loan closes:

* :class:`EmployeeLoan` — one loan, moving
  ``requested → approved → active → closed`` (or ``rejected`` / ``cancelled``).
* :class:`LoanRepayment` — a single scheduled EMI instalment.

Money is stored as integer **paise** (repo convention). Interest is a simple
flat rate. Portable SQLAlchemy 2 types only; every mutation is audited.
"""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime
from typing import TYPE_CHECKING

from sqlalchemy import Date, DateTime, Float, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.employee import Employee


class LoanType(str, enum.Enum):
    salary_advance = "salary_advance"
    personal = "personal"
    emergency = "emergency"
    festival = "festival"
    other = "other"


class LoanStatus(str, enum.Enum):
    requested = "requested"    # employee raised it
    approved = "approved"      # approved, awaiting disbursement
    rejected = "rejected"
    cancelled = "cancelled"    # withdrawn by the employee before approval
    active = "active"          # disbursed, repayment in progress
    closed = "closed"          # fully repaid


class RepaymentStatus(str, enum.Enum):
    scheduled = "scheduled"
    paid = "paid"
    waived = "waived"


class EmployeeLoan(Base, TimestampMixin):
    """One employee loan / salary advance."""

    __tablename__ = "employee_loans"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("employees.id"), nullable=False, index=True
    )
    employee_name: Mapped[str] = mapped_column(String(160), nullable=False)
    hospital_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("hospitals.id"), nullable=True
    )
    loan_type: Mapped[LoanType] = mapped_column(
        SAEnum(LoanType, name="loantype", native_enum=False),
        default=LoanType.salary_advance,
        nullable=False,
    )
    principal_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    interest_rate: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)  # flat % p.a.
    tenure_months: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    emi_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_payable_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    outstanding_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    status: Mapped[LoanStatus] = mapped_column(
        SAEnum(LoanStatus, name="loanstatus", native_enum=False),
        default=LoanStatus.requested,
        nullable=False,
    )
    review_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    approved_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    disbursed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    repayments: Mapped[list[LoanRepayment]] = relationship(
        "LoanRepayment", back_populates="loan", lazy="noload"
    )
    employee: Mapped[Employee] = relationship("Employee", lazy="noload")


class LoanRepayment(Base, TimestampMixin):
    """A single EMI instalment in a loan's repayment schedule."""

    __tablename__ = "loan_repayments"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    loan_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("employee_loans.id"),
        nullable=False, index=True,
    )
    installment_no: Mapped[int] = mapped_column(Integer, nullable=False)
    due_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    amount_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[RepaymentStatus] = mapped_column(
        SAEnum(RepaymentStatus, name="repaymentstatus", native_enum=False),
        default=RepaymentStatus.scheduled,
        nullable=False,
    )
    paid_on: Mapped[date | None] = mapped_column(Date, nullable=True)

    loan: Mapped[EmployeeLoan] = relationship(
        "EmployeeLoan", back_populates="repayments", lazy="noload"
    )
