"""Prescription endpoints — prescription lifecycle and refill requests.

- ``GET  /api/prescriptions/patient/{patient_id}``   — list prescriptions
- ``GET  /api/prescriptions/{id}``                   — prescription detail
- ``POST /api/prescriptions/{id}/refill-request``    — request refill
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.schemas.prescription import (
    PrescriptionDetail,
    PrescriptionListItem,
    RefillRequestCreate,
    RefillRequestSummary,
)
from app.services import prescription_service

router = APIRouter(prefix="/api/prescriptions", tags=["prescriptions"])


@router.get("/patient/{patient_id}", response_model=list[PrescriptionListItem])
async def list_prescriptions(
    patient_id: UUID,
    rx_status: str | None = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> list[PrescriptionListItem]:
    rows = await prescription_service.get_prescriptions(patient_id, db, rx_status, page, size)
    return [PrescriptionListItem(**r) for r in rows]


@router.get("/{prescription_id}", response_model=PrescriptionDetail)
async def get_prescription(
    prescription_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> PrescriptionDetail:
    data = await prescription_service.get_prescription_detail(prescription_id, db)
    if not data:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Prescription not found")
    return PrescriptionDetail(**data)


@router.post("/{prescription_id}/refill-request", response_model=RefillRequestSummary, status_code=status.HTTP_201_CREATED)
async def request_refill(
    prescription_id: UUID,
    patient_id: UUID = Query(...),
    db: AsyncSession = Depends(get_db),
) -> RefillRequestSummary:
    refill = await prescription_service.request_refill(prescription_id, patient_id, db)
    if not refill:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Cannot request refill — no refills remaining or prescription not found")
    return RefillRequestSummary.model_validate(refill)
