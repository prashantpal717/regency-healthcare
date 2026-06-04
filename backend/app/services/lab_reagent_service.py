"""Reagent-lot service — list, add, adjust, with derived alerts (L3-B).

Each lot carries a derived status: ``expired`` (past expiry), ``near_expiry``
(within 30 days), ``low`` (at/under reorder level), else ``ok``. Drives the
reagent dashboard so a tech replaces a lot before it stops a run.

Conventions: vendor-agnostic; raises ``ValueError``/``LookupError``; owns
its transaction.
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta
from typing import Any
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.lab_reagent import ReagentLot
from app.models.test_catalog import TestCatalog

log = structlog.get_logger()

_NEAR_EXPIRY_DAYS = 30


def _derive_status(lot: ReagentLot, *, today: date) -> str:
    if lot.expiry_date is not None and lot.expiry_date < today:
        return "expired"
    if lot.expiry_date is not None and lot.expiry_date <= today + timedelta(days=_NEAR_EXPIRY_DAYS):
        return "near_expiry"
    if lot.quantity_on_hand <= lot.reorder_level:
        return "low"
    return "ok"


async def list_lots(
    db: AsyncSession, *, hospital_id: UUID | None = None, active_only: bool = True
) -> list[dict[str, Any]]:
    """All reagent lots with their derived status + analyte name."""
    stmt = select(ReagentLot, TestCatalog.name_en).outerjoin(
        TestCatalog, ReagentLot.test_id == TestCatalog.id
    )
    if active_only:
        stmt = stmt.where(ReagentLot.is_active.is_(True))
    if hospital_id:
        stmt = stmt.where(ReagentLot.hospital_id == hospital_id)
    stmt = stmt.order_by(ReagentLot.expiry_date.asc().nullslast())

    today = date.today()
    rows = (await db.execute(stmt)).all()
    return [
        {
            "id": lot.id,
            "name": lot.name,
            "lot_number": lot.lot_number,
            "vendor": lot.vendor,
            "test_id": lot.test_id,
            "test_name": test_name,
            "unit": lot.unit,
            "quantity_on_hand": lot.quantity_on_hand,
            "reorder_level": lot.reorder_level,
            "received_date": lot.received_date,
            "expiry_date": lot.expiry_date,
            "status": _derive_status(lot, today=today),
        }
        for lot, test_name in rows
    ]


async def create_lot(
    db: AsyncSession,
    *,
    name: str,
    lot_number: str,
    test_id: UUID | None = None,
    vendor: str | None = None,
    unit: str | None = None,
    quantity_on_hand: int = 0,
    reorder_level: int = 5,
    received_date: date | None = None,
    expiry_date: date | None = None,
    hospital_id: UUID | None = None,
) -> dict[str, Any]:
    """Add a received reagent lot.

    Raises:
        ValueError: missing name/lot number.
    """
    if not (name or "").strip() or not (lot_number or "").strip():
        raise ValueError("Reagent name and lot number are required.")

    lot = ReagentLot(
        id=uuid.uuid4(),
        hospital_id=hospital_id,
        test_id=test_id,
        name=name.strip(),
        lot_number=lot_number.strip(),
        vendor=vendor,
        unit=unit,
        quantity_on_hand=quantity_on_hand,
        reorder_level=reorder_level,
        received_date=received_date,
        expiry_date=expiry_date,
        is_active=True,
    )
    db.add(lot)
    await db.commit()
    log.info("lab_reagent_lot_created", lot_id=str(lot.id), lot_number=lot.lot_number)
    return {
        "id": lot.id,
        "name": lot.name,
        "lot_number": lot.lot_number,
        "vendor": lot.vendor,
        "test_id": lot.test_id,
        "test_name": None,
        "unit": lot.unit,
        "quantity_on_hand": lot.quantity_on_hand,
        "reorder_level": lot.reorder_level,
        "received_date": lot.received_date,
        "expiry_date": lot.expiry_date,
        "status": _derive_status(lot, today=date.today()),
    }


async def adjust_quantity(
    db: AsyncSession, *, lot_id: UUID, delta: int
) -> dict[str, Any]:
    """Increment/decrement a lot's quantity (clamped at zero).

    Raises:
        LookupError: lot not found.
    """
    lot = (
        await db.execute(select(ReagentLot).where(ReagentLot.id == lot_id))
    ).scalar_one_or_none()
    if lot is None:
        raise LookupError("Reagent lot not found")
    lot.quantity_on_hand = max(0, lot.quantity_on_hand + delta)
    await db.commit()
    return {
        "id": lot.id,
        "name": lot.name,
        "lot_number": lot.lot_number,
        "vendor": lot.vendor,
        "test_id": lot.test_id,
        "test_name": None,
        "unit": lot.unit,
        "quantity_on_hand": lot.quantity_on_hand,
        "reorder_level": lot.reorder_level,
        "received_date": lot.received_date,
        "expiry_date": lot.expiry_date,
        "status": _derive_status(lot, today=date.today()),
    }
