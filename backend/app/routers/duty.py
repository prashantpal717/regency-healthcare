"""On-call duty & CME/CPD API (HR programme P3.S3 — healthcare moat).

All routes require ``hr_manager`` / ``admin`` (:func:`get_current_hr`).
Transport only: validates input, delegates to the on-call / CME services,
maps domain errors (``ValueError`` → 400, ``LookupError`` → 404).

Endpoint catalogue
------------------
On-call (prefix ``/api/hr/oncall``):
- ``GET  /``               — on-call rota (filter by dept / date / range)
- ``POST /``               — assign an on-call slot

CME / CPD (prefix ``/api/hr/cme``):
- ``GET  /``               — CME records (optional employee filter)
- ``POST /``               — log a CME activity
- ``GET  /summary/{id}``   — an employee's credit summary vs renewal target
"""

from __future__ import annotations

from datetime import date
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_current_hr
from app.schemas.duty import (
    CmeCreate,
    CmeInfo,
    CmeSummary,
    OnCallCreate,
    OnCallInfo,
)
from app.services import cme_service, oncall_service

# Two routers sharing this module — one per resource prefix.
oncall_router = APIRouter(prefix="/api/hr/oncall", tags=["oncall"])
cme_router = APIRouter(prefix="/api/hr/cme", tags=["cme"])


# ── On-call rota ──────────────────────────────────────────────────────
@oncall_router.get("", response_model=list[OnCallInfo])
async def list_oncall(
    department_id: UUID | None = Query(None),
    on: date | None = Query(None, alias="date"),
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> list[OnCallInfo]:
    rows = await oncall_service.list_oncall(
        db, department_id=department_id, on=on, date_from=date_from, date_to=date_to
    )
    return [OnCallInfo.model_validate(r) for r in rows]


@oncall_router.post("", response_model=OnCallInfo, status_code=status.HTTP_201_CREATED)
async def create_oncall(
    body: OnCallCreate,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> OnCallInfo:
    try:
        data = await oncall_service.create_oncall(db, body, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return OnCallInfo.model_validate(data)


# ── CME / CPD ─────────────────────────────────────────────────────────
@cme_router.get("", response_model=list[CmeInfo])
async def list_cme(
    employee_id: UUID | None = Query(None),
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> list[CmeInfo]:
    rows = await cme_service.list_cme(db, employee_id)
    return [CmeInfo.model_validate(r) for r in rows]


@cme_router.post("", response_model=CmeInfo, status_code=status.HTTP_201_CREATED)
async def create_cme(
    body: CmeCreate,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> CmeInfo:
    try:
        data = await cme_service.create_cme(db, body, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return CmeInfo.model_validate(data)


@cme_router.get("/summary/{employee_id}", response_model=CmeSummary)
async def cme_summary(
    employee_id: UUID,
    required_credits: float | None = Query(None, ge=0),
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> CmeSummary:
    try:
        data = await cme_service.summary(db, employee_id, required_credits=required_credits)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return CmeSummary.model_validate(data)
