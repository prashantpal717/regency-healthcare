"""Attrition-prediction API (HR programme Phase 2 — AI + HITL).

``hr_router`` (``/api/hr/attrition``, :func:`get_current_hr`) — run the
flight-risk scan, list the register, draft an AI retention action (staged
pending), and acknowledge/dismiss a risk (the HITL accept/reject gate).

Transport only; domain errors map ``ValueError`` → 400, ``LookupError`` → 404.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_current_hr
from app.schemas.attrition import (
    ActionRequest,
    DecisionRequest,
    RiskInfo,
    ScanRequest,
    ScanResult,
)
from app.services import attrition_service

hr_router = APIRouter(prefix="/api/hr/attrition", tags=["attrition"])


@hr_router.post("/scan", response_model=ScanResult)
async def scan(
    body: ScanRequest,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> ScanResult:
    data = await attrition_service.scan(
        db, user.user_id, hospital_id=body.hospital_id, language=body.language
    )
    return ScanResult.model_validate(data)


@hr_router.get("/risks", response_model=list[RiskInfo])
async def list_risks(
    status_filter: str | None = Query(None, alias="status"),
    band: str | None = Query(None),
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> list[RiskInfo]:
    try:
        rows = await attrition_service.list_risks(db, status=status_filter, band=band)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return [RiskInfo.model_validate(r) for r in rows]


@hr_router.post("/risks/{risk_id}/action", response_model=RiskInfo)
async def generate_action(
    risk_id: UUID,
    body: ActionRequest,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> RiskInfo:
    """Stage an AI-drafted retention action (pending — never auto-adopted)."""
    try:
        data = await attrition_service.generate_action(
            db, risk_id, user.user_id, language=body.language
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return RiskInfo.model_validate(data)


@hr_router.post("/risks/{risk_id}/decision", response_model=RiskInfo)
async def decide(
    risk_id: UUID,
    body: DecisionRequest,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> RiskInfo:
    """Acknowledge (adopt any pending AI action) or dismiss (discard it)."""
    try:
        data = await attrition_service.decide(db, risk_id, body.decision, body.note, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return RiskInfo.model_validate(data)
