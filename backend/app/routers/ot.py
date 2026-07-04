"""Slim OT (operation theatre) slate endpoints (IPD portal Phase 3, D8).

    GET   /api/ot/theatres               — active theatres
    POST  /api/ot/bookings               — book a theatre slot
    GET   /api/ot/bookings               — list bookings (doctor rounding list)
    PATCH /api/ot/bookings/{id}/status   — scheduled → in_progress → completed | cancelled

Deliberately slim (doc §3.1/§9 D8): pre-op checklist, anaesthesia record,
and CSSD stay with the future dedicated OT portal, which takes ownership
of ``ot_*`` without migration churn.

Routers stay thin (routers/CLAUDE.md #1): validate input, delegate to
:mod:`app.services.ot_service`, map domain errors to HTTP (``ValueError``
→ 400, ``LookupError`` → 404).
"""

from __future__ import annotations

from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_current_ipd_write, get_current_user
from app.schemas.ot import (
    CreateBookingRequest,
    OtBookingItem,
    OtTheatreItem,
    UpdateBookingStatusRequest,
)
from app.services import ot_service

# Booking reads (the rounding list) additionally allow ``doctor`` — the
# surgeon needs to see their own slate, unlike the general IPD read
# allow-list (see ``get_current_ipd_read`` docstring).
_BOOKING_READ_ROLES = ("doctor", "nurse", "front_desk", "ipd_coordinator", "admin")

router = APIRouter(prefix="/api/ot", tags=["ot"])


@router.get("/theatres", response_model=list[OtTheatreItem])
async def list_theatres(
    hospital_id: UUID | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser = Depends(get_current_ipd_write),
) -> list[dict]:
    """Active theatres, optionally scoped to a hospital."""
    return await ot_service.list_theatres(db, hospital_id=hospital_id)


@router.post("/bookings", response_model=OtBookingItem, status_code=status.HTTP_201_CREATED)
async def create_booking(
    body: CreateBookingRequest,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_ipd_write),
) -> dict:
    """Book a theatre slot for an admitted patient's surgery."""
    try:
        return await ot_service.create_booking(
            db,
            admission_id=body.admission_id,
            theatre_id=body.theatre_id,
            surgeon_id=body.surgeon_id,
            anaesthetist_id=body.anaesthetist_id,
            procedure_name=body.procedure_name,
            scheduled_start=body.scheduled_start,
            scheduled_end=body.scheduled_end,
            notes=body.notes,
            created_by=user.user_id,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


@router.get("/bookings", response_model=list[OtBookingItem])
async def list_bookings(
    surgeon_id: UUID | None = Query(default=None),
    admission_id: UUID | None = Query(default=None),
    booking_status: str | None = Query(default=None, alias="status"),
    on_date: date | None = Query(default=None),
    user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    """List bookings; ``surgeon_id`` + ``on_date`` is the doctor's rounding
    list (today's surgeries). Doctors may only filter by their own
    ``doctor_id`` — see the surgeon-scoping check below."""
    if user.role not in _BOOKING_READ_ROLES:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "OT staff only")
    if user.role == "doctor" and surgeon_id is not None and surgeon_id != user.doctor_id:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Doctors may only view their own bookings")
    return await ot_service.list_bookings(
        db,
        surgeon_id=surgeon_id,
        admission_id=admission_id,
        booking_status=booking_status,
        on_date=on_date,
    )


@router.patch("/bookings/{booking_id}/status", response_model=OtBookingItem)
async def update_booking_status(
    booking_id: UUID,
    body: UpdateBookingStatusRequest,
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser = Depends(get_current_ipd_write),
) -> dict:
    """Move a booking scheduled → in_progress → completed, or → cancelled."""
    try:
        return await ot_service.update_booking_status(db, booking_id, new_status=body.status)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
