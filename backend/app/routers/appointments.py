"""Appointment booking and management endpoints.

- ``GET   /api/appointments/slots``               — available slots (doctor + date).
- ``POST  /api/appointments``                     — book an appointment.
- ``GET   /api/appointments/{id}``                — single appointment detail.
- ``PATCH /api/appointments/{id}/cancel``          — cancel with optional reason.

Business logic (slot validation, double-booking checks) lives in
``appointment_service``.
"""

from __future__ import annotations

from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import (
    CurrentUser,
    get_active_patient_id,
    get_current_patient,
    get_optional_user,
)
from app.schemas.appointment import (
    AppointmentDetail,
    AppointmentSummary,
    BookAppointmentRequest,
    CancelAppointmentRequest,
    SlotInfo,
)
from app.schemas.opd_booking import OpdBookingRequest, OpdBookingResponse, TrackerSnapshot
from app.services import (
    appointment_service,
    opd_booking_service,
    opd_tracker_service,
    patient_service,
)

router = APIRouter(prefix="/api/appointments", tags=["appointments"])


@router.get("/mine", response_model=list[AppointmentSummary])
async def list_my_appointments(
    patient_id: UUID = Depends(get_active_patient_id),
    db: AsyncSession = Depends(get_db),
) -> list[AppointmentSummary]:
    """All appointments belonging to the active patient, newest-first.

    Honours the ``X-Acting-For`` header so a caregiver viewing their
    dependent's portal sees the dependent's appointments. Without the
    header it falls through to the JWT's ``patient_id`` claim — the
    behaviour self-managed patients have always seen.
    """
    rows = await patient_service.get_appointments(patient_id, db, None, 1, 200)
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
    patient_id: UUID = Depends(get_active_patient_id),
    db: AsyncSession = Depends(get_db),
) -> AppointmentDetail:
    """Book a slot for the active patient.

    When a caregiver is in dependent context (``X-Acting-For`` set), the
    appointment is created against the dependent's Patient row — gated
    by the same active-relationship check used everywhere else.
    """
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
        patient_id=patient_id,
        doctor_id=doctor_id,
        slot_id=body.slot_id,
        chief_complaint=body.chief_complaint,
        appt_type=body.type,
        db=db,
    )
    return AppointmentDetail.model_validate(appt)


@router.post("/opd", response_model=OpdBookingResponse, status_code=status.HTTP_201_CREATED)
async def book_opd_token(
    body: OpdBookingRequest,
    user: CurrentUser | None = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
) -> OpdBookingResponse:
    """Issue an OPD token for a session (M19.9 P2B).

    Works for both signed-in patients and public guests:
      - **Authenticated patient** → the token is booked under their own
        ``patient_id`` from the JWT.
      - **Guest** (public site, no token) → ``patient_name`` +
        ``patient_phone`` are required; a lightweight guest Patient is
        found-or-created (claimable later by the same mobile).

    The service issues the next token under a row lock on the session, so
    concurrent bookings never exceed the doctor's capacity or collide on a
    number. A full session returns **409** ("session full").

    NOTE(prashant): caregiver "acting-for" OPD booking is a P2B follow-up —
    this route books self-or-guest; the ``X-Acting-For`` dependent path
    (which needs the relationship check from ``get_active_patient_id``)
    will be threaded in when the patient-portal OPD booking UI lands.
    """
    patient_id = user.patient_id if (user and user.patient_id) else None
    try:
        result = await opd_booking_service.book_opd_token(
            db,
            body.session_id,
            patient_id=patient_id,
            patient_name=body.patient_name,
            patient_phone=body.patient_phone,
            chief_complaint=body.chief_complaint,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return OpdBookingResponse.model_validate(result)


@router.get("/{appointment_id}/tracker", response_model=TrackerSnapshot)
async def get_appointment_tracker(
    appointment_id: UUID,
    user: CurrentUser | None = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
) -> TrackerSnapshot:
    """One-shot live-tracker snapshot for an OPD token (M19.9 P2D).

    Public-or-authenticated (like the OPD booking route) so a guest who
    booked via the public site can open their tracker link too. The
    payload carries no PII beyond the doctor's name — position, ETA, and
    the now-serving token. Live updates come from the SSE stream at
    ``GET /api/sessions/{session_id}/stream``.
    """
    try:
        snap = await opd_tracker_service.get_tracker_snapshot(appointment_id, db)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return TrackerSnapshot.model_validate(snap)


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


