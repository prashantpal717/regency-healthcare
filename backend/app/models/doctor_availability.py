"""Doctor availability models — dual-mode scheduling (M19.9 Phase 2A).

Two tables:

- :class:`DoctorAvailability` — the recurring **weekly template**. One row
  per ``(doctor, weekday, mode, time-block)``. A doctor declares, per
  weekday, the time windows they work and whether each window is OPD
  (token queue) or Teleconsult (fixed slots).

- :class:`AvailabilityOverride` — **one-off date-specific** changes that win
  over the recurring template for a single date (cancel a Wednesday,
  add a Saturday camp).

Mode invariants (enforced in ``doctor_availability_service``, NOT the DB —
the columns are nullable so a single table holds both modes):

- ``mode == OPD``  → ``max_capacity`` required (> 0), ``slot_duration_minutes`` null.
  The doctor's ``max_capacity`` is **the** source of truth for how many
  tokens can be issued (see the INVARIANT in
  ``docs/dual-mode-scheduling-design.md``).
- ``mode == TELECONSULT`` → ``slot_duration_minutes`` required,
  ``max_capacity`` null. Slot count is derived (window ÷ slot_duration).

Non-overlap rule: for a single doctor + weekday, no two rows' ``[start_time,
end_time)`` windows may overlap — **across modes**. You cannot run an OPD
window 09:00-11:00 and a Teleconsult window 10:00-12:00 on the same day.
"""

from __future__ import annotations

import enum
import uuid
from datetime import date, time
from typing import TYPE_CHECKING, Optional

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    Enum as SAEnum,
    ForeignKey,
    SmallInteger,
    String,
    Time,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.doctor import Doctor


class AvailabilityMode(str, enum.Enum):
    """Consultation mode for an availability window."""
    OPD = "OPD"                  # token-queue, doctor-set capacity, no fixed slots
    TELECONSULT = "TELECONSULT"  # fixed-length slots booked by exact time


class AvailabilityOverrideAction(str, enum.Enum):
    """What a one-off override does to a specific date."""
    CANCEL_ALL = "CANCEL_ALL"   # doctor is off this date — ignore the weekly template
    ADD_WINDOW = "ADD_WINDOW"   # add an extra window this date (mirror columns filled)


class DoctorAvailability(Base, TimestampMixin):
    """One recurring weekly availability window for a doctor."""

    __tablename__ = "doctor_availability"
    __table_args__ = (
        UniqueConstraint("doctor_id", "weekday", "start_time", name="uq_avail_doctor_day_start"),
        CheckConstraint("weekday >= 0 AND weekday <= 6", name="ck_avail_weekday"),
        CheckConstraint("end_time > start_time", name="ck_avail_window"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    doctor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("doctors.id"), nullable=False, index=True
    )
    # 0 = Monday … 6 = Sunday (matches Python's date.weekday()).
    weekday: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    mode: Mapped[AvailabilityMode] = mapped_column(
        SAEnum(AvailabilityMode, name="availabilitymode", native_enum=False), nullable=False
    )
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time] = mapped_column(Time, nullable=False)
    # Teleconsult only — null for OPD.
    slot_duration_minutes: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)
    # OPD only — the doctor's chosen patient cap = max tokens. Null for Teleconsult.
    max_capacity: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    doctor: Mapped[Doctor] = relationship("Doctor", lazy="noload")


class AvailabilityOverride(Base, TimestampMixin):
    """A one-off date-specific availability change.

    ``action = CANCEL_ALL`` → the doctor's whole recurring template is
    suppressed for ``override_date``; the mirror columns stay null.

    ``action = ADD_WINDOW`` → an extra window is added for that date; the
    mirror columns (``mode``, ``start_time``, ``end_time``,
    ``slot_duration_minutes`` / ``max_capacity``) describe it, following
    the same OPD/Teleconsult invariants as ``DoctorAvailability``.
    """

    __tablename__ = "availability_override"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    doctor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("doctors.id"), nullable=False, index=True
    )
    override_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    action: Mapped[AvailabilityOverrideAction] = mapped_column(
        SAEnum(AvailabilityOverrideAction, name="availabilityoverrideaction", native_enum=False),
        nullable=False,
    )
    # Mirror columns — only filled when action = ADD_WINDOW.
    mode: Mapped[Optional[AvailabilityMode]] = mapped_column(
        SAEnum(AvailabilityMode, name="availabilitymode", native_enum=False), nullable=True
    )
    start_time: Mapped[Optional[time]] = mapped_column(Time, nullable=True)
    end_time: Mapped[Optional[time]] = mapped_column(Time, nullable=True)
    slot_duration_minutes: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)
    max_capacity: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)
    reason: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)

    doctor: Mapped[Doctor] = relationship("Doctor", lazy="noload")
