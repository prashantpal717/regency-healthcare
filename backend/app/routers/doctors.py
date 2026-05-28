"""Doctor listing and profile endpoints.

Public routes (no auth required) that power the doctor directory page:

- ``GET  /api/doctors/search``           — full-text search via Meilisearch.
- ``GET  /api/doctors``                  — paginated list with specialty / city filters.
- ``GET  /api/doctors/{id}``             — single doctor profile.
- ``GET  /api/doctors/{id}/availability`` — all future open slots.
- ``GET  /api/doctors/{id}/slots``       — slots for a specific date.

All business logic is delegated to ``doctor_service`` and
``search_service``.
"""

from __future__ import annotations

from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_current_doctor
from app.schemas.appointment import AppointmentSummary, SlotInfo
from app.schemas.doctor import DoctorProfile, DoctorSearchResult, DoctorSummary
from app.services import doctor_service, search_service

router = APIRouter(prefix="/api/doctors", tags=["doctors"])


@router.get("/me/queue", response_model=list[AppointmentSummary])
async def get_my_queue(
    target_date: date | None = Query(None, alias="date"),
    user: CurrentUser = Depends(get_current_doctor),
    db: AsyncSession = Depends(get_db),
) -> list[AppointmentSummary]:
    """Appointments assigned to the signed-in doctor for a given day.

    Defaults to today. Used by the doctor portal home screen ("My Queue")
    so each clinician sees only their own confirmed appointments without
    having to pass their doctor_id back to the server (the JWT carries it).

    Joins doctor / specialty / hospital so the response matches the same
    :class:`AppointmentSummary` shape used by the patient-side endpoints.
    """
    assert user.doctor_id is not None
    target = target_date or date.today()
    rows = await doctor_service.get_doctor_queue(user.doctor_id, target, db)
    return [AppointmentSummary.model_validate(r) for r in rows]


@router.get("/search", response_model=list[DoctorSearchResult])
async def search_doctors(q: str = Query(..., min_length=1)) -> list[DoctorSearchResult]:
    hits = await search_service.search_doctors(q)
    return [DoctorSearchResult.model_validate(h) for h in hits]


@router.get("", response_model=list[DoctorSummary])
async def list_doctors(
    response: Response,
    specialty: str | None = Query(None),
    hospital: str | None = Query(None),
    city: str | None = Query(None),
    name: str | None = Query(None),
    page: int = Query(1, ge=1),
    size: int = Query(1000, ge=1, le=1000),
    sort: str = Query("name", regex="^(name|rating|experience)$"),
    db: AsyncSession = Depends(get_db),
) -> list[DoctorSummary]:
    """Paginated doctor directory.

    Returns a single page of doctors **and** sets ``X-Total-Count`` to the
    number of rows that match the current filters across all pages, so the
    frontend can render a faithful page navigator without a follow-up
    request. ``Access-Control-Expose-Headers`` is set explicitly because
    custom headers are otherwise hidden from cross-origin XHR readers.
    """
    rows = await doctor_service.list_doctors(
        db, specialty, hospital, city, name, page, size, sort
    )
    total = await doctor_service.count_doctors(db, specialty, hospital, city, name)
    response.headers["X-Total-Count"] = str(total)
    response.headers["Access-Control-Expose-Headers"] = "X-Total-Count"
    return [DoctorSummary.model_validate(r) for r in rows]


@router.get("/{doctor_id}", response_model=DoctorProfile)
async def get_doctor(
    doctor_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> DoctorProfile:
    doc = await doctor_service.get_doctor(doctor_id, db)
    if not doc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Doctor not found")
    return DoctorProfile.model_validate(doc)


@router.get("/{doctor_id}/availability", response_model=list[SlotInfo])
async def get_availability(
    doctor_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> list[SlotInfo]:
    slots = await doctor_service.get_availability(doctor_id, db)
    return [SlotInfo.model_validate(s) for s in slots]


@router.get("/{doctor_id}/slots", response_model=list[SlotInfo])
async def get_slots(
    doctor_id: UUID,
    slot_date: date = Query(..., alias="date"),
    db: AsyncSession = Depends(get_db),
) -> list[SlotInfo]:
    slots = await doctor_service.get_slots_for_date(doctor_id, slot_date, db)
    return [SlotInfo.model_validate(s) for s in slots]
