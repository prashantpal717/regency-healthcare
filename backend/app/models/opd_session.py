"""OPD session model — materialised per-date OPD queue (M19.9 Phase 2A).

An :class:`OpdSession` is a concrete, dated instance of a doctor's OPD
:class:`~app.models.doctor_availability.DoctorAvailability` window. It is
materialised ahead of time (nightly job in P2B; for P2A the seed script
creates them) for every working day in a forward window.

It holds the **atomic token counter** for the session. Token issuance
(P2B) increments ``tokens_issued`` under a row lock (``SELECT … FOR
UPDATE``) so two concurrent bookings can't grab the same number, and the
booking is rejected once ``tokens_issued >= max_capacity``.

``max_capacity`` is copied from the availability rule at materialisation
time — it is the doctor's binding decision on how many patients they will
screen (see the INVARIANT in ``docs/dual-mode-scheduling-design.md``). The
doctor can adjust it mid-session via the queue orchestrator (P2C); it can
never be lowered below ``tokens_issued``.

Status lifecycle::

    SCHEDULED ──(doctor calls 1st token)──► ACTIVE ──(last token done /
                                                      manual close /
                                                      end+30min)──► CLOSED
"""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime, time
from typing import TYPE_CHECKING, Optional

from sqlalchemy import (
    Date,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    SmallInteger,
    Time,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.doctor import Doctor


class OpdSessionStatus(str, enum.Enum):
    SCHEDULED = "SCHEDULED"  # materialised, accepting bookings, not yet started
    ACTIVE = "ACTIVE"        # doctor has called the first token
    CLOSED = "CLOSED"        # finished — no more bookings, no more calls


class OpdSession(Base, TimestampMixin):
    """One dated OPD session for a doctor with its running token counter."""

    __tablename__ = "opd_session"
    __table_args__ = (
        UniqueConstraint("doctor_id", "session_date", "start_time", name="uq_session_doc_date_start"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    doctor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("doctors.id"), nullable=False, index=True
    )
    session_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    start_time: Mapped[time] = mapped_column(Time, nullable=False)
    end_time: Mapped[time] = mapped_column(Time, nullable=False)
    # Doctor's chosen patient cap = max tokens that can be issued.
    max_capacity: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    # Last token number issued (#N). Atomic-incremented at booking.
    tokens_issued: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    # Monotonic count of completed consultations — feeds analytics.
    tokens_completed: Mapped[int] = mapped_column(SmallInteger, nullable=False, default=0)
    # The token currently In-Consultation (doctor's "Call Next"); null when idle.
    current_serving_token: Mapped[Optional[int]] = mapped_column(SmallInteger, nullable=True)
    status: Mapped[OpdSessionStatus] = mapped_column(
        SAEnum(OpdSessionStatus, name="opdsessionstatus", native_enum=False),
        nullable=False,
        default=OpdSessionStatus.SCHEDULED,
    )
    session_started_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    session_ended_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    doctor: Mapped[Doctor] = relationship("Doctor", lazy="noload")
