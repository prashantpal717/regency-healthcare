"""Performance / PMS API (HR programme Phase 2 — appraisals).

Two routers share :mod:`app.services.performance_service`:

* ``hr_router`` (``/api/hr/performance``, :func:`get_current_hr`) — cycle +
  appraisal management and the manager-review actions (incl. the AI-summary
  HITL gate).
* ``ess_router`` (``/api/employee/me``, :func:`get_current_employee``) — the
  signed-in employee's appraisals + self review.

Transport only; domain errors map ``ValueError`` → 400, ``PermissionError`` →
403, ``LookupError`` → 404.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_current_employee, get_current_hr
from app.schemas.performance import (
    AppraisalInfo,
    AppraisalOpen,
    CycleCreate,
    CycleInfo,
    ManagerReviewSubmit,
    SelfReviewSubmit,
    SummaryDecision,
    SummaryRequest,
)
from app.services import performance_service

hr_router = APIRouter(prefix="/api/hr/performance", tags=["performance"])
ess_router = APIRouter(prefix="/api/employee/me", tags=["performance-ess"])


# ── HR: cycles ────────────────────────────────────────────────────────
@hr_router.get("/cycles", response_model=list[CycleInfo])
async def list_cycles(
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> list[CycleInfo]:
    return [CycleInfo.model_validate(c) for c in await performance_service.list_cycles(db)]


@hr_router.post("/cycles", response_model=CycleInfo, status_code=status.HTTP_201_CREATED)
async def create_cycle(
    body: CycleCreate,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> CycleInfo:
    return CycleInfo.model_validate(await performance_service.create_cycle(db, body, user.user_id))


# ── HR: appraisals ────────────────────────────────────────────────────
@hr_router.post("/appraisals", response_model=AppraisalInfo, status_code=status.HTTP_201_CREATED)
async def open_appraisal(
    body: AppraisalOpen,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> AppraisalInfo:
    try:
        data = await performance_service.open_appraisal(db, body, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return AppraisalInfo.model_validate(data)


@hr_router.get("/appraisals", response_model=list[AppraisalInfo])
async def list_appraisals(
    cycle_id: UUID | None = Query(None),
    status_filter: str | None = Query(None, alias="status"),
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> list[AppraisalInfo]:
    try:
        rows = await performance_service.list_appraisals(
            db, cycle_id=cycle_id, status=status_filter
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return [AppraisalInfo.model_validate(a) for a in rows]


@hr_router.get("/appraisals/{appraisal_id}", response_model=AppraisalInfo)
async def get_appraisal(
    appraisal_id: UUID,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> AppraisalInfo:
    try:
        data = await performance_service.get_appraisal(db, appraisal_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return AppraisalInfo.model_validate(data)


@hr_router.post("/appraisals/{appraisal_id}/summary", response_model=AppraisalInfo)
async def generate_summary(
    appraisal_id: UUID,
    body: SummaryRequest,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> AppraisalInfo:
    """Stage an AI-drafted manager summary (pending — not auto-applied)."""
    try:
        data = await performance_service.generate_summary(
            db, appraisal_id, user.user_id, language=body.language
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return AppraisalInfo.model_validate(data)


@hr_router.post("/appraisals/{appraisal_id}/summary/decision", response_model=AppraisalInfo)
async def decide_summary(
    appraisal_id: UUID,
    body: SummaryDecision,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> AppraisalInfo:
    """Accept or reject the AI summary draft (the HITL gate)."""
    try:
        data = await performance_service.decide_summary(db, appraisal_id, body.action, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return AppraisalInfo.model_validate(data)


@hr_router.post("/appraisals/{appraisal_id}/manager-review", response_model=AppraisalInfo)
async def manager_review(
    appraisal_id: UUID,
    body: ManagerReviewSubmit,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> AppraisalInfo:
    try:
        data = await performance_service.submit_manager_review(db, appraisal_id, body, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return AppraisalInfo.model_validate(data)


# ── ESS: my appraisals + self review ──────────────────────────────────
@ess_router.get("/appraisals", response_model=list[AppraisalInfo])
async def my_appraisals(
    user: CurrentUser = Depends(get_current_employee),
    db: AsyncSession = Depends(get_db),
) -> list[AppraisalInfo]:
    try:
        rows = await performance_service.list_my_appraisals(db, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return [AppraisalInfo.model_validate(a) for a in rows]


@ess_router.post("/appraisals/{appraisal_id}/self-review", response_model=AppraisalInfo)
async def submit_self_review(
    appraisal_id: UUID,
    body: SelfReviewSubmit,
    user: CurrentUser = Depends(get_current_employee),
    db: AsyncSession = Depends(get_db),
) -> AppraisalInfo:
    try:
        data = await performance_service.submit_self_review(db, appraisal_id, body, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return AppraisalInfo.model_validate(data)
