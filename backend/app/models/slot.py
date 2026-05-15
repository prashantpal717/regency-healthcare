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

from sqlalchemy import Boolean, Date, ForeignKey, Time, Uuid
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin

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
