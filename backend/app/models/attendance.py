"""Attendance & shift models (HR programme S2).

Shifts are the named work windows (e.g. Morning 08–16); shift assignments
place an employee on a shift for a given date (the roster); attendance
records capture the actual in/out + computed status for an employee-day.

See ``docs/employee-hr-erp-portal-design.md`` §5 (Attendance).
"""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime, time
from typing import TYPE_CHECKING

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    Time,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy import Enum as SAEnum
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.employee import Employee


class AttendanceStatus(str, enum.Enum):
    present = "present"
    absent = "absent"
    late = "late"
    half_day = "half_day"
    on_leave = "on_leave"
    week_off = "week_off"
    holiday = "holiday"


class AttendanceSource(str, enum.Enum):
    manual = "manual"          # HR/manager keyed it in
    imported = "import"        # CSV / biometric device import
    self_service = "self"      # employee self-punch (ESS)
    biometric = "biometric"    # real-time device (Phase 2)


class Shift(Base, TimestampMixin):
    """A named work window. ``hospital_id`` null = org-wide template."""

    __tablename__ = "shifts"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    hospital_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("hospitals.id"), nullable=True
    )
    name_en: Mapped[str] = mapped_column(String(80), nullable=False)
    name_hi: Mapped[str | None] = mapped_column(String(80), nullable=True)
    code: Mapped[str | None] = mapped_column(String(20), nullable=True)
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time] = mapped_column(Time, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class ShiftAssignment(Base, TimestampMixin):
    """Places an employee on a shift for a specific date (the roster)."""

    __tablename__ = "shift_assignments"
    __table_args__ = (
        UniqueConstraint("employee_id", "date", name="uq_shift_assignment_emp_date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("employees.id"), nullable=False, index=True
    )
    shift_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("shifts.id"), nullable=False
    )
    # Which ward/department this duty is for (P3.S2 clinical rostering). Null =
    # a general/non-clinical assignment (the S2 behaviour, preserved).
    department_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("departments.id"), nullable=True, index=True
    )
    date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    notes: Mapped[str | None] = mapped_column(String(200), nullable=True)

    employee: Mapped[Employee] = relationship("Employee", lazy="noload")
    shift: Mapped[Shift] = relationship("Shift", lazy="noload")


class AttendanceRecord(Base, TimestampMixin):
    """Actual attendance for one employee on one day (unique per employee-day)."""

    __tablename__ = "attendance_records"
    __table_args__ = (
        UniqueConstraint("employee_id", "date", name="uq_attendance_emp_date"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    employee_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("employees.id"), nullable=False, index=True
    )
    date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    check_in: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    check_out: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[AttendanceStatus] = mapped_column(
        SAEnum(AttendanceStatus, name="attendancestatus", native_enum=False), nullable=False
    )
    source: Mapped[AttendanceSource] = mapped_column(
        SAEnum(AttendanceSource, name="attendancesource", native_enum=False),
        default=AttendanceSource.manual,
        nullable=False,
    )
    worked_minutes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    is_regularized: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    regularization_reason: Mapped[str | None] = mapped_column(Text, nullable=True)
    marked_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )

    employee: Mapped[Employee] = relationship("Employee", lazy="noload")
