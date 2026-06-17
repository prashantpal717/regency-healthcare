"""Onboarding API (HR programme Phase 2).

``hr_router`` (``/api/hr/onboarding``, :func:`get_current_hr`) — onboarding
cases, their checklist tasks, the human verification gate, and completion
(which converts a case into an employee). HR-admin only; new hires have no
account yet, so there is no ESS surface.

Transport only; domain errors map ``ValueError`` → 400, ``LookupError`` → 404.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_current_hr
from app.schemas.onboarding import (
    CaseCreate,
    CaseInfo,
    StatusUpdate,
    TaskCreate,
    TaskInfo,
    TaskSubmit,
    TaskVerify,
)
from app.services import onboarding_service

hr_router = APIRouter(prefix="/api/hr/onboarding", tags=["onboarding"])


# ── cases ─────────────────────────────────────────────────────────────
@hr_router.get("/cases", response_model=list[CaseInfo])
async def list_cases(
    status_filter: str | None = Query(None, alias="status"),
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> list[CaseInfo]:
    try:
        rows = await onboarding_service.list_cases(db, status=status_filter)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return [CaseInfo.model_validate(c) for c in rows]


@hr_router.post("/cases", response_model=CaseInfo, status_code=status.HTTP_201_CREATED)
async def create_case(
    body: CaseCreate,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> CaseInfo:
    try:
        data = await onboarding_service.create_case(db, body, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return CaseInfo.model_validate(data)


@hr_router.get("/cases/{case_id}", response_model=CaseInfo)
async def get_case(
    case_id: UUID,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> CaseInfo:
    try:
        data = await onboarding_service.get_case(db, case_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return CaseInfo.model_validate(data)


@hr_router.patch("/cases/{case_id}/status", response_model=CaseInfo)
async def update_status(
    case_id: UUID,
    body: StatusUpdate,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> CaseInfo:
    try:
        data = await onboarding_service.update_status(db, case_id, body.status, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return CaseInfo.model_validate(data)


@hr_router.post("/cases/{case_id}/complete", response_model=CaseInfo)
async def complete_case(
    case_id: UUID,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> CaseInfo:
    """Finish onboarding and convert the case into an employee."""
    try:
        data = await onboarding_service.complete_case(db, case_id, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return CaseInfo.model_validate(data)


# ── tasks ─────────────────────────────────────────────────────────────
@hr_router.post(
    "/cases/{case_id}/tasks", response_model=TaskInfo, status_code=status.HTTP_201_CREATED
)
async def add_task(
    case_id: UUID,
    body: TaskCreate,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> TaskInfo:
    try:
        data = await onboarding_service.add_task(db, case_id, body, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return TaskInfo.model_validate(data)


@hr_router.post("/tasks/{task_id}/submit", response_model=TaskInfo)
async def submit_task(
    task_id: UUID,
    body: TaskSubmit,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> TaskInfo:
    try:
        data = await onboarding_service.submit_task(db, task_id, body, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return TaskInfo.model_validate(data)


@hr_router.post("/tasks/{task_id}/verify", response_model=TaskInfo)
async def verify_task(
    task_id: UUID,
    body: TaskVerify,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> TaskInfo:
    """The human approval gate — verify or reject a submitted task."""
    try:
        data = await onboarding_service.verify_task(
            db, task_id, body.action, body.note, user.user_id
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return TaskInfo.model_validate(data)
