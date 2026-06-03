"""Billing portal endpoints — the staff billing desk (Epic E4).

Operational billing on the E3 ledger: dashboard, day-close, account list +
detail, ad-hoc charge capture, invoice generation, **counter collection**,
discounts (role-limited), and basic refunds.

All routes require a billing role (cashier / billing_exec / finance / admin)
via :func:`app.dependencies.get_current_billing_staff`. Transport only —
logic + domain errors live in :mod:`app.services.billing.portal_service`.
"""

from __future__ import annotations

from datetime import date as date_cls
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_current_billing_staff
from app.schemas.billing_portal import (
    AddChargeRequest,
    AdvanceRequest,
    ApplyPackageRequest,
    CollectRequest,
    DiscountRequest,
    OpenIpdRequest,
    RefundRequest,
)
from app.services.billing import portal_service

router = APIRouter(prefix="/api/billing/portal", tags=["billing-portal"])


# ── Dashboard + day-close ────────────────────────────────────────────
@router.get("/dashboard")
async def dashboard(
    hospital_id: UUID | None = Query(None),
    on: date_cls | None = Query(None, alias="date"),
    user: CurrentUser = Depends(get_current_billing_staff),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await portal_service.dashboard(db, hospital_id=hospital_id, on=on)


@router.get("/day-close")
async def day_close(
    on: date_cls | None = Query(None, alias="date"),
    hospital_id: UUID | None = Query(None),
    user: CurrentUser = Depends(get_current_billing_staff),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await portal_service.day_close(db, on=on, hospital_id=hospital_id)


# ── Pickers (catalogue / packages / patients) ───────────────────────
@router.get("/tariffs")
async def list_tariffs(
    q: str | None = Query(None, max_length=120),
    user: CurrentUser = Depends(get_current_billing_staff),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    return await portal_service.list_active_tariffs(db, q=q)


@router.get("/packages")
async def list_packages(
    user: CurrentUser = Depends(get_current_billing_staff),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    return await portal_service.list_packages(db)


@router.get("/payers")
async def list_payers(
    user: CurrentUser = Depends(get_current_billing_staff),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    return await portal_service.list_payers(db)


@router.get("/patients")
async def search_patients(
    q: str = Query(..., min_length=2, max_length=120),
    user: CurrentUser = Depends(get_current_billing_staff),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    return await portal_service.search_patients(db, q)


# ── Accounts ─────────────────────────────────────────────────────────
@router.post("/accounts/ipd", status_code=status.HTTP_201_CREATED)
async def open_ipd_account(
    body: OpenIpdRequest,
    user: CurrentUser = Depends(get_current_billing_staff),
    db: AsyncSession = Depends(get_db),
) -> dict:
    return await portal_service.open_ipd_account(
        db, body.patient_id,
        hospital_id=body.hospital_id, payer_id=body.payer_id, created_by=user.user_id,
    )


@router.get("/accounts")
async def list_accounts(
    acct_status: str | None = Query(None, alias="status"),
    hospital_id: UUID | None = Query(None),
    q: str | None = Query(None, max_length=120),
    page: int = Query(1, ge=1),
    size: int = Query(20, ge=1, le=100),
    user: CurrentUser = Depends(get_current_billing_staff),
    db: AsyncSession = Depends(get_db),
) -> list[dict]:
    return await portal_service.list_accounts(
        db, status=acct_status, hospital_id=hospital_id, q=q, page=page, size=size
    )


@router.get("/accounts/{account_id}")
async def account_detail(
    account_id: UUID,
    user: CurrentUser = Depends(get_current_billing_staff),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await portal_service.account_detail(db, account_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.post("/accounts/{account_id}/charges", status_code=status.HTTP_201_CREATED)
async def add_charge(
    account_id: UUID,
    body: AddChargeRequest,
    user: CurrentUser = Depends(get_current_billing_staff),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await portal_service.add_charge(
            db, account_id,
            description=body.description, category=body.category, quantity=body.quantity,
            tariff_id=body.tariff_id, unit_price_paise=body.unit_price_paise,
            gst_rate=body.gst_rate, is_taxable=body.is_taxable,
            discount_paise=body.discount_paise, posted_by=user.user_id,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


@router.post("/accounts/{account_id}/invoice", status_code=status.HTTP_201_CREATED)
async def generate_invoice(
    account_id: UUID,
    user: CurrentUser = Depends(get_current_billing_staff),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        inv = await portal_service.generate_account_invoice(
            db, account_id, created_by=user.user_id
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return {
        "invoice_id": str(inv.id),
        "invoice_number": inv.invoice_number,
        "total_paise": int(inv.total),
        "status": inv.status.value,
    }


@router.post("/accounts/{account_id}/collect", status_code=status.HTTP_201_CREATED)
async def collect_payment(
    account_id: UUID,
    body: CollectRequest,
    user: CurrentUser = Depends(get_current_billing_staff),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await portal_service.collect_payment(
            db, account_id,
            amount_paise=body.amount_paise, method=body.method,
            reference_no=body.reference_no, recorded_by=user.user_id,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


@router.post("/accounts/{account_id}/discount", status_code=status.HTTP_201_CREATED)
async def apply_discount(
    account_id: UUID,
    body: DiscountRequest,
    user: CurrentUser = Depends(get_current_billing_staff),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await portal_service.apply_discount(
            db, account_id,
            amount_paise=body.amount_paise, reason=body.reason,
            role=user.role, posted_by=user.user_id,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


@router.post("/accounts/{account_id}/refund", status_code=status.HTTP_201_CREATED)
async def record_refund(
    account_id: UUID,
    body: RefundRequest,
    user: CurrentUser = Depends(get_current_billing_staff),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await portal_service.record_refund(
            db, account_id,
            amount_paise=body.amount_paise, method=body.method,
            reason=body.reason, recorded_by=user.user_id,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


# ── IPD: advances, packages, discharge (E5) ──────────────────────────
@router.post("/accounts/{account_id}/advance", status_code=status.HTTP_201_CREATED)
async def collect_advance(
    account_id: UUID,
    body: AdvanceRequest,
    user: CurrentUser = Depends(get_current_billing_staff),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await portal_service.collect_advance(
            db, account_id,
            amount_paise=body.amount_paise, method=body.method, recorded_by=user.user_id,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


@router.post("/accounts/{account_id}/apply-package", status_code=status.HTTP_201_CREATED)
async def apply_package(
    account_id: UUID,
    body: ApplyPackageRequest,
    user: CurrentUser = Depends(get_current_billing_staff),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await portal_service.apply_package(
            db, account_id, body.package_id, posted_by=user.user_id,
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


@router.post("/accounts/{account_id}/discharge", status_code=status.HTTP_201_CREATED)
async def discharge_account(
    account_id: UUID,
    user: CurrentUser = Depends(get_current_billing_staff),
    db: AsyncSession = Depends(get_db),
) -> dict:
    try:
        return await portal_service.discharge_account(db, account_id, created_by=user.user_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
