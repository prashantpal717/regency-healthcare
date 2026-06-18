"""Inventory portal business logic — item master, stores, stock visibility.

Vendor-agnostic per ``services/CLAUDE.md``: no FastAPI types here. Domain
errors are raised as Python built-ins (``ValueError`` → 400,
``LookupError`` → 404) and the router maps them to HTTP.

The **batch is the atomic stock unit**. On-hand for an item is computed by
summing ``quantity_available`` over its *active* batches — there is no
denormalised stock counter to drift out of sync. Dashboard, alerts and
the item list all read through this single source of truth.
"""

from __future__ import annotations

from datetime import date, timedelta
from typing import Optional
from uuid import UUID

from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.inventory_portal import (
    InventoryItem,
    ItemStatus,
    Store,
    SupplyBatch,
    SupplyBatchStatus,
)
from app.schemas.inventory_portal import (
    AlertItem,
    AlertsResponse,
    BatchRow,
    DashboardSummary,
    ItemCreate,
    ItemRow,
    ItemUpdate,
    StoreCreate,
    StoreRow,
)

# Default near-expiry horizon (days). The market norm is a 90/30/7 tiered
# alert; Phase 1 surfaces the widest tier and Phase 5 makes it configurable.
NEAR_EXPIRY_DAYS = 90


# ── Stock roll-up helpers ─────────────────────────────────────────────────────


async def _on_hand_by_item(
    db: AsyncSession, hospital_id: Optional[UUID] = None
) -> dict[UUID, tuple[int, int, int]]:
    """Aggregate active-batch stock per item.

    Returns ``{item_id: (on_hand, available, value_paise)}`` where:
      * ``on_hand``   = Σ quantity_available
      * ``available`` = Σ (quantity_available − quantity_reserved)
      * ``value``     = Σ quantity_available × cost_price_paise

    Only ``active`` batches count — expired/recalled/quarantined stock is
    physically present but not dispensable, so it never inflates on-hand.
    Optionally scoped to one hospital via the batch's store.
    """
    stmt = (
        select(
            SupplyBatch.item_id,
            func.coalesce(func.sum(SupplyBatch.quantity_available), 0),
            func.coalesce(
                func.sum(SupplyBatch.quantity_available - SupplyBatch.quantity_reserved),
                0,
            ),
            func.coalesce(
                func.sum(
                    SupplyBatch.quantity_available
                    * func.coalesce(SupplyBatch.cost_price_paise, 0)
                ),
                0,
            ),
        )
        .where(SupplyBatch.status == SupplyBatchStatus.active)
        .group_by(SupplyBatch.item_id)
    )
    if hospital_id is not None:
        stmt = stmt.join(Store, Store.id == SupplyBatch.store_id).where(
            Store.hospital_id == hospital_id
        )
    rows = (await db.execute(stmt)).all()
    return {r[0]: (int(r[1]), int(r[2]), int(r[3])) for r in rows}


def _stock_status(on_hand: int, reorder_point: int) -> str:
    """Derive the traffic-light stock state for an item."""
    if on_hand <= 0:
        return "out"
    if on_hand <= reorder_point:
        return "low"
    return "ok"


# ── Items ─────────────────────────────────────────────────────────────────────


async def create_item(db: AsyncSession, body: ItemCreate) -> InventoryItem:
    """Create an item-master row. Raises ``ValueError`` on duplicate code/barcode."""
    existing = await db.scalar(
        select(InventoryItem).where(InventoryItem.item_code == body.item_code)
    )
    if existing is not None:
        raise ValueError(f"Item code '{body.item_code}' already exists")
    if body.barcode:
        dup = await db.scalar(
            select(InventoryItem).where(InventoryItem.barcode == body.barcode)
        )
        if dup is not None:
            raise ValueError(f"Barcode '{body.barcode}' already in use")

    item = InventoryItem(**body.model_dump())
    db.add(item)
    await db.commit()
    await db.refresh(item)
    return item


async def update_item(db: AsyncSession, item_id: UUID, body: ItemUpdate) -> InventoryItem:
    """Patch an item. Raises ``LookupError`` if missing."""
    item = await db.get(InventoryItem, item_id)
    if item is None:
        raise LookupError("Item not found")
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(item, field, value)
    await db.commit()
    await db.refresh(item)
    return item


async def list_items(
    db: AsyncSession,
    *,
    hospital_id: Optional[UUID] = None,
    search: Optional[str] = None,
    category: Optional[str] = None,
    status: Optional[str] = None,
    stock_status: Optional[str] = None,
) -> list[ItemRow]:
    """Return item-master rows enriched with live stock roll-up.

    Filters: free-text ``search`` (code / name), ``category``, item
    ``status``, and derived ``stock_status`` (ok/low/out). Stock figures are
    scoped to ``hospital_id`` when given.
    """
    stmt = select(InventoryItem)
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(
            or_(
                InventoryItem.item_code.ilike(like),
                InventoryItem.name_en.ilike(like),
                InventoryItem.name_hi.ilike(like),
            )
        )
    if category:
        stmt = stmt.where(InventoryItem.category == category)
    if status:
        stmt = stmt.where(InventoryItem.status == status)
    stmt = stmt.order_by(InventoryItem.name_en)

    items = (await db.execute(stmt)).scalars().all()
    rollup = await _on_hand_by_item(db, hospital_id)

    rows: list[ItemRow] = []
    for item in items:
        on_hand, available, value = rollup.get(item.id, (0, 0, 0))
        row = ItemRow.model_validate(item)
        row.total_on_hand = on_hand
        row.total_available = available
        row.stock_value_paise = value
        row.stock_status = _stock_status(on_hand, item.reorder_point)
        if stock_status and row.stock_status != stock_status:
            continue
        rows.append(row)
    return rows


async def get_item(db: AsyncSession, item_id: UUID, hospital_id: Optional[UUID] = None) -> ItemRow:
    """Return a single enriched item row. Raises ``LookupError`` if missing."""
    item = await db.get(InventoryItem, item_id)
    if item is None:
        raise LookupError("Item not found")
    rollup = await _on_hand_by_item(db, hospital_id)
    on_hand, available, value = rollup.get(item.id, (0, 0, 0))
    row = ItemRow.model_validate(item)
    row.total_on_hand = on_hand
    row.total_available = available
    row.stock_value_paise = value
    row.stock_status = _stock_status(on_hand, item.reorder_point)
    return row


# ── Stores ────────────────────────────────────────────────────────────────────


async def create_store(db: AsyncSession, body: StoreCreate) -> Store:
    """Create a store. Raises ``ValueError`` on duplicate (hospital, code)."""
    dup = await db.scalar(
        select(Store).where(
            and_(Store.hospital_id == body.hospital_id, Store.code == body.code)
        )
    )
    if dup is not None:
        raise ValueError(f"Store code '{body.code}' already exists for this hospital")
    if body.parent_store_id is not None:
        parent = await db.get(Store, body.parent_store_id)
        if parent is None:
            raise LookupError("Parent store not found")
    store = Store(**body.model_dump())
    db.add(store)
    await db.commit()
    await db.refresh(store)
    return store


async def list_stores(
    db: AsyncSession, hospital_id: Optional[UUID] = None
) -> list[StoreRow]:
    """List stores, optionally scoped to one hospital."""
    stmt = select(Store)
    if hospital_id is not None:
        stmt = stmt.where(Store.hospital_id == hospital_id)
    stmt = stmt.order_by(Store.store_type, Store.name_en)
    stores = (await db.execute(stmt)).scalars().all()
    return [StoreRow.model_validate(s) for s in stores]


# ── Batches (stock detail) ────────────────────────────────────────────────────


async def list_batches(
    db: AsyncSession,
    *,
    hospital_id: Optional[UUID] = None,
    item_id: Optional[UUID] = None,
    store_id: Optional[UUID] = None,
    status: Optional[str] = None,
    near_expiry: bool = False,
) -> list[BatchRow]:
    """List supply batches joined with item + store labels.

    ``near_expiry`` restricts to active batches expiring within
    :data:`NEAR_EXPIRY_DAYS`. Results are FEFO-ordered (earliest expiry
    first) so the picking-relevant rows surface at the top.
    """
    today = date.today()
    stmt = (
        select(SupplyBatch, InventoryItem, Store)
        .join(InventoryItem, InventoryItem.id == SupplyBatch.item_id)
        .join(Store, Store.id == SupplyBatch.store_id)
    )
    if hospital_id is not None:
        stmt = stmt.where(Store.hospital_id == hospital_id)
    if item_id is not None:
        stmt = stmt.where(SupplyBatch.item_id == item_id)
    if store_id is not None:
        stmt = stmt.where(SupplyBatch.store_id == store_id)
    if status:
        stmt = stmt.where(SupplyBatch.status == status)
    if near_expiry:
        horizon = today + timedelta(days=NEAR_EXPIRY_DAYS)
        stmt = stmt.where(
            and_(
                SupplyBatch.status == SupplyBatchStatus.active,
                SupplyBatch.expiry_date.is_not(None),
                SupplyBatch.expiry_date >= today,
                SupplyBatch.expiry_date <= horizon,
            )
        )
    # FEFO: NULL expiry (durables) sort last via the secondary key.
    stmt = stmt.order_by(SupplyBatch.expiry_date.is_(None), SupplyBatch.expiry_date)

    rows: list[BatchRow] = []
    for batch, item, store in (await db.execute(stmt)).all():
        row = BatchRow.model_validate(batch)
        row.item_code = item.item_code
        row.item_name_en = item.name_en
        row.store_name_en = store.name_en
        row.days_to_expiry = (
            (batch.expiry_date - today).days if batch.expiry_date else None
        )
        rows.append(row)
    return rows


# ── Dashboard + alerts ──────────────────────────────────────────────────────


async def dashboard_summary(
    db: AsyncSession, hospital_id: Optional[UUID] = None
) -> DashboardSummary:
    """Compute the top-strip KPI roll-up for the dashboard."""
    today = date.today()
    horizon = today + timedelta(days=NEAR_EXPIRY_DAYS)

    total_items = await db.scalar(select(func.count(InventoryItem.id))) or 0
    active_items = (
        await db.scalar(
            select(func.count(InventoryItem.id)).where(
                InventoryItem.status == ItemStatus.active
            )
        )
        or 0
    )
    store_count_stmt = select(func.count(Store.id))
    if hospital_id is not None:
        store_count_stmt = store_count_stmt.where(Store.hospital_id == hospital_id)
    store_count = await db.scalar(store_count_stmt) or 0

    rollup = await _on_hand_by_item(db, hospital_id)
    total_value = sum(v[2] for v in rollup.values())

    # Low / out-of-stock counts measured against each item's reorder point.
    items = (
        await db.execute(
            select(InventoryItem.id, InventoryItem.reorder_point).where(
                InventoryItem.status == ItemStatus.active
            )
        )
    ).all()
    low_count = 0
    out_count = 0
    for item_id, reorder_point in items:
        on_hand = rollup.get(item_id, (0, 0, 0))[0]
        state = _stock_status(on_hand, reorder_point)
        if state == "out":
            out_count += 1
        elif state == "low":
            low_count += 1

    def _batch_count(*conditions) -> int:
        stmt = select(func.count(SupplyBatch.id))
        if hospital_id is not None:
            stmt = stmt.join(Store, Store.id == SupplyBatch.store_id).where(
                Store.hospital_id == hospital_id
            )
        for cond in conditions:
            stmt = stmt.where(cond)
        return stmt

    near_expiry_count = (
        await db.scalar(
            _batch_count(
                SupplyBatch.status == SupplyBatchStatus.active,
                SupplyBatch.quantity_available > 0,
                SupplyBatch.expiry_date.is_not(None),
                SupplyBatch.expiry_date >= today,
                SupplyBatch.expiry_date <= horizon,
            )
        )
        or 0
    )
    expired_count = (
        await db.scalar(
            _batch_count(
                SupplyBatch.status != SupplyBatchStatus.consumed,
                SupplyBatch.quantity_available > 0,
                SupplyBatch.expiry_date.is_not(None),
                SupplyBatch.expiry_date < today,
            )
        )
        or 0
    )
    quarantined_count = (
        await db.scalar(
            _batch_count(SupplyBatch.status == SupplyBatchStatus.quarantined)
        )
        or 0
    )

    return DashboardSummary(
        total_items=int(total_items),
        active_items=int(active_items),
        total_stock_value_paise=int(total_value),
        low_stock_count=low_count,
        out_of_stock_count=out_count,
        near_expiry_count=int(near_expiry_count),
        expired_count=int(expired_count),
        quarantined_count=int(quarantined_count),
        store_count=int(store_count),
    )


async def get_alerts(
    db: AsyncSession, hospital_id: Optional[UUID] = None
) -> AlertsResponse:
    """Build the dashboard's grouped at-risk lists.

    Combines stock-level alerts (low / out, from the item roll-up) with
    batch-level expiry alerts (near-expiry / expired). This is the
    "at-risk zone" the UX research flagged as the dashboard's lead block.
    """
    today = date.today()
    horizon = today + timedelta(days=NEAR_EXPIRY_DAYS)
    rollup = await _on_hand_by_item(db, hospital_id)

    items = (
        (await db.execute(select(InventoryItem).where(InventoryItem.status == ItemStatus.active)))
        .scalars()
        .all()
    )
    item_by_id = {i.id: i for i in items}

    low_stock: list[AlertItem] = []
    out_of_stock: list[AlertItem] = []
    for item in items:
        on_hand = rollup.get(item.id, (0, 0, 0))[0]
        state = _stock_status(on_hand, item.reorder_point)
        if state == "ok":
            continue
        alert = AlertItem(
            item_id=item.id,
            item_code=item.item_code,
            item_name_en=item.name_en,
            category=item.category,
            alert_type="out_of_stock" if state == "out" else "low_stock",
            on_hand=on_hand,
            reorder_point=item.reorder_point,
        )
        (out_of_stock if state == "out" else low_stock).append(alert)

    # Batch-level expiry alerts.
    batch_stmt = (
        select(SupplyBatch, Store)
        .join(Store, Store.id == SupplyBatch.store_id)
        .where(
            and_(
                SupplyBatch.quantity_available > 0,
                SupplyBatch.status != SupplyBatchStatus.consumed,
                SupplyBatch.expiry_date.is_not(None),
                SupplyBatch.expiry_date <= horizon,
            )
        )
        .order_by(SupplyBatch.expiry_date)
    )
    if hospital_id is not None:
        batch_stmt = batch_stmt.where(Store.hospital_id == hospital_id)

    near_expiry: list[AlertItem] = []
    expired: list[AlertItem] = []
    for batch, store in (await db.execute(batch_stmt)).all():
        item = item_by_id.get(batch.item_id) or await db.get(InventoryItem, batch.item_id)
        if item is None:
            continue
        days = (batch.expiry_date - today).days
        alert = AlertItem(
            item_id=item.id,
            item_code=item.item_code,
            item_name_en=item.name_en,
            category=item.category,
            alert_type="expired" if days < 0 else "near_expiry",
            on_hand=batch.quantity_available,
            reorder_point=item.reorder_point,
            batch_number=batch.batch_number,
            store_name_en=store.name_en,
            expiry_date=batch.expiry_date,
            days_to_expiry=days,
        )
        (expired if days < 0 else near_expiry).append(alert)

    return AlertsResponse(
        low_stock=low_stock,
        out_of_stock=out_of_stock,
        near_expiry=near_expiry,
        expired=expired,
    )
