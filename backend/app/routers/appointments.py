"""Appointment booking and management endpoints.

- ``GET   /api/appointments/slots``               — available slots (doctor + date).
- ``POST  /api/appointments``                     — book an appointment.
- ``GET   /api/appointments/{id}``                — single appointment detail.
- ``PATCH /api/appointments/{id}/cancel``          — cancel with optional reason.
- ``GET   /api/appointments/{id}/soap-note``       — fetch the copilot SOAP note.

Business logic (slot validation, double-booking checks) lives in
``appointment_service``.
"""

from __future__ import annotations

from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_current_patient
from app.schemas.appointment import (
    AppointmentDetail,
    AppointmentSummary,
    BookAppointmentRequest,
    CancelAppointmentRequest,
    SlotInfo,
)
from app.schemas.copilot import SOAPNoteDetail
from app.services import appointment_service, patient_service

router = APIRouter(prefix="/api/appointments", tags=["appointments"])


@router.get("/mine", response_model=list[AppointmentSummary])
async def list_my_appointments(
    user: CurrentUser = Depends(get_current_patient),
    db: AsyncSession = Depends(get_db),
) -> list[AppointmentSummary]:
    """All appointments belonging to the signed-in patient, newest-first.

    Read from the JWT's ``patient_id`` claim so the client never needs to
    pass its own UUID back to the server. The page size is set high
    (``size=200``) because the portal renders past + upcoming + cancelled
    in one screen with client-side filtering tabs.
    """
    assert user.patient_id is not None
    rows = await patient_service.get_appointments(user.patient_id, db, None, 1, 200)
    return [AppointmentSummary.model_validate(r) for r in rows]


@router.get("/slots", response_model=list[SlotInfo])
async def get_slots(
    doctor_id: UUID = Query(...),
    slot_date: date = Query(..., alias="date"),
    db: AsyncSession = Depends(get_db),
) -> list[SlotInfo]:
    slots = await appointment_service.get_available_slots(doctor_id, slot_date, db)
    return [SlotInfo.model_validate(s) for s in slots]


@router.post("", response_model=AppointmentDetail, status_code=status.HTTP_201_CREATED)
async def book_appointment(
    body: BookAppointmentRequest,
    user: CurrentUser = Depends(get_current_patient),
    db: AsyncSession = Depends(get_db),
) -> AppointmentDetail:
    """Book a slot for the signed-in patient.

    ``patient_id`` is taken from the JWT — clients no longer pass it on the
    wire. ``doctor_id`` is resolved from the slot row when omitted, so the
    public booking widget only has to send ``{slot_id, type, chief_complaint}``.
    """
    assert user.patient_id is not None

    # Resolve doctor_id from the slot row if the client didn't include it.
    from sqlalchemy import select
    from app.models.slot import Slot

    doctor_id = body.doctor_id
    if doctor_id is None:
        slot = (
            await db.execute(select(Slot).where(Slot.id == body.slot_id))
        ).scalar_one_or_none()
        if slot is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Slot not found")
        doctor_id = slot.doctor_id

    appt = await appointment_service.book_appointment(
        patient_id=user.patient_id,
        doctor_id=doctor_id,
        slot_id=body.slot_id,
        chief_complaint=body.chief_complaint,
        appt_type=body.type,
        db=db,
    )
    return AppointmentDetail.model_validate(appt)


@router.get("/{appointment_id}", response_model=AppointmentDetail)
async def get_appointment(
    appointment_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> AppointmentDetail:
    appt = await appointment_service.get_appointment(appointment_id, db)
    if not appt:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Appointment not found")
    return AppointmentDetail.model_validate(appt)


@router.patch("/{appointment_id}/cancel", status_code=status.HTTP_204_NO_CONTENT)
async def cancel_appointment(
    appointment_id: UUID,
    body: CancelAppointmentRequest,
    db: AsyncSession = Depends(get_db),
) -> None:
    await appointment_service.cancel_appointment(appointment_id, body.reason, db)


@router.get("/{appointment_id}/soap-note", response_model=SOAPNoteDetail)
async def get_soap_note(
    appointment_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> SOAPNoteDetail:
    note = await appointment_service.get_soap_note_for_appointment(appointment_id, db)
    if not note:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "SOAP note not found")
    return SOAPNoteDetail.model_validate(note)
