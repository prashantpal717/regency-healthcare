"""Lab report endpoints — structured lab results for the patient portal.

- ``GET  /api/lab-reports/patient/{patient_id}``     — list reports
- ``GET  /api/lab-reports/{report_id}``              — report detail + items
- ``GET  /api/lab-reports/{report_id}/summary``      — AI summary
- ``POST /api/lab-reports/{report_id}/viewed``       — mark as viewed
- ``GET  /api/lab-reports/patient/{patient_id}/trending`` — trending by LOINC
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.schemas.lab import PatientTrackerOrder
from app.schemas.lab_report import (
    LabReportDetail,
    LabReportListItem,
    LabTrendingResponse,
)
from app.services import lab_order_service, lab_report_service

router = APIRouter(prefix="/api/lab-reports", tags=["lab-reports"])


@router.get("/patient/{patient_id}/orders", response_model=list[PatientTrackerOrder])
async def list_patient_orders(
    patient_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> list[PatientTrackerOrder]:
    """In-flight lab orders for the patient's live status tracker (L1-E)."""
    rows = await lab_order_service.get_patient_tracker(db, patient_id)
    return [PatientTrackerOrder(**r) for r in rows]


@router.get("/patient/{patient_id}", response_model=list[LabReportListItem])
async def list_lab_reports(
    patient_id: UUID,
    report_status: str | None = Query(None, alias="status"),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
) -> list[LabReportListItem]:
    rows = await lab_report_service.get_lab_reports(patient_id, db, report_status, page, size)
    return [LabReportListItem(**r) for r in rows]


@router.get("/{report_id}", response_model=LabReportDetail)
async def get_lab_report(
    report_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> LabReportDetail:
    data = await lab_report_service.get_lab_report_detail(report_id, db)
    if not data:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lab report not found")
    return LabReportDetail(**data)


@router.post("/{report_id}/viewed", status_code=status.HTTP_204_NO_CONTENT)
async def mark_report_viewed(
    report_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> None:
    ok = await lab_report_service.mark_viewed(report_id, db)
    if not ok:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Lab report not found")


@router.get("/patient/{patient_id}/trending", response_model=LabTrendingResponse)
async def get_trending(
    patient_id: UUID,
    loinc_code: str = Query(...),
    db: AsyncSession = Depends(get_db),
) -> LabTrendingResponse:
    data = await lab_report_service.get_trending(patient_id, loinc_code, db)
    if not data:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "No trending data found")
    return LabTrendingResponse(**data)
