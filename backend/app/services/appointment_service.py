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

import structlog
from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.appointment import Appointment, AppointmentStatus, AppointmentType
from app.models.doctor import Doctor
from app.models.hospital import Hospital
from app.models.notification import NotificationEventType
from app.models.patient import Patient
from app.models.slot import Slot
from app.models.specialty import Specialty

log = structlog.get_logger()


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
    # Load slot and verify it's free. ``with_for_update()`` row-locks the
    # slot for the rest of this transaction so two concurrent requests for
    # the same slot can't both pass the ``is_booked`` check before either
    # commits (QA audit 2026-07 — the OPD token path already row-locks its
    # session; this closes the same TOCTOU gap on the teleconsult path).
    # SQLite (pytest) silently ignores FOR UPDATE — no cross-DB issue.
    slot = (
        await db.execute(select(Slot).where(Slot.id == slot_id).with_for_update())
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

    # Aria-on-WhatsApp Phase 5 — confirm the booking to the patient (in-app +
    # WhatsApp). Best-effort: a notification failure must never fail a booking
    # that has already committed above.
    try:
        await _notify_appointment_confirmed(appt, row.Doctor, row.Hospital, db)
    except Exception:  # noqa: BLE001 — booking success must not depend on this
        log.warning("appointment_confirm_notify_failed", appointment_id=str(appt.id))

    return result


async def _notify_appointment_confirmed(
    appt: Appointment, doctor: Doctor, hospital: Hospital, db: AsyncSession
) -> None:
    """Emit a booking-confirmation notification (in-app + WhatsApp fan-out).

    The in-app notification is mirrored to the patient's WhatsApp as a
    pre-approved Utility template by ``notification_service`` (Aria-on-
    WhatsApp Phase 5). Skipped for walk-ins (the patient is already at
    reception) and emergencies (never the moment for a templated nicety) —
    the same "no spammy or poorly-timed messages" guard the no-show flow
    applies. Carries no clinical specifics: doctor name, time, and hospital
    only, plus a deep link into the authenticated portal.
    """
    if appt.is_walk_in or appt.type == AppointmentType.emergency:
        return

    patient = await db.get(Patient, appt.patient_id)
    if patient is None or patient.user_id is None:
        return  # caregiver dependent with no User of their own — nobody to notify

    when_label = (
        f"{appt.appointment_date:%d %b %Y} at {appt.appointment_time:%I:%M %p}"
    )

    # Lazy import: notification_service has no static dependency on this
    # service, and this keeps the booking module import-light.
    from app.services import notification_service

    await notification_service.create_notification(
        user_id=patient.user_id,
        event_type=NotificationEventType.appointment_confirmed.value,
        title_en="Appointment confirmed",
        title_hi="नियुक्ति की पुष्टि",
        message_en=(
            f"Your appointment with Dr. {doctor.full_name} on {when_label} "
            f"at {hospital.name_en} is confirmed."
        ),
        message_hi=(
            f"Dr. {doctor.full_name} के साथ {when_label} को {hospital.name_en} में "
            f"आपकी नियुक्ति की पुष्टि हो गई है।"
        ),
        db=db,
        action_url=f"/portal/appointments/{appt.id}",
        metadata={
            "appointment_id": str(appt.id),
            "doctor_name": doctor.full_name,
            "when_label": when_label,
            "hospital_name": hospital.name_en,
        },
    )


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
