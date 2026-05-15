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
    BookAppointmentRequest,
    CancelAppointmentRequest,
    SlotInfo,
)
from app.schemas.copilot import SOAPNoteDetail
from app.services import appointment_service

router = APIRouter(prefix="/api/appointments", tags=["appointments"])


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
    db: AsyncSession = Depends(get_db),
) -> AppointmentDetail:
    appt = await appointment_service.book_appointment(
        patient_id=body.patient_id,
        doctor_id=body.doctor_id,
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
