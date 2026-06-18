"""Exit + auto-FnF API (HR programme Phase 2).

``hr_router`` (``/api/hr/exits``, :func:`get_current_hr`) — exit cases, the
clearance checklist, FnF computation (auto-pulling loans + reimbursements),
approval, and payout (which marks the employee exited). HR-admin only.

Transport only; domain errors map ``ValueError`` → 400, ``LookupError`` → 404.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_current_hr
from app.schemas.exit_ import (
    CaseCreate,
    CaseInfo,
    ClearanceUpdate,
    SettlementCompute,
)
from app.services import exit_service

hr_router = APIRouter(prefix="/api/hr/exits", tags=["exit"])


@hr_router.get("", response_model=list[CaseInfo])
async def list_cases(
    status_filter: str | None = Query(None, alias="status"),
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> list[CaseInfo]:
    try:
        rows = await exit_service.list_cases(db, status=status_filter)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return [CaseInfo.model_validate(c) for c in rows]


@hr_router.post("", response_model=CaseInfo, status_code=status.HTTP_201_CREATED)
async def create_case(
    body: CaseCreate,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> CaseInfo:
    try:
        data = await exit_service.create_case(db, body, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return CaseInfo.model_validate(data)


@hr_router.get("/{case_id}", response_model=CaseInfo)
async def get_case(
    case_id: UUID,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> CaseInfo:
    try:
        data = await exit_service.get_case(db, case_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return CaseInfo.model_validate(data)


@hr_router.post("/clearance/{item_id}", response_model=CaseInfo)
async def update_clearance(
    item_id: UUID,
    body: ClearanceUpdate,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> CaseInfo:
    try:
        data = await exit_service.update_clearance(db, item_id, body, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return CaseInfo.model_validate(data)


@hr_router.post("/{case_id}/settlement", response_model=CaseInfo)
async def compute_settlement(
    case_id: UUID,
    body: SettlementCompute,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> CaseInfo:
    """Compute the FnF, auto-pulling loan recovery + reimbursement payable."""
    try:
        data = await exit_service.compute_settlement(db, case_id, body, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return CaseInfo.model_validate(data)


@hr_router.post("/{case_id}/settlement/approve", response_model=CaseInfo)
async def approve_settlement(
    case_id: UUID,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> CaseInfo:
    try:
        data = await exit_service.approve_settlement(db, case_id, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return CaseInfo.model_validate(data)


@hr_router.post("/{case_id}/complete", response_model=CaseInfo)
async def complete_case(
    case_id: UUID,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> CaseInfo:
    """Pay the FnF and mark the employee exited."""
    try:
        data = await exit_service.complete_case(db, case_id, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return CaseInfo.model_validate(data)


@hr_router.post("/{case_id}/cancel", response_model=CaseInfo)
async def cancel_case(
    case_id: UUID,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> CaseInfo:
    try:
        data = await exit_service.cancel_case(db, case_id, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return CaseInfo.model_validate(data)
