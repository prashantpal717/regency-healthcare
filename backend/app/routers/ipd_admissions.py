"""IPD bed-management & admission endpoints — the in-patient source of truth.

    GET   /api/ipd/wards                          — wards + bed counts
    GET   /api/ipd/beds                           — beds (filter ward/status)
    GET   /api/ipd/bed-board                      — wards with nested beds
    GET   /api/ipd/admissions                     — admission list (worklist feed)
    POST  /api/ipd/admissions                     — admit a patient (claim a bed)
    GET   /api/ipd/admissions/{admission_id}      — admission detail
    POST  /api/ipd/admissions/{admission_id}/transfer  — move to another bed
    POST  /api/ipd/admissions/{admission_id}/discharge — discharge + free bed

Routers stay thin (``routers/CLAUDE.md`` #1): validate input, delegate to
:mod:`app.services.ipd_service`, and map domain errors to HTTP
(``ValueError`` → 400, ``LookupError`` → 404). Auth uses ``get_optional_user``
so audit rows carry a ``user_id`` when a staff token is present — matching the
lab / pharmacy / admin convention of pairing open backend endpoints with a
frontend ``<AdminGuard>``. Patient data here is **clinical**; all mutations are
captured by ``AuditMiddleware`` automatically.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_optional_user
from app.schemas.ipd import (
    AdmissionItem,
    BedBoardWard,
    BedItem,
    CreateAdmissionRequest,
    DischargeAdmissionRequest,
    TransferRequest,
    WardItem,
)
from app.services import ipd_service

router = APIRouter(prefix="/api/ipd", tags=["ipd"])


@router.get("/wards", response_model=list[WardItem])
async def list_wards(
    hospital_id: UUID | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser | None = Depends(get_optional_user),
) -> list[dict]:
    """List active wards (optionally for one hospital) with live bed counts."""
    return await ipd_service.list_wards(db, hospital_id=hospital_id)


@router.get("/beds", response_model=list[BedItem])
async def list_beds(
    ward_id: UUID | None = Query(default=None),
    bed_status: str | None = Query(default=None, alias="status"),
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser | None = Depends(get_optional_user),
) -> list[dict]:
    """List beds, filterable by ward and occupancy status."""
    return await ipd_service.list_beds(db, ward_id=ward_id, status=bed_status)


@router.get("/bed-board", response_model=list[BedBoardWard])
async def bed_board(
    hospital_id: UUID | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser | None = Depends(get_optional_user),
) -> list[dict]:
    """Ward/bed board — every ward with its beds nested for a grid view."""
    return await ipd_service.bed_board(db, hospital_id=hospital_id)


@router.get("/admissions", response_model=list[AdmissionItem])
async def list_admissions(
    admission_status: str | None = Query(default=None, alias="status"),
    hospital_id: UUID | None = Query(default=None),
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser | None = Depends(get_optional_user),
) -> list[dict]:
    """List admissions (newest first); filter by status and/or hospital."""
    return await ipd_service.list_admissions(
        db, status=admission_status, hospital_id=hospital_id
    )


@router.post("/admissions", response_model=AdmissionItem, status_code=status.HTTP_201_CREATED)
async def create_admission(
    body: CreateAdmissionRequest,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser | None = Depends(get_optional_user),
) -> dict:
    """Admit a patient, optionally claiming a bed (which flips to occupied)."""
    try:
        return await ipd_service.create_admission(
            db,
            patient_id=body.patient_id,
            bed_id=body.bed_id,
            attending_doctor_id=body.attending_doctor_id,
            hospital_id=body.hospital_id,
            admission_diagnosis=body.admission_diagnosis,
            encounter_id=body.encounter_id,
            billing_account_id=body.billing_account_id,
            created_by=user.user_id if user else None,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


@router.get("/admissions/{admission_id}", response_model=AdmissionItem)
async def get_admission(
    admission_id: UUID,
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser | None = Depends(get_optional_user),
) -> dict:
    """Fetch a single admission with patient / doctor / bed context."""
    try:
        return await ipd_service.get_admission(db, admission_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.post("/admissions/{admission_id}/transfer", response_model=AdmissionItem)
async def transfer_admission(
    admission_id: UUID,
    body: TransferRequest,
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser | None = Depends(get_optional_user),
) -> dict:
    """Move an admitted patient to a new bed, releasing the previous bed."""
    try:
        return await ipd_service.transfer_admission(db, admission_id, new_bed_id=body.bed_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


@router.post("/admissions/{admission_id}/discharge", response_model=AdmissionItem)
async def discharge_admission(
    admission_id: UUID,
    body: DischargeAdmissionRequest | None = None,
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser | None = Depends(get_optional_user),
) -> dict:
    """Discharge an admitted patient and release their bed for turnover."""
    free_bed_to = body.free_bed_to if body else "cleaning"
    try:
        return await ipd_service.discharge_admission(db, admission_id, free_bed_to=free_bed_to)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
