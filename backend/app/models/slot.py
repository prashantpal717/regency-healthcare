"""Time-slot model for doctor availability.

Each slot represents a bookable time window (``start_time`` –
``end_time``) on a specific ``date`` for a given doctor.  Booking an
appointment flips ``is_booked`` to ``True`` and sets ``appointment_id``
to the linked appointment.

The ``appointment_id`` FK creates a circular reference with the
``appointments`` table (which also has a ``slot_id`` FK).  Both FKs are
nullable so rows can be inserted in either order; the migration handles
this with deferred constraints where supported.
"""

from __future__ import annotations

import uuid
from datetime import date, time
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Boolean, Date, Enum as SAEnum, ForeignKey, String, Time, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin
from app.models.doctor_availability import AvailabilityMode

if TYPE_CHECKING:
    from app.models.doctor import Doctor
    from app.models.appointment import Appointment


class Slot(Base, TimestampMixin):
    __tablename__ = "slots"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    doctor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("doctors.id"), nullable=False, index=True
    )
    date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time] = mapped_column(Time, nullable=False)
    is_booked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    # M19.9 Phase 1 — distinguish "blocked by doctor" from "booked by
    # patient". State machine: AVAILABLE (both false) | BOOKED
    # (is_booked + appointment_id set) | BLOCKED (is_blocked +
    # block_reason). The two flags are mutually exclusive — enforced in
    # the doctor-schedule service.
    is_blocked: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    block_reason: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    # M19.9 P2A — Slots are Teleconsult-only going forward. Existing rows
    # backfill to TELECONSULT. Legacy OPD-mode slots (if any) stay readable
    # but new OPD bookings go through OpdSession tokens, not slots.
    mode: Mapped[AvailabilityMode] = mapped_column(
        SAEnum(AvailabilityMode, name="availabilitymode", native_enum=False),
        nullable=False,
        default=AvailabilityMode.TELECONSULT,
    )
    # Circular FK resolved after appointments table exists
    appointment_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("appointments.id"), nullable=True
    )

    doctor: Mapped[Doctor] = relationship(
        "Doctor", back_populates="slots", lazy="noload"
    )
    appointment: Mapped[Optional[Appointment]] = relationship(
        "Appointment", foreign_keys=[appointment_id], lazy="noload"
    )
