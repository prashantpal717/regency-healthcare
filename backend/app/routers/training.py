"""Training / L&D API (HR programme Phase 2).

Two routers share :mod:`app.services.training_service`:

* ``hr_router`` (``/api/hr/training``, :func:`get_current_hr`) — course
  catalogue, session scheduling, nominations and completion marking.
* ``ess_router`` (``/api/employee/me``, :func:`get_current_employee`) — the
  signed-in employee's training records.

Transport only; domain errors map ``ValueError`` → 400, ``LookupError`` → 404.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_current_employee, get_current_hr
from app.schemas.training import (
    CompletionRequest,
    CourseCreate,
    CourseInfo,
    NominateRequest,
    RecordInfo,
    SessionCreate,
    SessionInfo,
)
from app.services import training_service

hr_router = APIRouter(prefix="/api/hr/training", tags=["training"])
ess_router = APIRouter(prefix="/api/employee/me", tags=["training-ess"])


# ── HR: courses ───────────────────────────────────────────────────────
@hr_router.get("/courses", response_model=list[CourseInfo])
async def list_courses(
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> list[CourseInfo]:
    return [CourseInfo.model_validate(c) for c in await training_service.list_courses(db)]


@hr_router.post("/courses", response_model=CourseInfo, status_code=status.HTTP_201_CREATED)
async def create_course(
    body: CourseCreate,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> CourseInfo:
    try:
        data = await training_service.create_course(db, body, user.user_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return CourseInfo.model_validate(data)


# ── HR: sessions ──────────────────────────────────────────────────────
@hr_router.get("/sessions", response_model=list[SessionInfo])
async def list_sessions(
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> list[SessionInfo]:
    return [SessionInfo.model_validate(s) for s in await training_service.list_sessions(db)]


@hr_router.post("/sessions", response_model=SessionInfo, status_code=status.HTTP_201_CREATED)
async def schedule_session(
    body: SessionCreate,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> SessionInfo:
    try:
        data = await training_service.schedule_session(db, body, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return SessionInfo.model_validate(data)


# ── HR: records ───────────────────────────────────────────────────────
@hr_router.post("/nominate", response_model=list[RecordInfo], status_code=status.HTTP_201_CREATED)
async def nominate(
    body: NominateRequest,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> list[RecordInfo]:
    try:
        rows = await training_service.nominate(db, body, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return [RecordInfo.model_validate(r) for r in rows]


@hr_router.get("/records", response_model=list[RecordInfo])
async def list_records(
    session_id: UUID | None = Query(None),
    employee_id: UUID | None = Query(None),
    status_filter: str | None = Query(None, alias="status"),
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> list[RecordInfo]:
    try:
        rows = await training_service.list_records(
            db, session_id=session_id, employee_id=employee_id, status=status_filter
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return [RecordInfo.model_validate(r) for r in rows]


@hr_router.post("/records/{record_id}/complete", response_model=RecordInfo)
async def mark_completion(
    record_id: UUID,
    body: CompletionRequest,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> RecordInfo:
    try:
        data = await training_service.mark_completion(db, record_id, body, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return RecordInfo.model_validate(data)


# ── ESS: my training ──────────────────────────────────────────────────
@ess_router.get("/training", response_model=list[RecordInfo])
async def my_training(
    user: CurrentUser = Depends(get_current_employee),
    db: AsyncSession = Depends(get_db),
) -> list[RecordInfo]:
    try:
        rows = await training_service.list_my_records(db, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return [RecordInfo.model_validate(r) for r in rows]
