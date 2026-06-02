"""Front Desk (Reception) Portal — M19.10.

All routes require the ``front_desk`` or ``admin`` role
(:func:`app.dependencies.get_current_front_desk`).

Phase A — foundation (empty router, health ping).
Phases B–E add the actual endpoints as each is built.

Endpoint catalogue
------------------
**Phase B — Register / Search**

- ``GET  /patients``          — roster by phone
- ``GET  /patients/search``   — name/phone search
- ``POST /patients``          — staff-side registration (no OTP)

**Phase B — Dashboard**

- ``GET  /today``             — today overview (counts + per-doctor strip)

**Phase C — Booking & Walk-in**

- ``POST /book/opd``          — OPD token (normal or walk-in override)
- ``POST /book/slot``         — Teleconsult slot (normal or forced)

**Phase D — Check-in**

- ``POST /checkin/{id}``      — mark arrived (idempotent)

**Phase E — Billing**

- ``POST /billing/collect``   — collect fee → invoice + payment
- ``GET  /billing/invoice/{id}`` — invoice detail for print
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_current_front_desk
from app.schemas.appointment import AppointmentDetail
from app.schemas.front_desk import (
    BillingBoardResponse,
    CheckinBoardResponse,
    CheckinRow,
    CollectFeeRequest,
    DashboardResponse,
    InvoiceDetail,
    PatientRow,
    ReceptionOpdBookingRequest,
    ReceptionOpdBookingResponse,
    ReceptionSlotBookingRequest,
    ReceptionSlotBookingResponse,
    RegisterPatientRequest,
)
from app.services import booking_guard, front_desk_service

router = APIRouter(prefix="/api/front-desk", tags=["front-desk"])


@router.get("/ping")
async def ping(user: CurrentUser = Depends(get_current_front_desk)) -> dict:
    """Health / role-gate check — returns the authenticated user's role."""
    return {"ok": True, "role": user.role}


# ── Dashboard ────────────────────────────────────────────────────────
@router.get("/today", response_model=DashboardResponse)
async def today_overview(
    hospital_id: UUID | None = Query(None),
    user: CurrentUser = Depends(get_current_front_desk),
    db: AsyncSession = Depends(get_db),
) -> DashboardResponse:
    """Reception's today-at-a-glance for the selected hospital (or all)."""
    data = await front_desk_service.today_overview(hospital_id, db)
    return DashboardResponse.model_validate(data)


# ── Patients: roster / search / register ─────────────────────────────
@router.get("/patients", response_model=list[PatientRow])
async def roster(
    phone: str = Query(..., min_length=10, max_length=15),
    user: CurrentUser = Depends(get_current_front_desk),
    db: AsyncSession = Depends(get_db),
) -> list[PatientRow]:
    """Patients registered under a phone (self + family)."""
    rows = await front_desk_service.roster_by_phone(phone, db)
    return [PatientRow.model_validate(r) for r in rows]


@router.get("/patients/search", response_model=list[PatientRow])
async def search(
    q: str = Query(..., min_length=2, max_length=120),
    user: CurrentUser = Depends(get_current_front_desk),
    db: AsyncSession = Depends(get_db),
) -> list[PatientRow]:
    """Search patients by name or phone (capped at 20)."""
    rows = await front_desk_service.search_patients(q, db)
    return [PatientRow.model_validate(r) for r in rows]


@router.post("/patients", response_model=PatientRow, status_code=status.HTTP_201_CREATED)
async def register_patient(
    body: RegisterPatientRequest,
    user: CurrentUser = Depends(get_current_front_desk),
    db: AsyncSession = Depends(get_db),
) -> PatientRow:
    """Staff-side patient registration (no OTP — reception is trusted)."""
    try:
        row = await front_desk_service.register_patient(
            body.phone, body.name, body.dob, body.gender, db
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return PatientRow.model_validate(row)


# ── Booking & Walk-in ────────────────────────────────────────────────
@router.post(
    "/book/opd",
    response_model=ReceptionOpdBookingResponse,
    status_code=status.HTTP_201_CREATED,
)
async def book_opd(
    body: ReceptionOpdBookingRequest,
    user: CurrentUser = Depends(get_current_front_desk),
    db: AsyncSession = Depends(get_db),
) -> ReceptionOpdBookingResponse:
    """Issue an OPD token at the desk.

    ``is_walk_in=True`` is reception's authorised override — it bypasses the
    session cap + no-show + overlap block and reports an ``overlap_warning``
    instead (the desk made a conscious call). A full session with
    ``is_walk_in=False`` returns **409**.
    """
    try:
        result = await front_desk_service.book_opd(
            db,
            body.session_id,
            patient_id=body.patient_id,
            patient_name=body.patient_name,
            patient_phone=body.patient_phone,
            chief_complaint=body.chief_complaint,
            is_walk_in=body.is_walk_in,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except (booking_guard.OverlapError, booking_guard.NoShowBlockError,
            booking_guard.ActiveCapError) as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return ReceptionOpdBookingResponse.model_validate(result)


@router.post(
    "/book/slot",
    response_model=ReceptionSlotBookingResponse,
    status_code=status.HTTP_201_CREATED,
)
async def book_slot(
    body: ReceptionSlotBookingRequest,
    user: CurrentUser = Depends(get_current_front_desk),
    db: AsyncSession = Depends(get_db),
) -> ReceptionSlotBookingResponse:
    """Book a Teleconsult slot at the desk.

    ``is_walk_in=True`` overrides the booking guard (overlap/no-show/cap) and
    reports an ``overlap_warning``. ``book_appointment`` raises HTTPException
    directly for slot-not-found / already-booked / guard 409.
    """
    try:
        result = await front_desk_service.book_slot(
            db,
            body.slot_id,
            patient_id=body.patient_id,
            patient_name=body.patient_name,
            patient_phone=body.patient_phone,
            chief_complaint=body.chief_complaint,
            is_walk_in=body.is_walk_in,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return ReceptionSlotBookingResponse(
        appointment=AppointmentDetail.model_validate(result["appointment"]),
        overlap_warning=result["overlap_warning"],
    )


# ── Check-in ─────────────────────────────────────────────────────────
@router.get("/checkin", response_model=CheckinBoardResponse)
async def checkin_board(
    hospital_id: UUID | None = Query(None),
    user: CurrentUser = Depends(get_current_front_desk),
    db: AsyncSession = Depends(get_db),
) -> CheckinBoardResponse:
    """Today's arrived board for the desk — not-yet-arrived patients first."""
    data = await front_desk_service.checkin_board(hospital_id, db)
    return CheckinBoardResponse.model_validate(data)


@router.post("/checkin/{appointment_id}", response_model=CheckinRow)
async def check_in(
    appointment_id: UUID,
    user: CurrentUser = Depends(get_current_front_desk),
    db: AsyncSession = Depends(get_db),
) -> CheckinRow:
    """Mark a patient arrived (idempotent — a repeat call is a no-op)."""
    try:
        row = await front_desk_service.check_in(appointment_id, db)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return CheckinRow.model_validate(row)


# ── Billing ──────────────────────────────────────────────────────────
@router.get("/billing", response_model=BillingBoardResponse)
async def billing_board(
    hospital_id: UUID | None = Query(None),
    user: CurrentUser = Depends(get_current_front_desk),
    db: AsyncSession = Depends(get_db),
) -> BillingBoardResponse:
    """Today's billable appointments + consultation-fee payment state."""
    data = await front_desk_service.billing_board(hospital_id, db)
    return BillingBoardResponse.model_validate(data)


@router.post("/billing/collect", response_model=InvoiceDetail, status_code=status.HTTP_201_CREATED)
async def collect_fee(
    body: CollectFeeRequest,
    user: CurrentUser = Depends(get_current_front_desk),
    db: AsyncSession = Depends(get_db),
) -> InvoiceDetail:
    """Collect the consultation fee → paid invoice + payment (idempotent)."""
    try:
        inv = await front_desk_service.collect_fee(
            body.appointment_id, body.amount, body.method, user.user_id, db
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return InvoiceDetail.model_validate(inv)


@router.get("/billing/invoice/{invoice_id}", response_model=InvoiceDetail)
async def get_invoice(
    invoice_id: UUID,
    user: CurrentUser = Depends(get_current_front_desk),
    db: AsyncSession = Depends(get_db),
) -> InvoiceDetail:
    """Printable invoice detail (line items + payment)."""
    try:
        inv = await front_desk_service.get_invoice(invoice_id, db)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return InvoiceDetail.model_validate(inv)
