"""Billing configuration endpoints — tariff master, rate plans, payers.

Epic E2 of the Billing & Payments programme. Admin/finance-gated CRUD over
the price catalogue, plus the price-quote resolver the rest of the
programme builds on.

All routes require the ``admin`` or ``finance`` role
(:func:`app.dependencies.get_current_billing_admin`). Transport only —
business logic + domain errors live in
:mod:`app.services.billing.tariff_service`.

Endpoint catalogue
------------------
- ``GET/POST       /tariffs``                  — list / create tariffs
- ``PATCH          /tariffs/{id}``             — update a tariff
- ``GET            /tariffs/{id}/quote``       — resolved price + GST split
- ``GET/POST       /rate-plans``               — list / create rate plans
- ``PATCH          /rate-plans/{id}``          — update a rate plan
- ``GET/PUT        /rate-plans/{id}/rates``    — list / upsert payer rates
- ``GET/POST       /payers``                   — list / create payers
- ``PATCH          /payers/{id}``              — update a payer
"""

from __future__ import annotations

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import CurrentUser, get_current_billing_admin
from app.schemas.billing_catalog import (
    PackageCreate,
    PackageOut,
    PayerCreate,
    PayerOut,
    PayerUpdate,
    PriceQuote,
    RatePlanCreate,
    RatePlanOut,
    RatePlanUpdate,
    TariffCreate,
    TariffOut,
    TariffRateOut,
    TariffRateUpsert,
    TariffUpdate,
)
from app.services.billing import package_service, tariff_service
from app.services.billing.package_service import PackageError
from app.services.billing.tariff_service import CatalogError

router = APIRouter(prefix="/api/billing/config", tags=["billing-config"])


# ── Tariffs ──────────────────────────────────────────────────────────
@router.get("/tariffs", response_model=list[TariffOut])
async def list_tariffs(
    category: str | None = Query(None),
    active: bool | None = Query(None),
    q: str | None = Query(None, max_length=120),
    page: int = Query(1, ge=1),
    size: int = Query(50, ge=1, le=200),
    user: CurrentUser = Depends(get_current_billing_admin),
    db: AsyncSession = Depends(get_db),
) -> list[TariffOut]:
    rows = await tariff_service.list_tariffs(
        db, category=category, active=active, q=q, page=page, size=size
    )
    return [TariffOut.model_validate(r) for r in rows]


@router.post("/tariffs", response_model=TariffOut, status_code=status.HTTP_201_CREATED)
async def create_tariff(
    body: TariffCreate,
    user: CurrentUser = Depends(get_current_billing_admin),
    db: AsyncSession = Depends(get_db),
) -> TariffOut:
    try:
        tariff = await tariff_service.create_tariff(db, body.model_dump())
    except CatalogError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return TariffOut.model_validate(tariff)


@router.patch("/tariffs/{tariff_id}", response_model=TariffOut)
async def update_tariff(
    tariff_id: UUID,
    body: TariffUpdate,
    user: CurrentUser = Depends(get_current_billing_admin),
    db: AsyncSession = Depends(get_db),
) -> TariffOut:
    try:
        tariff = await tariff_service.update_tariff(
            db, tariff_id, body.model_dump(exclude_unset=True)
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except CatalogError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return TariffOut.model_validate(tariff)


@router.get("/tariffs/{tariff_id}/quote", response_model=PriceQuote)
async def quote_price(
    tariff_id: UUID,
    rate_plan_id: UUID | None = Query(None),
    user: CurrentUser = Depends(get_current_billing_admin),
    db: AsyncSession = Depends(get_db),
) -> PriceQuote:
    try:
        data = await tariff_service.quote(db, tariff_id, rate_plan_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return PriceQuote.model_validate(data)


# ── Rate plans ───────────────────────────────────────────────────────
@router.get("/rate-plans", response_model=list[RatePlanOut])
async def list_rate_plans(
    user: CurrentUser = Depends(get_current_billing_admin),
    db: AsyncSession = Depends(get_db),
) -> list[RatePlanOut]:
    rows = await tariff_service.list_rate_plans(db)
    return [RatePlanOut.model_validate(r) for r in rows]


@router.post("/rate-plans", response_model=RatePlanOut, status_code=status.HTTP_201_CREATED)
async def create_rate_plan(
    body: RatePlanCreate,
    user: CurrentUser = Depends(get_current_billing_admin),
    db: AsyncSession = Depends(get_db),
) -> RatePlanOut:
    try:
        plan = await tariff_service.create_rate_plan(db, body.model_dump())
    except CatalogError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return RatePlanOut.model_validate(plan)


@router.patch("/rate-plans/{plan_id}", response_model=RatePlanOut)
async def update_rate_plan(
    plan_id: UUID,
    body: RatePlanUpdate,
    user: CurrentUser = Depends(get_current_billing_admin),
    db: AsyncSession = Depends(get_db),
) -> RatePlanOut:
    try:
        plan = await tariff_service.update_rate_plan(
            db, plan_id, body.model_dump(exclude_unset=True)
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return RatePlanOut.model_validate(plan)


@router.get("/rate-plans/{plan_id}/rates", response_model=list[TariffRateOut])
async def list_tariff_rates(
    plan_id: UUID,
    user: CurrentUser = Depends(get_current_billing_admin),
    db: AsyncSession = Depends(get_db),
) -> list[TariffRateOut]:
    rows = await tariff_service.list_tariff_rates(db, plan_id)
    return [TariffRateOut.model_validate(r) for r in rows]


@router.put(
    "/rate-plans/{plan_id}/rates",
    response_model=TariffRateOut,
    status_code=status.HTTP_201_CREATED,
)
async def upsert_tariff_rate(
    plan_id: UUID,
    body: TariffRateUpsert,
    user: CurrentUser = Depends(get_current_billing_admin),
    db: AsyncSession = Depends(get_db),
) -> TariffRateOut:
    try:
        rate = await tariff_service.upsert_tariff_rate(db, plan_id, body.model_dump())
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    return TariffRateOut.model_validate(rate)


# ── Packages (E5) ────────────────────────────────────────────────────
@router.get("/packages", response_model=list[PackageOut])
async def list_packages(
    user: CurrentUser = Depends(get_current_billing_admin),
    db: AsyncSession = Depends(get_db),
) -> list[PackageOut]:
    rows = await package_service.list_packages(db, active=None)
    return [PackageOut.model_validate(p) for p in rows]


@router.post("/packages", response_model=PackageOut, status_code=status.HTTP_201_CREATED)
async def create_package(
    body: PackageCreate,
    user: CurrentUser = Depends(get_current_billing_admin),
    db: AsyncSession = Depends(get_db),
) -> PackageOut:
    try:
        pkg = await package_service.create_package(db, body.model_dump())
    except PackageError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return PackageOut.model_validate(pkg)


# ── Payers ───────────────────────────────────────────────────────────
@router.get("/payers", response_model=list[PayerOut])
async def list_payers(
    payer_type: str | None = Query(None, alias="type"),
    active: bool | None = Query(None),
    user: CurrentUser = Depends(get_current_billing_admin),
    db: AsyncSession = Depends(get_db),
) -> list[PayerOut]:
    rows = await tariff_service.list_payers(db, type_=payer_type, active=active)
    return [PayerOut.model_validate(r) for r in rows]


@router.post("/payers", response_model=PayerOut, status_code=status.HTTP_201_CREATED)
async def create_payer(
    body: PayerCreate,
    user: CurrentUser = Depends(get_current_billing_admin),
    db: AsyncSession = Depends(get_db),
) -> PayerOut:
    try:
        payer = await tariff_service.create_payer(db, body.model_dump())
    except CatalogError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return PayerOut.model_validate(payer)


@router.patch("/payers/{payer_id}", response_model=PayerOut)
async def update_payer(
    payer_id: UUID,
    body: PayerUpdate,
    user: CurrentUser = Depends(get_current_billing_admin),
    db: AsyncSession = Depends(get_db),
) -> PayerOut:
    try:
        payer = await tariff_service.update_payer(
            db, payer_id, body.model_dump(exclude_unset=True)
        )
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
    except CatalogError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return PayerOut.model_validate(payer)
