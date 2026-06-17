"""Reimbursement API (HR programme Phase 2).

Two routers share :mod:`app.services.reimbursement_service`:

* ``ess_router`` (``/api/employee/me/reimbursements``, :func:`get_current_employee`)
  — the signed-in employee drafts, submits and tracks their own claims.
* ``hr_router`` (``/api/hr/reimbursements``, :func:`get_current_hr`) — review:
  approve (optionally reduced), reject, and mark paid.

Transport only; domain errors map ``ValueError`` → 400, ``PermissionError`` →
403, ``LookupError`` → 404.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_current_employee, get_current_hr
from app.schemas.reimbursement import (
    ApproveRequest,
    ClaimCreate,
    ClaimInfo,
    PayRequest,
    RejectRequest,
)
from app.services import reimbursement_service

ess_router = APIRouter(prefix="/api/employee/me/reimbursements", tags=["reimbursement-ess"])
hr_router = APIRouter(prefix="/api/hr/reimbursements", tags=["reimbursement"])


# ── ESS ───────────────────────────────────────────────────────────────
@ess_router.get("", response_model=list[ClaimInfo])
async def my_claims(
    user: CurrentUser = Depends(get_current_employee),
    db: AsyncSession = Depends(get_db),
) -> list[ClaimInfo]:
    try:
        rows = await reimbursement_service.list_my_claims(db, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return [ClaimInfo.model_validate(c) for c in rows]


@ess_router.post("", response_model=ClaimInfo, status_code=status.HTTP_201_CREATED)
async def create_claim(
    body: ClaimCreate,
    user: CurrentUser = Depends(get_current_employee),
    db: AsyncSession = Depends(get_db),
) -> ClaimInfo:
    try:
        data = await reimbursement_service.create_claim(db, user.user_id, body)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return ClaimInfo.model_validate(data)


@ess_router.post("/{claim_id}/submit", response_model=ClaimInfo)
async def submit_claim(
    claim_id: UUID,
    user: CurrentUser = Depends(get_current_employee),
    db: AsyncSession = Depends(get_db),
) -> ClaimInfo:
    try:
        data = await reimbursement_service.submit_claim(db, user.user_id, claim_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return ClaimInfo.model_validate(data)


# ── HR / finance ──────────────────────────────────────────────────────
@hr_router.get("", response_model=list[ClaimInfo])
async def list_claims(
    status_filter: str | None = Query(None, alias="status"),
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> list[ClaimInfo]:
    try:
        rows = await reimbursement_service.list_claims(db, status=status_filter)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return [ClaimInfo.model_validate(c) for c in rows]


@hr_router.get("/{claim_id}", response_model=ClaimInfo)
async def get_claim(
    claim_id: UUID,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> ClaimInfo:
    try:
        data = await reimbursement_service.get_claim(db, claim_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return ClaimInfo.model_validate(data)


@hr_router.post("/{claim_id}/approve", response_model=ClaimInfo)
async def approve_claim(
    claim_id: UUID,
    body: ApproveRequest,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> ClaimInfo:
    try:
        data = await reimbursement_service.approve_claim(db, claim_id, body, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return ClaimInfo.model_validate(data)


@hr_router.post("/{claim_id}/reject", response_model=ClaimInfo)
async def reject_claim(
    claim_id: UUID,
    body: RejectRequest,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> ClaimInfo:
    try:
        data = await reimbursement_service.reject_claim(db, claim_id, body.note, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return ClaimInfo.model_validate(data)


@hr_router.post("/{claim_id}/pay", response_model=ClaimInfo)
async def pay_claim(
    claim_id: UUID,
    body: PayRequest,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> ClaimInfo:
    try:
        data = await reimbursement_service.pay_claim(db, claim_id, body.payment_ref, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return ClaimInfo.model_validate(data)
