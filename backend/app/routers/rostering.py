"""Clinical rostering & skill-mix safety API (HR programme P3.S2 — moat).

All routes require ``hr_manager`` / ``admin`` (:func:`get_current_hr`).
Transport only: validates input, delegates to
:mod:`app.services.rostering_service`, maps domain errors (``ValueError`` →
400, ``LookupError`` → 404).

Endpoint catalogue (prefix ``/api/hr/rostering``)
-------------------------------------------------
- ``GET  /requirements``           — skill-mix policies (optional dept filter)
- ``POST /requirements``           — create / replace a ward×shift policy
- ``POST /assign``                 — roster a clinician on a ward-shift-date
- ``GET  /safety``                 — per-shift safety report for a ward + date
"""

from __future__ import annotations

from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_current_hr
from app.schemas.attendance import ShiftAssignmentInfo
from app.schemas.rostering import (
    RequirementCreate,
    RequirementInfo,
    WardAssignCreate,
    WardSafetyReport,
)
from app.services import rostering_service

router = APIRouter(prefix="/api/hr/rostering", tags=["rostering"])


@router.get("/requirements", response_model=list[RequirementInfo])
async def list_requirements(
    department_id: UUID | None = Query(None),
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> list[RequirementInfo]:
    rows = await rostering_service.list_requirements(db, department_id)
    return [RequirementInfo.model_validate(r) for r in rows]


@router.post("/requirements", response_model=RequirementInfo, status_code=status.HTTP_201_CREATED)
async def upsert_requirement(
    body: RequirementCreate,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> RequirementInfo:
    try:
        data = await rostering_service.upsert_requirement(db, body, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return RequirementInfo.model_validate(data)


@router.post("/assign", response_model=ShiftAssignmentInfo, status_code=status.HTTP_201_CREATED)
async def assign_to_ward(
    body: WardAssignCreate,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> ShiftAssignmentInfo:
    try:
        data = await rostering_service.assign_to_ward(db, body, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return ShiftAssignmentInfo.model_validate(data)


@router.get("/safety", response_model=WardSafetyReport)
async def ward_safety(
    department_id: UUID = Query(...),
    on: date = Query(..., alias="date"),
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> WardSafetyReport:
    try:
        data = await rostering_service.evaluate_safety(db, department_id, on)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return WardSafetyReport.model_validate(data)
