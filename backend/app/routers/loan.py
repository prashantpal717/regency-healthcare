"""Loan API (HR programme Phase 2).

Two routers share :mod:`app.services.loan_service`:

* ``ess_router`` (``/api/employee/me/loans``, :func:`get_current_employee`) —
  the signed-in employee requests, tracks and cancels their own loans.
* ``hr_router`` (``/api/hr/loans``, :func:`get_current_hr`) — review: approve
  (fix rate/tenure/EMI), reject, disburse (build the schedule), record EMIs.

Transport only; domain errors map ``ValueError`` → 400, ``PermissionError`` →
403, ``LookupError`` → 404.
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_current_employee, get_current_hr
from app.schemas.loan import (
    ApproveRequest,
    LoanInfo,
    LoanRequest,
    RejectRequest,
)
from app.services import loan_service

ess_router = APIRouter(prefix="/api/employee/me/loans", tags=["loan-ess"])
hr_router = APIRouter(prefix="/api/hr/loans", tags=["loan"])


# ── ESS ───────────────────────────────────────────────────────────────
@ess_router.get("", response_model=list[LoanInfo])
async def my_loans(
    user: CurrentUser = Depends(get_current_employee),
    db: AsyncSession = Depends(get_db),
) -> list[LoanInfo]:
    try:
        rows = await loan_service.list_my_loans(db, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return [LoanInfo.model_validate(loan) for loan in rows]


@ess_router.post("", response_model=LoanInfo, status_code=status.HTTP_201_CREATED)
async def request_loan(
    body: LoanRequest,
    user: CurrentUser = Depends(get_current_employee),
    db: AsyncSession = Depends(get_db),
) -> LoanInfo:
    try:
        data = await loan_service.request_loan(db, user.user_id, body)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return LoanInfo.model_validate(data)


@ess_router.post("/{loan_id}/cancel", response_model=LoanInfo)
async def cancel_loan(
    loan_id: UUID,
    user: CurrentUser = Depends(get_current_employee),
    db: AsyncSession = Depends(get_db),
) -> LoanInfo:
    try:
        data = await loan_service.cancel_loan(db, user.user_id, loan_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return LoanInfo.model_validate(data)


# ── HR / finance ──────────────────────────────────────────────────────
@hr_router.get("", response_model=list[LoanInfo])
async def list_loans(
    status_filter: str | None = Query(None, alias="status"),
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> list[LoanInfo]:
    try:
        rows = await loan_service.list_loans(db, status=status_filter)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return [LoanInfo.model_validate(loan) for loan in rows]


@hr_router.get("/{loan_id}", response_model=LoanInfo)
async def get_loan(
    loan_id: UUID,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> LoanInfo:
    try:
        data = await loan_service.get_loan(db, loan_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return LoanInfo.model_validate(data)


@hr_router.post("/{loan_id}/approve", response_model=LoanInfo)
async def approve_loan(
    loan_id: UUID,
    body: ApproveRequest,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> LoanInfo:
    try:
        data = await loan_service.approve_loan(db, loan_id, body, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return LoanInfo.model_validate(data)


@hr_router.post("/{loan_id}/reject", response_model=LoanInfo)
async def reject_loan(
    loan_id: UUID,
    body: RejectRequest,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> LoanInfo:
    try:
        data = await loan_service.reject_loan(db, loan_id, body.note, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return LoanInfo.model_validate(data)


@hr_router.post("/{loan_id}/disburse", response_model=LoanInfo)
async def disburse_loan(
    loan_id: UUID,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> LoanInfo:
    """Disburse an approved loan and generate its EMI schedule."""
    try:
        data = await loan_service.disburse_loan(db, loan_id, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return LoanInfo.model_validate(data)


@hr_router.post("/repayments/{repayment_id}/pay", response_model=LoanInfo)
async def record_repayment(
    repayment_id: UUID,
    user: CurrentUser = Depends(get_current_hr),
    db: AsyncSession = Depends(get_db),
) -> LoanInfo:
    """Mark an EMI instalment paid (reduces the outstanding balance)."""
    try:
        data = await loan_service.record_repayment(db, repayment_id, user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return LoanInfo.model_validate(data)
