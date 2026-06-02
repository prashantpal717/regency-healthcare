"""Booking guard — anti-fake / no-show controls (M19.9-FIX6).

A single gate every booking path runs through so the rules can never drift
between surfaces (public doctor page, `/appointments` wizard, patient
portal, Aria). Front-desk walk-ins bypass it (a conscious override).

Three checks, in order, each raising a distinct domain error the routers
map to **409 Conflict** with a friendly message:

1. **Overlap** — the patient must not already hold an *active* appointment
   whose time window overlaps the new one on the **same date**, across
   *any* doctor / specialty and *either* mode. Active = ``confirmed`` /
   ``waiting`` / ``in_consultation`` (``completed`` / ``cancelled`` /
   ``no_show`` don't hold a slot). OPD window = its session's start–end;
   Teleconsult window = the slot's start–end.

2. **No-show soft-block** — a patient with ``>= NOSHOW_BLOCK_THRESHOLD``
   no-shows in the last ``NOSHOW_WINDOW_DAYS`` is blocked from *online*
   booking ("please call the front desk"). Walk-ins still work.

3. **Active-booking cap** — at most ``BOOKING_ACTIVE_CAP`` active upcoming
   appointments (OPD + Teleconsult combined) dated within the next
   ``BOOKING_WINDOW_DAYS``.

The guard is a read-then-insert check inside the booking transaction (OPD
already row-locks the session); fine for this app's scale.
"""

from __future__ import annotations

from datetime import date as date_cls, datetime, time, timedelta, timezone
from uuid import UUID

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.appointment import Appointment, AppointmentStatus
from app.models.opd_session import OpdSession
from app.models.slot import Slot

log = structlog.get_logger()

# Statuses that represent a live hold on a time window.
_ACTIVE = (
    AppointmentStatus.confirmed,
    AppointmentStatus.waiting,
    AppointmentStatus.in_consultation,
)


class OverlapError(Exception):
    """Patient already has an overlapping active appointment."""


class NoShowBlockError(Exception):
    """Patient is soft-blocked from online booking (too many no-shows)."""


class ActiveCapError(Exception):
    """Patient has reached the active-upcoming booking cap."""


def _overlaps(a_start: time, a_end: time, b_start: time, b_end: time) -> bool:
    """Half-open overlap on two same-date [start, end) windows."""
    return a_start < b_end and b_start < a_end


async def _has_overlap(
    patient_id: UUID, on_date: date_cls, start: time, end: time, db: AsyncSession
) -> bool:
    rows = (
        await db.execute(
            select(Appointment, Slot, OpdSession)
            .outerjoin(Slot, Appointment.slot_id == Slot.id)
            .outerjoin(OpdSession, Appointment.session_id == OpdSession.id)
            .where(
                Appointment.patient_id == patient_id,
                Appointment.appointment_date == on_date,
                Appointment.status.in_(_ACTIVE),
            )
        )
    ).all()
    for appt, slot, sess in rows:
        if slot is not None:
            w_start, w_end = slot.start_time, slot.end_time
        elif sess is not None:
            w_start, w_end = sess.start_time, sess.end_time
        else:
            # Defensive: no linked window — treat appointment_time as a point.
            w_start = w_end = appt.appointment_time
        if _overlaps(start, end, w_start, w_end):
            return True
    return False


async def _recent_no_shows(patient_id: UUID, db: AsyncSession) -> int:
    since = datetime.now(timezone.utc) - timedelta(days=settings.NOSHOW_WINDOW_DAYS)
    return int(
        (
            await db.execute(
                select(func.count(Appointment.id)).where(
                    Appointment.patient_id == patient_id,
                    Appointment.status == AppointmentStatus.no_show,
                    Appointment.no_show_at.is_not(None),
                    Appointment.no_show_at >= since,
                )
            )
        ).scalar()
        or 0
    )


async def _active_upcoming(patient_id: UUID, db: AsyncSession) -> int:
    today = date_cls.today()
    horizon = today + timedelta(days=settings.BOOKING_WINDOW_DAYS)
    return int(
        (
            await db.execute(
                select(func.count(Appointment.id)).where(
                    Appointment.patient_id == patient_id,
                    Appointment.status.in_(_ACTIVE),
                    Appointment.appointment_date >= today,
                    Appointment.appointment_date <= horizon,
                )
            )
        ).scalar()
        or 0
    )


async def assert_can_book(
    patient_id: UUID,
    on_date: date_cls,
    start: time,
    end: time,
    db: AsyncSession,
    *,
    is_walk_in: bool = False,
) -> dict:
    """Run the booking gate for a patient + target window.

    Walk-ins (front desk) bypass all three checks but still report an
    ``overlap_warning`` so the UI can surface a soft confirm.

    Raises :class:`OverlapError` / :class:`NoShowBlockError` /
    :class:`ActiveCapError` (online bookings only).

    Returns ``{"overlap_warning": bool}``.
    """
    overlap = await _has_overlap(patient_id, on_date, start, end, db)

    if is_walk_in:
        # Front-desk override: never blocked, but flag a genuine clash.
        return {"overlap_warning": overlap}

    if overlap:
        raise OverlapError(
            "This patient already has an appointment during this time. "
            "Please pick a different time."
        )

    if await _recent_no_shows(patient_id, db) >= settings.NOSHOW_BLOCK_THRESHOLD:
        raise NoShowBlockError(
            "Online booking is temporarily unavailable for this number due to "
            "recent missed appointments. Please call the front desk to book."
        )

    if await _active_upcoming(patient_id, db) >= settings.BOOKING_ACTIVE_CAP:
        raise ActiveCapError(
            f"You already have {settings.BOOKING_ACTIVE_CAP} upcoming appointments "
            f"in the next {settings.BOOKING_WINDOW_DAYS} days. Please attend or "
            "cancel one before booking another."
        )

    return {"overlap_warning": False}
