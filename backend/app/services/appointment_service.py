"""Appointment booking and lifecycle service.

Owns the appointment state machine (``confirmed → completed / cancelled
/ no_show``) and the slot-reservation logic.

- ``get_available_slots()`` — unbooked slots for a doctor on a date.
- ``book_appointment()`` — atomic: mark slot booked + create appointment row.
- ``cancel_appointment()`` — release the slot and set status.
"""

from __future__ import annotations

from datetime import date
from typing import Any
from uuid import UUID

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.appointment import Appointment, AppointmentStatus, AppointmentType
from app.models.doctor import Doctor
from app.models.hospital import Hospital
from app.models.slot import Slot
from app.models.specialty import Specialty


async def get_available_slots(
    doctor_id: UUID, slot_date: date, db: AsyncSession
) -> list[Slot]:
    return list(
        (
            await db.execute(
                select(Slot)
                .where(
                    Slot.doctor_id == doctor_id,
                    Slot.date == slot_date,
                    Slot.is_booked.is_(False),
                )
                .order_by(Slot.start_time)
            )
        ).scalars().all()
    )


async def book_appointment(
    patient_id: UUID,
    doctor_id: UUID,
    slot_id: UUID,
    chief_complaint: str | None,
    appt_type: str,
    db: AsyncSession,
    *,
    is_walk_in: bool = False,
) -> dict[str, Any]:
    # Load slot and verify it's free
    slot = (
        await db.execute(select(Slot).where(Slot.id == slot_id))
    ).scalar_one_or_none()
    if not slot:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Slot not found")
    if slot.is_booked:
        raise HTTPException(status.HTTP_409_CONFLICT, "Slot already booked")

    # Load doctor to get hospital
    doctor = (
        await db.execute(select(Doctor).where(Doctor.id == doctor_id))
    ).scalar_one_or_none()
    if not doctor:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Doctor not found")

    # Anti-fake / no-show guard (M19.9-FIX6): overlap + no-show + active cap.
    # This file already speaks HTTPException, so translate the guard's domain
    # errors here → 409. Front-desk walk-ins (``is_walk_in=True``, M19.10)
    # bypass all three checks but still surface an ``overlap_warning``.
    from app.services import booking_guard
    try:
        guard = await booking_guard.assert_can_book(
            patient_id, slot.date, slot.start_time, slot.end_time, db,
            is_walk_in=is_walk_in,
        )
    except (
        booking_guard.OverlapError,
        booking_guard.NoShowBlockError,
        booking_guard.ActiveCapError,
    ) as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc

    appt = Appointment(
        patient_id=patient_id,
        doctor_id=doctor_id,
        slot_id=slot_id,
        hospital_id=doctor.hospital_id,
        type=AppointmentType(appt_type),
        status=AppointmentStatus.confirmed,
        chief_complaint=chief_complaint,
        appointment_date=slot.date,
        appointment_time=slot.start_time,
        is_walk_in=is_walk_in,
    )
    db.add(appt)
    await db.flush()

    slot.is_booked = True
    slot.appointment_id = appt.id

    await db.commit()
    await db.refresh(appt)

    # Build response
    row = (
        await db.execute(
            select(Appointment, Doctor, Specialty, Hospital)
            .join(Doctor, Appointment.doctor_id == Doctor.id)
            .join(Specialty, Doctor.specialty_id == Specialty.id)
            .join(Hospital, Appointment.hospital_id == Hospital.id)
            .where(Appointment.id == appt.id)
        )
    ).one()

    result = _appt_to_dict(row, slot)
    result["overlap_warning"] = guard["overlap_warning"]
    return result


async def get_appointment(appointment_id: UUID, db: AsyncSession) -> dict[str, Any] | None:
    row = (
        await db.execute(
            select(Appointment, Doctor, Specialty, Hospital)
            .join(Doctor, Appointment.doctor_id == Doctor.id)
            .join(Specialty, Doctor.specialty_id == Specialty.id)
            .join(Hospital, Appointment.hospital_id == Hospital.id)
            .where(Appointment.id == appointment_id)
        )
    ).one_or_none()
    if not row:
        return None

    slot = (
        await db.execute(select(Slot).where(Slot.id == row.Appointment.slot_id))
    ).scalar_one_or_none()
    return _appt_to_dict(row, slot)


async def cancel_appointment(
    appointment_id: UUID, reason: str | None, db: AsyncSession
) -> None:
    appt = (
        await db.execute(select(Appointment).where(Appointment.id == appointment_id))
    ).scalar_one_or_none()
    if not appt:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Appointment not found")
    if appt.status == AppointmentStatus.cancelled:
        raise HTTPException(status.HTTP_409_CONFLICT, "Already cancelled")

    appt.status = AppointmentStatus.cancelled
    if reason:
        appt.notes = reason

    # Free the slot
    slot = (
        await db.execute(select(Slot).where(Slot.id == appt.slot_id))
    ).scalar_one_or_none()
    if slot:
        slot.is_booked = False
        slot.appointment_id = None

    await db.commit()


def _appt_to_dict(row: Any, slot: Slot | None) -> dict[str, Any]:
    return {
        "id": row.Appointment.id,
        "patient_id": row.Appointment.patient_id,
        "doctor_id": row.Appointment.doctor_id,
        "doctor_name": row.Doctor.full_name,
        "specialty_name_en": row.Specialty.name_en,
        "hospital_name_en": row.Hospital.name_en,
        "type": row.Appointment.type.value,
        "status": row.Appointment.status.value,
        "appointment_date": row.Appointment.appointment_date,
        "appointment_time": row.Appointment.appointment_time,
        "chief_complaint": row.Appointment.chief_complaint,
        "notes": row.Appointment.notes,
        # M19.9 P2B — OPD token fields (null for Teleconsult/legacy).
        "token_number": row.Appointment.token_number,
        "estimated_visit_time": row.Appointment.estimated_visit_time,
        "is_walk_in": row.Appointment.is_walk_in,
        "checked_in_at": row.Appointment.checked_in_at,  # M19.10
        "slot": {
            "id": slot.id,
            "doctor_id": slot.doctor_id,
            "date": slot.date,
            "start_time": slot.start_time,
            "end_time": slot.end_time,
            "is_booked": slot.is_booked,
        }
        if slot
        else None,
    }
