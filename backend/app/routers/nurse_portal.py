"""Nurse portal endpoints — ward overview & bedside vitals (Phase 1).

    GET   /api/nurse/dashboard                          — ward board + metrics
    GET   /api/nurse/admissions/{admission_id}          — patient + vitals history
    POST  /api/nurse/admissions/{admission_id}/vitals   — record a vitals reading

Routers stay thin (``routers/CLAUDE.md`` #1): validate input, delegate to
:mod:`app.services.nurse_service`, map domain errors to HTTP (``ValueError`` →
400, ``LookupError`` → 404). Auth uses ``get_optional_user`` so audit rows carry
a ``user_id`` when a nurse token is present — matching the admin-portal
convention of pairing an open backend with a frontend ``<AdminGuard allow=
["nurse"]>``.

Patient data here is **clinical** (vitals); the recording route mutates patient
data and is captured by ``AuditMiddleware`` automatically.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_optional_user
from app.schemas.nurse import (
    NurseAdmissionDetail,
    NurseDashboard,
    RecordVitalsRequest,
    VitalReadingItem,
)
from app.services import nurse_service

router = APIRouter(prefix="/api/nurse", tags=["nurse"])


@router.get("/dashboard", response_model=NurseDashboard)
async def get_dashboard(
    hospital_id: UUID | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser | None = Depends(get_optional_user),
) -> dict:
    """Nurse ward board: admitted in-patients + latest vitals + overdue metrics."""
    return await nurse_service.get_dashboard(db, hospital_id=hospital_id)


@router.get("/admissions/{admission_id}", response_model=NurseAdmissionDetail)
async def get_admission_detail(
    admission_id: UUID,
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser | None = Depends(get_optional_user),
) -> dict:
    """One admitted patient with recent vitals history (for the vitals modal)."""
    try:
        return await nurse_service.get_admission_detail(db, admission_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.post(
    "/admissions/{admission_id}/vitals",
    response_model=VitalReadingItem,
    status_code=status.HTTP_201_CREATED,
)
async def record_vitals(
    admission_id: UUID,
    body: RecordVitalsRequest,
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser | None = Depends(get_optional_user),
) -> dict:
    """Record a nurse-entered vitals reading (surfaces in the doctor IPD canvas)."""
    try:
        return await nurse_service.record_vitals(
            db,
            admission_id,
            bp=body.bp,
            hr=body.hr,
            spo2=body.spo2,
            temp=body.temp,
            sugar=body.sugar,
            weight=body.weight,
            notes=body.notes,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
