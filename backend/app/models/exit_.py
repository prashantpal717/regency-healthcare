"""Employee exit + Full & Final (FnF) settlement models (HR programme Phase 2).

The lifecycle bookend to onboarding:

* :class:`ExitCase` — one employee's exit, moving
  ``initiated → clearance → settlement → completed`` (or ``cancelled``). It
  carries the computed FnF snapshot (all money in integer **paise**), whose
  deductions **auto-pull** the employee's outstanding loans and whose payables
  auto-pull their approved-but-unpaid reimbursements.
* :class:`ClearanceItem` — one department's sign-off on the exit checklist.

On completion the linked :class:`~app.models.employee.Employee` is set to
``exited`` with a ``date_of_exit``. Portable SQLAlchemy 2 types only; every
mutation is audited by the service.
"""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime
from typing import TYPE_CHECKING

from sqlalchemy import Date, DateTime, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.employee import Employee


class ExitType(str, enum.Enum):
    resignation = "resignation"
    termination = "termination"
    retirement = "retirement"
    end_of_contract = "end_of_contract"
    absconding = "absconding"


class ExitStatus(str, enum.Enum):
    initiated = "initiated"      # exit logged, clearance pending
    clearance = "clearance"      # clearance in progress
    settlement = "settlement"    # cleared; FnF computed / under review
    completed = "completed"      # FnF paid, employee exited
    cancelled = "cancelled"      # exit withdrawn


class SettlementStatus(str, enum.Enum):
    pending = "pending"      # not yet computed
    computed = "computed"    # FnF drafted, awaiting approval
    approved = "approved"    # approved, awaiting payout
    paid = "paid"            # disbursed


class ClearanceStatus(str, enum.Enum):
    pending = "pending"
    cleared = "cleared"
    blocked = "blocked"


class ExitCase(Base, TimestampMixin):
    """One employee's exit + FnF settlement."""

    __tablename__ = "exit_cases"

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
    exit_type: Mapped[ExitType] = mapped_column(
        SAEnum(ExitType, name="exittype", native_enum=False),
        default=ExitType.resignation,
        nullable=False,
    )
    reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    notice_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    last_working_day: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[ExitStatus] = mapped_column(
        SAEnum(ExitStatus, name="exitstatus", native_enum=False),
        default=ExitStatus.initiated,
        nullable=False,
    )
    assigned_hr_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )

    # ── FnF settlement snapshot (paise) ──
    settlement_status: Mapped[SettlementStatus] = mapped_column(
        SAEnum(SettlementStatus, name="settlementstatus", native_enum=False),
        default=SettlementStatus.pending,
        nullable=False,
    )
    # Earnings entered by HR.
    final_salary_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    leave_encashment_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    gratuity_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    bonus_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # Auto-pulled payable: approved-but-unpaid reimbursements.
    reimbursement_payable_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # Deductions: loan_recovery is auto-pulled from active loans.
    loan_recovery_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    notice_recovery_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    other_deduction_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    gross_settlement_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    net_settlement_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    settlement_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )

    clearance_items: Mapped[list[ClearanceItem]] = relationship(
        "ClearanceItem", back_populates="exit_case", lazy="noload"
    )
    employee: Mapped[Employee] = relationship("Employee", lazy="noload")


class ClearanceItem(Base, TimestampMixin):
    """One department's clearance sign-off within an exit case."""

    __tablename__ = "exit_clearance_items"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    exit_case_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("exit_cases.id"),
        nullable=False, index=True,
    )
    department: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[ClearanceStatus] = mapped_column(
        SAEnum(ClearanceStatus, name="clearancestatus", native_enum=False),
        default=ClearanceStatus.pending,
        nullable=False,
    )
    note: Mapped[str | None] = mapped_column(Text, nullable=True)
    cleared_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    order_index: Mapped[int] = mapped_column(Integer, default=0, nullable=False)

    exit_case: Mapped[ExitCase] = relationship(
        "ExitCase", back_populates="clearance_items", lazy="noload"
    )
