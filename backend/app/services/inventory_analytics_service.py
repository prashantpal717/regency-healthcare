"""Inventory portal Phase 6 — analytics, at-risk digest, CSV exports.

Vendor-agnostic per ``services/CLAUDE.md``: domain errors only, no FastAPI.
All read-only aggregation over existing tables — no schema of its own.
"""

from __future__ import annotations

import csv
import io
from datetime import date, datetime, timedelta, timezone
from typing import Optional
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.inventory_portal import (
    ColdChainExcursion,
    ExcursionStatus,
    Indent,
    IndentLine,
    IndentStatus,
    InventoryItem,
    ItemStatus,
    RecallNotice,
    RecallStatus,
    Store,
    SupplyBatch,
    SupplyBatchStatus,
    VendorReturn,
    VendorReturnLine,
)
from app.schemas.inventory_portal import (
    AbcBucket,
    AnalyticsSummary,
    AtRiskDigest,
    CategoryValue,
    DigestRow,
    MoverItem,
)
from app.services.inventory_portal_service import _on_hand_by_item, _stock_status

_WINDOW_DAYS = 90


async def _outflow_by_item(db: AsyncSession, hospital_id: Optional[UUID], since: date) -> dict[UUID, int]:
    """Units that left stock per item over the window (indent issues + returns)."""
    out: dict[UUID, int] = {}

    indent_stmt = (
        select(IndentLine.item_id, func.coalesce(func.sum(IndentLine.quantity_issued), 0))
        .join(Indent, Indent.id == IndentLine.indent_id)
        .where(Indent.status == IndentStatus.issued)
        .group_by(IndentLine.item_id)
    )
    if hospital_id is not None:
        indent_stmt = indent_stmt.where(Indent.hospital_id == hospital_id)
    for item_id, qty in (await db.execute(indent_stmt)).all():
        out[item_id] = out.get(item_id, 0) + int(qty or 0)

    ret_stmt = (
        select(VendorReturnLine.item_id, func.coalesce(func.sum(VendorReturnLine.quantity), 0))
        .join(VendorReturn, VendorReturn.id == VendorReturnLine.return_id)
        .group_by(VendorReturnLine.item_id)
    )
    if hospital_id is not None:
        ret_stmt = ret_stmt.where(VendorReturn.hospital_id == hospital_id)
    for item_id, qty in (await db.execute(ret_stmt)).all():
        out[item_id] = out.get(item_id, 0) + int(qty or 0)
    return out


async def _batch_count(db: AsyncSession, hospital_id: Optional[UUID], *conds) -> int:
    stmt = select(func.count(SupplyBatch.id))
    if hospital_id is not None:
        stmt = stmt.join(Store, Store.id == SupplyBatch.store_id).where(Store.hospital_id == hospital_id)
    for c in conds:
        stmt = stmt.where(c)
    return int(await db.scalar(stmt) or 0)


async def analytics_summary(db: AsyncSession, hospital_id: Optional[UUID] = None) -> AnalyticsSummary:
    """Compute the analytics dashboard roll-up."""
    today = date.today()
    horizon = today + timedelta(days=90)
    rollup = await _on_hand_by_item(db, hospital_id)

    items = (await db.execute(select(InventoryItem))).scalars().all()
    active = [i for i in items if i.status == ItemStatus.active]

    # Value + counts by category; stock-out / low counts.
    cat_value: dict[str, int] = {}
    cat_items: dict[str, int] = {}
    stock_out = low = 0
    item_values: list[tuple[UUID, int]] = []
    for item in active:
        on_hand, _avail, value = rollup.get(item.id, (0, 0, 0))
        cat = item.category.value
        cat_value[cat] = cat_value.get(cat, 0) + value
        cat_items[cat] = cat_items.get(cat, 0) + 1
        item_values.append((item.id, value))
        state = _stock_status(on_hand, item.reorder_point)
        if state == "out":
            stock_out += 1
        elif state == "low":
            low += 1

    value_by_category = sorted(
        [CategoryValue(category=c, value_paise=v, item_count=cat_items[c]) for c, v in cat_value.items()],
        key=lambda x: x.value_paise, reverse=True,
    )

    # ABC by cumulative value share (A ≤80%, B ≤95%, C rest).
    total_value = sum(v for _, v in item_values) or 1
    item_values.sort(key=lambda x: x[1], reverse=True)
    buckets = {"A": [0, 0], "B": [0, 0], "C": [0, 0]}
    cum = 0
    for _item_id, value in item_values:
        cum += value
        share = cum / total_value
        cls = "A" if share <= 0.80 else "B" if share <= 0.95 else "C"
        buckets[cls][0] += 1
        buckets[cls][1] += value
    abc = [AbcBucket(abc_class=k, item_count=v[0], value_paise=v[1]) for k, v in buckets.items()]

    # Movers from outflow over the window.
    name_by_id = {i.id: i for i in active}
    outflow = await _outflow_by_item(db, hospital_id, today - timedelta(days=_WINDOW_DAYS))
    movers = [
        MoverItem(item_id=i, item_code=name_by_id[i].item_code, item_name_en=name_by_id[i].name_en, out_qty=q)
        for i, q in outflow.items() if i in name_by_id
    ]
    fast = sorted([m for m in movers if m.out_qty > 0], key=lambda m: m.out_qty, reverse=True)[:5]
    # Slow movers: items holding stock but little/no movement.
    moved = {m.item_id: m.out_qty for m in movers}
    slow_pool = [
        MoverItem(item_id=i.id, item_code=i.item_code, item_name_en=i.name_en, out_qty=moved.get(i.id, 0))
        for i in active if rollup.get(i.id, (0, 0, 0))[0] > 0
    ]
    slow = sorted(slow_pool, key=lambda m: m.out_qty)[:5]

    near = await _batch_count(db, hospital_id, SupplyBatch.status == SupplyBatchStatus.active,
                              SupplyBatch.quantity_available > 0, SupplyBatch.expiry_date.is_not(None),
                              SupplyBatch.expiry_date >= today, SupplyBatch.expiry_date <= horizon)
    expired = await _batch_count(db, hospital_id, SupplyBatch.status != SupplyBatchStatus.consumed,
                                 SupplyBatch.quantity_available > 0, SupplyBatch.expiry_date.is_not(None),
                                 SupplyBatch.expiry_date < today)

    rec_stmt = select(func.count(RecallNotice.id)).where(RecallNotice.status == RecallStatus.open)
    exc_stmt = select(func.count(ColdChainExcursion.id)).where(ColdChainExcursion.status == ExcursionStatus.open)
    if hospital_id is not None:
        exc_stmt = exc_stmt.where(ColdChainExcursion.hospital_id == hospital_id)
    open_recalls = int(await db.scalar(rec_stmt) or 0)
    open_excursions = int(await db.scalar(exc_stmt) or 0)

    return AnalyticsSummary(
        total_items=len(items), active_items=len(active),
        total_stock_value_paise=sum(v for _, v in item_values),
        stock_out_count=stock_out, low_stock_count=low,
        near_expiry_count=near, expired_count=expired,
        open_recalls=open_recalls, open_excursions=open_excursions,
        value_by_category=value_by_category, abc=abc, fast_movers=fast, slow_movers=slow,
    )


async def at_risk_digest(db: AsyncSession, hospital_id: Optional[UUID] = None) -> AtRiskDigest:
    """Assemble the daily-digest content (what a notification would send)."""
    today = date.today()
    horizon = today + timedelta(days=30)
    rollup = await _on_hand_by_item(db, hospital_id)

    low_rows: list[DigestRow] = []
    actives = (await db.execute(select(InventoryItem).where(InventoryItem.status == ItemStatus.active))).scalars().all()
    for item in actives:
        on_hand = rollup.get(item.id, (0, 0, 0))[0]
        state = _stock_status(on_hand, item.reorder_point)
        if state in ("low", "out"):
            low_rows.append(DigestRow(label=item.name_en, detail=f"on-hand {on_hand} / reorder {item.reorder_point}"))

    exp_stmt = (
        select(SupplyBatch, InventoryItem, Store)
        .join(InventoryItem, InventoryItem.id == SupplyBatch.item_id)
        .join(Store, Store.id == SupplyBatch.store_id)
        .where(SupplyBatch.status == SupplyBatchStatus.active, SupplyBatch.quantity_available > 0,
               SupplyBatch.expiry_date.is_not(None), SupplyBatch.expiry_date <= horizon)
        .order_by(SupplyBatch.expiry_date)
    )
    if hospital_id is not None:
        exp_stmt = exp_stmt.where(Store.hospital_id == hospital_id)
    expiring: list[DigestRow] = []
    for batch, item, store in (await db.execute(exp_stmt)).all():
        days = (batch.expiry_date - today).days
        expiring.append(DigestRow(label=item.name_en, detail=f"batch {batch.batch_number} @ {store.name_en} · {days}d"))

    rec_stmt = select(func.count(RecallNotice.id)).where(RecallNotice.status == RecallStatus.open)
    exc_stmt = select(func.count(ColdChainExcursion.id)).where(ColdChainExcursion.status == ExcursionStatus.open)
    if hospital_id is not None:
        exc_stmt = exc_stmt.where(ColdChainExcursion.hospital_id == hospital_id)

    return AtRiskDigest(
        generated_at=datetime.now(timezone.utc),
        low_stock_count=len(low_rows), expiring_30_count=len(expiring),
        open_recalls=int(await db.scalar(rec_stmt) or 0),
        open_excursions=int(await db.scalar(exc_stmt) or 0),
        low_stock=low_rows[:50], expiring_30=expiring[:50],
    )


# ── CSV exports ───────────────────────────────────────────────────────────────


async def valuation_csv(db: AsyncSession, hospital_id: Optional[UUID] = None) -> str:
    """Stock-valuation report: one row per item with on-hand + value."""
    rollup = await _on_hand_by_item(db, hospital_id)
    items = (await db.execute(
        select(InventoryItem).where(InventoryItem.status == ItemStatus.active).order_by(InventoryItem.name_en)
    )).scalars().all()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["item_code", "name", "category", "uom", "on_hand", "unit_cost_rupees", "stock_value_rupees"])
    for item in items:
        on_hand, _avail, value = rollup.get(item.id, (0, 0, 0))
        unit = (item.default_cost_paise or 0) / 100
        w.writerow([item.item_code, item.name_en, item.category.value, item.uom.value, on_hand,
                    f"{unit:.2f}", f"{value / 100:.2f}"])
    return buf.getvalue()


async def expiry_csv(db: AsyncSession, hospital_id: Optional[UUID] = None) -> str:
    """Expiry report: every dated active batch with days-to-expiry."""
    today = date.today()
    stmt = (
        select(SupplyBatch, InventoryItem, Store)
        .join(InventoryItem, InventoryItem.id == SupplyBatch.item_id)
        .join(Store, Store.id == SupplyBatch.store_id)
        .where(SupplyBatch.status == SupplyBatchStatus.active, SupplyBatch.quantity_available > 0,
               SupplyBatch.expiry_date.is_not(None))
        .order_by(SupplyBatch.expiry_date)
    )
    if hospital_id is not None:
        stmt = stmt.where(Store.hospital_id == hospital_id)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["item_code", "name", "store", "batch_number", "expiry_date", "days_to_expiry", "quantity"])
    for batch, item, store in (await db.execute(stmt)).all():
        w.writerow([item.item_code, item.name_en, store.name_en, batch.batch_number,
                    batch.expiry_date.isoformat(), (batch.expiry_date - today).days, batch.quantity_available])
    return buf.getvalue()
