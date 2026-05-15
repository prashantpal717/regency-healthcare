"""Health record and report detail endpoints.

- ``GET /api/records/{id}``         — single health record by UUID.
- ``GET /api/records/reports/{id}`` — single lab / imaging report by UUID.

These are simple lookup routes.  Listing endpoints live in the patients
router (``/api/patients/{id}/records`` and ``/api/patients/{id}/reports``).
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.schemas.record import HealthRecordSummary, ReportDetail
from app.services import record_service

router = APIRouter(prefix="/api/records", tags=["records"])


@router.get("/{record_id}", response_model=HealthRecordSummary)
async def get_record(
    record_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> HealthRecordSummary:
    record = await record_service.get_record(record_id, db)
    if not record:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Record not found")
    return HealthRecordSummary.model_validate(record)


@router.get("/reports/{report_id}", response_model=ReportDetail)
async def get_report(
    report_id: UUID,
    db: AsyncSession = Depends(get_db),
) -> ReportDetail:
    report = await record_service.get_report(report_id, db)
    if not report:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Report not found")
    return ReportDetail.model_validate(report)
