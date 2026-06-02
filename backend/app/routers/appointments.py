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

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import (
    CurrentUser,
    get_active_patient_id,
    get_current_patient,
    get_optional_user,
)
from app.redis_client import get_redis
from app.schemas.appointment import (
    AppointmentDetail,
    AppointmentSummary,
    BookAppointmentRequest,
    CancelAppointmentRequest,
    SlotInfo,
)
from app.schemas.opd_booking import (
    IdentifyRequest,
    IdentifyResponse,
    OpdBookingRequest,
    OpdBookingResponse,
    SlotGuestBookingRequest,
    TrackerSnapshot,
)
from app.services import (
    appointment_service,
    booking_guard,
    booking_identity,
    opd_booking_service,
    opd_tracker_service,
    patient_service,
)

router = APIRouter(prefix="/api/appointments", tags=["appointments"])


async def _resolve_booking_patient(body, user, request, redis, db):
    """Resolve the patient_id a guest/auth booking is for (M19.9-FIX6).

    - Signed-in patient (JWT ``patient_id``) → use it (caregiver-aware: an
      ``X-Acting-For`` dependent is validated + used), skip OTP.
    - Guest → phone must be OTP-verified (Redis flag from ``/identify``);
      resolve an existing roster patient or create a new claimable profile.
      Raises ``HTTPException`` (400) on bad input.
    """
    if user and user.patient_id:
        # Caregiver "acting-for" — same validation get_active_patient_id uses.
        acting = request.headers.get("x-acting-for") or request.headers.get("X-Acting-For")
        if acting and acting.strip() and acting.strip() != str(user.patient_id):
            from app.services.caregiver_service import _load_active_relationship_by_patient
            try:
                target = UUID(acting.strip())
            except (ValueError, AttributeError) as exc:
                raise HTTPException(status.HTTP_400_BAD_REQUEST, "Malformed X-Acting-For header") from exc
            try:
                await _load_active_relationship_by_patient(user.user_id, target, db)
            except PermissionError as exc:
                raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc
            return target
        return user.patient_id
    phone = (body.phone or "").strip()
    if not phone:
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "Please verify your mobile number to book.")
    if not await booking_identity.is_phone_verified(phone, redis):
        raise HTTPException(status.HTTP_400_BAD_REQUEST,
                            "Please verify your mobile number again — the code expired.")
    try:
        patient = await booking_identity.resolve_online_patient(
            db, phone=phone, patient_id=body.patient_id,
            new_patient_name=body.new_patient_name,
            new_patient_dob=body.new_patient_dob,
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return patient.id


def _guard_http(exc: Exception) -> HTTPException:
    """Map a booking_guard domain error → 409 with its friendly message."""
    return HTTPException(status.HTTP_409_CONFLICT, str(exc))


@router.post("/identify", response_model=IdentifyResponse)
async def identify_for_booking(
    body: IdentifyRequest,
    db: AsyncSession = Depends(get_db),
    redis=Depends(get_redis),
) -> IdentifyResponse:
    """Verify a phone via OTP and return its patient roster (M19.9-FIX6).

    Marks the phone verified for ``BOOKING_VERIFY_TTL`` seconds so the
    follow-up booking call doesn't re-send the OTP. The roster lets the UI
    show a "who is this for?" dropdown (self + family) or prompt to add a
    new patient.
    """
    try:
        data = await booking_identity.verify_and_roster(body.phone, body.otp, redis, db)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return IdentifyResponse.model_validate(data)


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
    request: Request,
    user: CurrentUser | None = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
    redis=Depends(get_redis),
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

    Identity (M19.9-FIX6): a signed-in patient books under their JWT; a
    guest must have an OTP-verified phone (via ``/identify``) and supplies
    either an existing ``patient_id`` or a new patient (``new_patient_name``
    + ``new_patient_dob``). The booking guard (overlap / no-show / active
    cap) runs inside the service → 409.
    """
    patient_id = await _resolve_booking_patient(body, user, request, redis, db)
    try:
        result = await opd_booking_service.book_opd_token(
            db,
            body.session_id,
            patient_id=patient_id,
            chief_complaint=body.chief_complaint,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except (booking_guard.OverlapError, booking_guard.NoShowBlockError,
            booking_guard.ActiveCapError) as exc:
        raise _guard_http(exc) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return OpdBookingResponse.model_validate(result)


@router.post("/slot", response_model=AppointmentDetail, status_code=status.HTTP_201_CREATED)
async def book_slot_guest(
    body: SlotGuestBookingRequest,
    request: Request,
    user: CurrentUser | None = Depends(get_optional_user),
    db: AsyncSession = Depends(get_db),
    redis=Depends(get_redis),
) -> AppointmentDetail:
    """Book a Teleconsult **slot** for a guest or signed-in patient.

    The guest-capable twin of ``POST /api/appointments`` (which is
    auth-only + caregiver-aware). Signed-in patients book under their JWT;
    guests use the OTP-verified identity flow (M19.9-FIX6): an existing
    roster ``patient_id`` or a new patient (``new_patient_name`` +
    ``new_patient_dob``). The booking guard (overlap / no-show / active cap)
    runs inside ``book_appointment`` → 409.
    """
    from sqlalchemy import select
    from app.models.slot import Slot

    patient_id = await _resolve_booking_patient(body, user, request, redis, db)

    slot = (
        await db.execute(select(Slot).where(Slot.id == body.slot_id))
    ).scalar_one_or_none()
    if slot is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Slot not found")

    # book_appointment raises HTTPException directly (incl. the guard's 409).
    appt = await appointment_service.book_appointment(
        patient_id=patient_id,
        doctor_id=slot.doctor_id,
        slot_id=body.slot_id,
        chief_complaint=body.chief_complaint,
        appt_type="teleconsult",
        db=db,
    )
    return AppointmentDetail.model_validate(appt)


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


