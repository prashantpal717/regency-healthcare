"""Tariff service — the price resolver + catalogue CRUD (Epic E2).

Business rules live here; routers stay transport-only and map the domain
errors below to HTTP. Vendor-agnostic (no FastAPI imports), per the
services contract.

The **resolver** is the part the rest of the billing programme depends on:
``resolve_price_paise`` / ``quote`` answer "what does service X cost for
payer Y today?" — used by the admin config preview now and by E3 charge
capture later. Resolution order:

    1. an effective :class:`TariffRate` row for (rate_plan, tariff)
    2. otherwise the tariff's ``base_price_paise`` (the self-pay price)
"""

from __future__ import annotations

from datetime import date
from typing import Any
from uuid import UUID

import structlog
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.billing_catalog import (
    Payer,
    PayerType,
    RatePlan,
    Tariff,
    TariffCategory,
    TariffRate,
)
from app.services.billing.money import apply_pct

log = structlog.get_logger()


class CatalogError(ValueError):
    """Raised for catalogue validation failures (duplicate code, bad enum)."""


# ── Resolver ─────────────────────────────────────────────────────────


async def resolve_price_paise(
    db: AsyncSession,
    tariff: Tariff,
    rate_plan_id: UUID | None,
    on_date: date | None = None,
) -> int:
    """Resolve the effective unit price (paise) for a tariff under a plan.

    Falls back to ``tariff.base_price_paise`` when no rate-plan override
    applies (self-pay, or a plan that hasn't priced this tariff).
    """
    if rate_plan_id is None:
        return int(tariff.base_price_paise)

    on_date = on_date or date.today()
    row = (
        await db.execute(
            select(TariffRate)
            .where(
                TariffRate.rate_plan_id == rate_plan_id,
                TariffRate.tariff_id == tariff.id,
                TariffRate.effective_from <= on_date,
                or_(TariffRate.effective_to.is_(None), TariffRate.effective_to >= on_date),
            )
            .order_by(TariffRate.effective_from.desc())
            .limit(1)
        )
    ).scalar_one_or_none()
    return int(row.price_paise) if row is not None else int(tariff.base_price_paise)


async def quote(
    db: AsyncSession,
    tariff_id: UUID,
    rate_plan_id: UUID | None = None,
    on_date: date | None = None,
) -> dict[str, Any]:
    """Full price quote for one unit: resolved price + GST split.

    Raises ``LookupError`` if the tariff doesn't exist.
    """
    tariff = (
        await db.execute(select(Tariff).where(Tariff.id == tariff_id))
    ).scalar_one_or_none()
    if tariff is None:
        raise LookupError("Tariff not found")

    unit = await resolve_price_paise(db, tariff, rate_plan_id, on_date)
    gst = apply_pct(unit, tariff.gst_rate) if tariff.is_taxable else 0
    return {
        "tariff_id": tariff.id,
        "tariff_code": tariff.code,
        "name_en": tariff.name_en,
        "rate_plan_id": rate_plan_id,
        "unit_price_paise": unit,
        "gst_rate": tariff.gst_rate,
        "is_taxable": tariff.is_taxable,
        "gst_paise": gst,
        "total_paise": unit + gst,
    }


# ── Tariffs CRUD ─────────────────────────────────────────────────────


def _coerce_category(value: str) -> TariffCategory:
    try:
        return TariffCategory(value)
    except ValueError as exc:
        raise CatalogError(f"Invalid tariff category: {value!r}") from exc


async def list_tariffs(
    db: AsyncSession,
    *,
    category: str | None = None,
    active: bool | None = None,
    q: str | None = None,
    page: int = 1,
    size: int = 50,
) -> list[Tariff]:
    stmt = select(Tariff)
    if category:
        stmt = stmt.where(Tariff.category == _coerce_category(category))
    if active is not None:
        stmt = stmt.where(Tariff.is_active == active)
    if q:
        pattern = f"%{q.strip()}%"
        stmt = stmt.where(or_(Tariff.name_en.ilike(pattern), Tariff.code.ilike(pattern)))
    stmt = stmt.order_by(Tariff.category, Tariff.name_en).offset((page - 1) * size).limit(size)
    return list((await db.execute(stmt)).scalars().all())


async def create_tariff(db: AsyncSession, data: dict[str, Any]) -> Tariff:
    data = {**data, "category": _coerce_category(data["category"])}
    await _ensure_code_free(db, Tariff, data["code"])
    tariff = Tariff(**data)
    db.add(tariff)
    await db.commit()
    await db.refresh(tariff)
    log.info("billing_tariff_created", tariff_id=str(tariff.id), code=tariff.code)
    return tariff


async def update_tariff(db: AsyncSession, tariff_id: UUID, data: dict[str, Any]) -> Tariff:
    tariff = (
        await db.execute(select(Tariff).where(Tariff.id == tariff_id))
    ).scalar_one_or_none()
    if tariff is None:
        raise LookupError("Tariff not found")
    if "category" in data and data["category"] is not None:
        data["category"] = _coerce_category(data["category"])
    for key, value in data.items():
        if value is not None:
            setattr(tariff, key, value)
    await db.commit()
    await db.refresh(tariff)
    return tariff


# ── Rate plans CRUD ──────────────────────────────────────────────────


async def list_rate_plans(db: AsyncSession) -> list[RatePlan]:
    return list(
        (await db.execute(select(RatePlan).order_by(RatePlan.name))).scalars().all()
    )


async def create_rate_plan(db: AsyncSession, data: dict[str, Any]) -> RatePlan:
    await _ensure_code_free(db, RatePlan, data["code"])
    plan = RatePlan(**data)
    if plan.is_default:
        await _clear_default_rate_plan(db)
    db.add(plan)
    await db.commit()
    await db.refresh(plan)
    log.info("billing_rate_plan_created", rate_plan_id=str(plan.id), code=plan.code)
    return plan


async def update_rate_plan(db: AsyncSession, plan_id: UUID, data: dict[str, Any]) -> RatePlan:
    plan = (
        await db.execute(select(RatePlan).where(RatePlan.id == plan_id))
    ).scalar_one_or_none()
    if plan is None:
        raise LookupError("Rate plan not found")
    if data.get("is_default") is True:
        await _clear_default_rate_plan(db)
    for key, value in data.items():
        if value is not None:
            setattr(plan, key, value)
    await db.commit()
    await db.refresh(plan)
    return plan


async def list_tariff_rates(db: AsyncSession, rate_plan_id: UUID) -> list[TariffRate]:
    return list(
        (
            await db.execute(
                select(TariffRate)
                .where(TariffRate.rate_plan_id == rate_plan_id)
                .order_by(TariffRate.effective_from.desc())
            )
        ).scalars().all()
    )


async def upsert_tariff_rate(
    db: AsyncSession, rate_plan_id: UUID, data: dict[str, Any]
) -> TariffRate:
    """Set a payer-specific price for a tariff in a plan (effective today).

    A new effective-dated row is inserted (history preserved) rather than
    mutating an existing one. Raises ``LookupError`` if the plan or tariff
    is missing.
    """
    plan = (
        await db.execute(select(RatePlan).where(RatePlan.id == rate_plan_id))
    ).scalar_one_or_none()
    if plan is None:
        raise LookupError("Rate plan not found")
    tariff = (
        await db.execute(select(Tariff).where(Tariff.id == data["tariff_id"]))
    ).scalar_one_or_none()
    if tariff is None:
        raise LookupError("Tariff not found")

    rate = TariffRate(
        rate_plan_id=rate_plan_id,
        tariff_id=data["tariff_id"],
        price_paise=data["price_paise"],
        effective_from=data.get("effective_from") or date.today(),
        effective_to=data.get("effective_to"),
    )
    db.add(rate)
    await db.commit()
    await db.refresh(rate)
    log.info(
        "billing_tariff_rate_upserted",
        rate_plan_id=str(rate_plan_id),
        tariff_id=str(data["tariff_id"]),
    )
    return rate


# ── Payers CRUD ──────────────────────────────────────────────────────


def _coerce_payer_type(value: str) -> PayerType:
    try:
        return PayerType(value)
    except ValueError as exc:
        raise CatalogError(f"Invalid payer type: {value!r}") from exc


async def list_payers(
    db: AsyncSession, *, type_: str | None = None, active: bool | None = None
) -> list[Payer]:
    stmt = select(Payer)
    if type_:
        stmt = stmt.where(Payer.type == _coerce_payer_type(type_))
    if active is not None:
        stmt = stmt.where(Payer.is_active == active)
    return list((await db.execute(stmt.order_by(Payer.name))).scalars().all())


async def create_payer(db: AsyncSession, data: dict[str, Any]) -> Payer:
    data = {**data, "type": _coerce_payer_type(data["type"])}
    await _ensure_code_free(db, Payer, data["code"])
    payer = Payer(**data)
    db.add(payer)
    await db.commit()
    await db.refresh(payer)
    log.info("billing_payer_created", payer_id=str(payer.id), code=payer.code)
    return payer


async def update_payer(db: AsyncSession, payer_id: UUID, data: dict[str, Any]) -> Payer:
    payer = (
        await db.execute(select(Payer).where(Payer.id == payer_id))
    ).scalar_one_or_none()
    if payer is None:
        raise LookupError("Payer not found")
    if "type" in data and data["type"] is not None:
        data["type"] = _coerce_payer_type(data["type"])
    for key, value in data.items():
        if value is not None:
            setattr(payer, key, value)
    await db.commit()
    await db.refresh(payer)
    return payer


# ── Helpers ──────────────────────────────────────────────────────────


async def _ensure_code_free(db: AsyncSession, model: type, code: str) -> None:
    exists = (
        await db.execute(select(model.id).where(model.code == code))
    ).scalar_one_or_none()
    if exists is not None:
        raise CatalogError(f"Code {code!r} is already in use.")


async def _clear_default_rate_plan(db: AsyncSession) -> None:
    """Demote any existing default plan so at most one stays default."""
    plans = (
        await db.execute(select(RatePlan).where(RatePlan.is_default.is_(True)))
    ).scalars().all()
    for plan in plans:
        plan.is_default = False
