"""Slim OT (operation theatre) slate — IPD portal Phase 3 (D8).

Theatres + surgery bookings tied to an admission, feeding the doctor's
rounding list and the discharge EDD. Deliberately slim: pre-op checklist,
anaesthesia record, and CSSD stay with the future dedicated OT portal.

Design (per ``services/CLAUDE.md``): no FastAPI imports; domain errors as
``ValueError``/``LookupError``; no explicit audit calls (``AuditMiddleware``
captures row mutations on the route).
"""

from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.doctor import Doctor
from app.models.ipd import Admission
from app.models.ot import OtBooking, OtBookingStatus, OtTheatre
from app.models.patient import Patient


async def list_theatres(db: AsyncSession, *, hospital_id: UUID | None = None) -> list[dict]:
    stmt = select(OtTheatre).where(OtTheatre.is_active.is_(True))
    if hospital_id is not None:
        stmt = stmt.where(OtTheatre.hospital_id == hospital_id)
    theatres = (await db.execute(stmt.order_by(OtTheatre.code))).scalars().all()
    return [
        {
            "id": t.id, "hospital_id": t.hospital_id, "code": t.code,
            "name_en": t.name_en, "name_hi": t.name_hi, "is_active": t.is_active,
        }
        for t in theatres
    ]


async def _booking_dict(db: AsyncSession, booking: OtBooking) -> dict[str, Any]:
    admission = await db.get(Admission, booking.admission_id)
    patient = await db.get(Patient, admission.patient_id) if admission else None
    theatre = await db.get(OtTheatre, booking.theatre_id)
    surgeon = await db.get(Doctor, booking.surgeon_id)
    anaesthetist = (
        await db.get(Doctor, booking.anaesthetist_id) if booking.anaesthetist_id else None
    )
    return {
        "id": booking.id,
        "admission_id": booking.admission_id,
        "patient_name": patient.full_name if patient else None,
        "theatre_id": booking.theatre_id,
        "theatre_name": theatre.name_en if theatre else None,
        "surgeon_id": booking.surgeon_id,
        "surgeon_name": surgeon.full_name if surgeon else None,
        "anaesthetist_id": booking.anaesthetist_id,
        "anaesthetist_name": anaesthetist.full_name if anaesthetist else None,
        "procedure_name": booking.procedure_name,
        "scheduled_start": booking.scheduled_start,
        "scheduled_end": booking.scheduled_end,
        "status": booking.status.value,
        "notes": booking.notes,
    }


async def create_booking(
    db: AsyncSession,
    *,
    admission_id: UUID,
    theatre_id: UUID,
    surgeon_id: UUID,
    scheduled_start: datetime,
    scheduled_end: datetime,
    procedure_name: str,
    anaesthetist_id: UUID | None = None,
    notes: str | None = None,
    created_by: UUID | None = None,
) -> dict[str, Any]:
    """Book a theatre slot for an admitted patient's surgery.

    Raises:
        LookupError: Admission, theatre, or surgeon not found.
        ValueError: ``scheduled_end`` is not after ``scheduled_start``, the
            theatre is inactive, or the slot overlaps an existing
            non-cancelled booking in the same theatre.
    """
    if scheduled_end <= scheduled_start:
        raise ValueError("scheduled_end must be after scheduled_start")

    admission = await db.get(Admission, admission_id)
    if admission is None:
        raise LookupError("Admission not found")
    theatre = await db.get(OtTheatre, theatre_id)
    if theatre is None:
        raise LookupError("Theatre not found")
    if not theatre.is_active:
        raise ValueError("Theatre is out of service")
    surgeon = await db.get(Doctor, surgeon_id)
    if surgeon is None:
        raise LookupError("Surgeon not found")

    overlap = (
        await db.execute(
            select(OtBooking).where(
                OtBooking.theatre_id == theatre_id,
                OtBooking.status != OtBookingStatus.cancelled,
                OtBooking.scheduled_start < scheduled_end,
                OtBooking.scheduled_end > scheduled_start,
            )
        )
    ).scalar_one_or_none()
    if overlap is not None:
        raise ValueError("Theatre is already booked for an overlapping slot")

    booking = OtBooking(
        admission_id=admission_id,
        theatre_id=theatre_id,
        surgeon_id=surgeon_id,
        anaesthetist_id=anaesthetist_id,
        procedure_name=procedure_name,
        scheduled_start=scheduled_start,
        scheduled_end=scheduled_end,
        notes=notes,
        created_by=created_by,
        status=OtBookingStatus.scheduled,
    )
    db.add(booking)
    await db.flush()
    return await _booking_dict(db, booking)


async def list_bookings(
    db: AsyncSession,
    *,
    surgeon_id: UUID | None = None,
    admission_id: UUID | None = None,
    booking_status: str | None = None,
    on_date: date | None = None,
) -> list[dict[str, Any]]:
    """List bookings — ``surgeon_id`` + ``on_date`` is the doctor's rounding-
    list query (today's surgeries for this surgeon)."""
    stmt = select(OtBooking)
    if surgeon_id is not None:
        stmt = stmt.where(OtBooking.surgeon_id == surgeon_id)
    if admission_id is not None:
        stmt = stmt.where(OtBooking.admission_id == admission_id)
    if booking_status is not None:
        stmt = stmt.where(OtBooking.status == booking_status)
    if on_date is not None:
        day_start = datetime.combine(on_date, time.min, tzinfo=timezone.utc)
        stmt = stmt.where(
            OtBooking.scheduled_start >= day_start,
            OtBooking.scheduled_start < day_start + timedelta(days=1),
        )
    rows = (await db.execute(stmt.order_by(OtBooking.scheduled_start.asc()))).scalars().all()
    return [await _booking_dict(db, b) for b in rows]


_VALID_TRANSITIONS: dict[OtBookingStatus, tuple[OtBookingStatus, ...]] = {
    OtBookingStatus.scheduled: (OtBookingStatus.in_progress, OtBookingStatus.cancelled),
    OtBookingStatus.in_progress: (OtBookingStatus.completed, OtBookingStatus.cancelled),
    OtBookingStatus.completed: (),
    OtBookingStatus.cancelled: (),
}


async def update_booking_status(
    db: AsyncSession, booking_id: UUID, *, new_status: str
) -> dict[str, Any]:
    """Move a booking scheduled → in_progress → completed, or → cancelled.

    Raises:
        LookupError: Booking not found.
        ValueError: The transition isn't allowed from the current status.
    """
    booking = await db.get(OtBooking, booking_id)
    if booking is None:
        raise LookupError("Booking not found")
    target = OtBookingStatus(new_status)
    allowed = _VALID_TRANSITIONS[booking.status]
    if target not in allowed:
        raise ValueError(f"Cannot move booking from {booking.status.value} to {target.value}")
    booking.status = target
    await db.flush()
    return await _booking_dict(db, booking)
