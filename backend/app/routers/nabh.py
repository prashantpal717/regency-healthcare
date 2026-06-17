"""NABH HRM evidence-pack API (HR programme A3 — the moat capstone).

Read-only, assessor-facing compliance reads. All routes require the
``hr_manager`` or ``admin`` role (:func:`app.dependencies.get_current_hr`).
Transport only — delegates to :mod:`app.services.nabh_evidence_service` and
maps ``LookupError`` → 404.

Endpoint catalogue
------------------
- ``GET /api/hr/nabh/summary``               — facility-wide HRM readiness rollup
- ``GET /api/hr/nabh/evidence/{employee_id}`` — one employee's evidence pack
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_current_hr
from app.schemas.nabh_evidence import EmployeeEvidencePack, FacilitySummary
from app.services import nabh_evidence_service

router = APIRouter(prefix="/api/hr/nabh", tags=["nabh"])


@router.get("/summary", response_model=FacilitySummary)
async def facility_summary(
    hospital_id: UUID | None = Query(None),
    department_id: UUID | None = Query(None),
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> FacilitySummary:
    """Facility-wide NABH HRM readiness across the (optionally filtered) staff."""
    data = await nabh_evidence_service.facility_summary(
        db, hospital_id=hospital_id, department_id=department_id
    )
    return FacilitySummary.model_validate(data)


@router.get("/evidence/{employee_id}", response_model=EmployeeEvidencePack)
async def employee_evidence(
    employee_id: UUID,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> EmployeeEvidencePack:
    """The full NABH HRM evidence pack for one employee."""
    try:
        data = await nabh_evidence_service.build_evidence(db, employee_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return EmployeeEvidencePack.model_validate(data)
