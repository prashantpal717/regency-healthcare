"""Locum / contract clinician API (HR programme P3.S4 — healthcare moat).

All routes require ``hr_manager`` / ``admin`` (:func:`get_current_hr`).
Transport only: validates input, delegates to
:mod:`app.services.locum_service`, maps domain errors (``ValueError`` → 400,
``LookupError`` → 404).

Endpoint catalogue (prefix ``/api/hr/locum``)
---------------------------------------------
- ``GET  /engagements``                  — list (filter status/dept/employee)
- ``POST /engagements``                  — propose an engagement
- ``GET  /engagements/{id}``             — detail + sessions + pay roll-up
- ``POST /engagements/{id}/decision``    — activate / complete / cancel
- ``POST /engagements/{id}/sessions``    — log a worked session
- ``POST /sessions/{id}/pay``            — mark a session paid
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_current_hr
from app.schemas.locum import (
    EngagementCreate,
    EngagementDecision,
    EngagementDetail,
    EngagementInfo,
    SessionCreate,
    SessionInfo,
)
from app.services import locum_service

router = APIRouter(prefix="/api/hr/locum", tags=["locum"])


@router.get("/engagements", response_model=list[EngagementInfo])
async def list_engagements(
    status_filter: str | None = Query(None, alias="status"),
    department_id: UUID | None = Query(None),
    employee_id: UUID | None = Query(None),
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> list[EngagementInfo]:
    try:
        rows = await locum_service.list_engagements(
            db, status=status_filter, department_id=department_id, employee_id=employee_id
        )
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return [EngagementInfo.model_validate(r) for r in rows]


@router.post("/engagements", response_model=EngagementInfo, status_code=status.HTTP_201_CREATED)
async def create_engagement(
    body: EngagementCreate,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> EngagementInfo:
    try:
        data = await locum_service.create_engagement(db, body, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return EngagementInfo.model_validate(data)


@router.get("/engagements/{engagement_id}", response_model=EngagementDetail)
async def get_engagement(
    engagement_id: UUID,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> EngagementDetail:
    try:
        data = await locum_service.get_engagement(db, engagement_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return EngagementDetail.model_validate(data)


@router.post("/engagements/{engagement_id}/decision", response_model=EngagementInfo)
async def decide_engagement(
    engagement_id: UUID,
    body: EngagementDecision,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> EngagementInfo:
    try:
        data = await locum_service.decide_engagement(db, engagement_id, body, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return EngagementInfo.model_validate(data)


@router.post(
    "/engagements/{engagement_id}/sessions",
    response_model=SessionInfo,
    status_code=status.HTTP_201_CREATED,
)
async def log_session(
    engagement_id: UUID,
    body: SessionCreate,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> SessionInfo:
    try:
        data = await locum_service.log_session(db, engagement_id, body, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return SessionInfo.model_validate(data)


@router.post("/sessions/{session_id}/pay", response_model=SessionInfo)
async def mark_session_paid(
    session_id: UUID,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> SessionInfo:
    try:
        data = await locum_service.mark_session_paid(db, session_id, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return SessionInfo.model_validate(data)
