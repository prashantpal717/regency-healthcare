"""Insurance / TPA claims endpoints (Epic E6).

Cashless claim lifecycle on the E3 ledger. Billing-staff-gated. Transport
only — the state machine lives in :mod:`app.services.billing.claim_service`.

- ``POST /claims``                  — raise a claim
- ``GET  /claims``                  — claim work queue (filter status / account)
- ``GET  /claims/{id}``             — claim detail + event history
- ``POST /claims/{id}/transition``  — advance the claim (preauth/submit/…/settle)
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_current_billing_staff
from app.schemas.billing_claim import ClaimTransitionRequest, CreateClaimRequest
from app.services.billing import claim_service
from app.services.billing.claim_service import ClaimError

router = APIRouter(prefix="/api/billing/claims", tags=["billing-claims"])


@router.post("", status_code=status.HTTP_201_CREATED)
async def create_claim(
    body: CreateClaimRequest,
    user: CurrentUser = Depends(get_current_billing_staff),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await claim_service.create_claim(
            db,
            account_id=body.account_id, payer_id=body.payer_id,
            policy_no=body.policy_no, member_id=body.member_id,
            claimed_paise=body.claimed_paise, copay_paise=body.copay_paise,
            created_by=user.user_id,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


@router.get("")
async def list_claims(
    claim_status: str | None = Query(None, alias="status"),
    account_id: UUID | None = Query(None),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    user: CurrentUser = Depends(get_current_billing_staff),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    return await claim_service.list_claims(
        db, status=claim_status, account_id=account_id, page=page, size=size
    )


@router.get("/{claim_id}")
async def get_claim(
    claim_id: UUID,
    user: CurrentUser = Depends(get_current_billing_staff),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await claim_service.get_claim(db, claim_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.post("/{claim_id}/transition", status_code=status.HTTP_201_CREATED)
async def transition_claim(
    claim_id: UUID,
    body: ClaimTransitionRequest,
    user: CurrentUser = Depends(get_current_billing_staff),
    db: AsyncSession = Depends(get_db),
) -> dict:
    payload = body.model_dump(exclude_unset=True)
    action = payload.pop("action")
    try:
        return await claim_service.apply_transition(
            db, claim_id, action, data=payload, actor_id=user.user_id
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ClaimError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
