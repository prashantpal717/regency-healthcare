"""Inventory portal Phase 3 — indents, inter-store transfers, cycle counts.

Vendor-agnostic per ``services/CLAUDE.md``: domain errors only, no FastAPI.

Two workflows share one FEFO transfer engine:

* **Indents** — a requesting store asks a source store for items
  (pending → approved → issued). Issuing runs :func:`_transfer_stock_fefo`,
  which moves stock earliest-expiry-first from source to destination while
  **preserving batch identity across stores** (so recall tracing in Phase 5
  can follow a batch wherever it travelled).
* **Cycle counts** — snapshot a store's active batches, capture physical
  counts, then write the variances back to stock on completion.

Both write append-only ``audit_logs`` rows; separation of duties on indents
(approver ≠ raiser) is enforced here.
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timezone
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.inventory_portal import (
    Indent,
    IndentLine,
    IndentPriority,
    IndentStatus,
    InventoryItem,
    StockCount,
    StockCountLine,
    StockCountStatus,
    Store,
    SupplyBatch,
    SupplyBatchStatus,
)
from app.schemas.inventory_portal import (
    IndentApprove,
    IndentCreate,
    IndentDetail,
    IndentLineRow,
    IndentRow,
    StockCountCreate,
    StockCountDetail,
    StockCountLineRow,
    StockCountLineUpdate,
    StockCountRow,
)


def _audit(
    db: AsyncSession,
    *,
    user_id: Optional[UUID],
    action: str,
    resource_type: str,
    resource_id: UUID,
    metadata: Optional[dict[str, Any]] = None,
) -> None:
    """Append-only audit row. Caller commits the same txn (UUIDs only)."""
    db.add(
        AuditLog(
            id=uuid.uuid4(),
            user_id=user_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            metadata_=metadata or {},
        )
    )


async def _validate_store(db: AsyncSession, store_id: UUID, hospital_id: UUID) -> Store:
    store = await db.get(Store, store_id)
    if store is None:
        raise LookupError("Store not found")
    if store.hospital_id != hospital_id:
        raise ValueError("Store does not belong to the given hospital")
    return store


async def _next_number(db: AsyncSession, model, column, prefix_kind: str) -> str:
    """Generate ``INV-<kind>-<year>-<6-digit-seq>`` for indents / counts."""
    year = date.today().year
    prefix = f"INV-{prefix_kind}-{year}-"
    count = (
        await db.scalar(select(func.count(model.id)).where(column.like(f"{prefix}%"))) or 0
    )
    return f"{prefix}{count + 1:06d}"


# ── FEFO transfer engine ──────────────────────────────────────────────────────


async def _transfer_stock_fefo(
    db: AsyncSession,
    *,
    item_id: UUID,
    source_store_id: UUID,
    dest_store_id: UUID,
    quantity: int,
) -> int:
    """Move up to ``quantity`` of an item from source → dest, FEFO.

    Decrements source batches earliest-expiry-first (NULL expiry last) and
    upserts the matching batch (same ``batch_number``) in the destination,
    preserving expiry / cost / vendor. Returns the quantity actually moved
    (may be < requested if the source is short — partial issue).
    """
    if quantity <= 0:
        return 0
    source_batches = (
        (
            await db.execute(
                select(SupplyBatch)
                .where(
                    SupplyBatch.item_id == item_id,
                    SupplyBatch.store_id == source_store_id,
                    SupplyBatch.status == SupplyBatchStatus.active,
                    SupplyBatch.quantity_available > 0,
                )
                .order_by(SupplyBatch.expiry_date.is_(None), SupplyBatch.expiry_date)
            )
        )
        .scalars()
        .all()
    )

    remaining = quantity
    moved = 0
    for src in source_batches:
        if remaining <= 0:
            break
        take = min(src.quantity_available, remaining)
        if take <= 0:
            continue
        src.quantity_available -= take
        if src.quantity_available == 0:
            src.status = SupplyBatchStatus.consumed

        dest = await db.scalar(
            select(SupplyBatch).where(
                SupplyBatch.item_id == item_id,
                SupplyBatch.store_id == dest_store_id,
                SupplyBatch.batch_number == src.batch_number,
            )
        )
        if dest is None:
            dest = SupplyBatch(
                item_id=item_id,
                store_id=dest_store_id,
                batch_number=src.batch_number,
                mfg_date=src.mfg_date,
                expiry_date=src.expiry_date,
                quantity_available=take,
                cost_price_paise=src.cost_price_paise,
                mrp_paise=src.mrp_paise,
                status=SupplyBatchStatus.active,
                vendor_name=src.vendor_name,
            )
            db.add(dest)
            await db.flush()
        else:
            dest.quantity_available += take
            if dest.status != SupplyBatchStatus.active:
                dest.status = SupplyBatchStatus.active

        moved += take
        remaining -= take
    return moved


# ── Indents ───────────────────────────────────────────────────────────────────


async def create_indent(db: AsyncSession, body: IndentCreate, user_id: Optional[UUID]) -> IndentDetail:
    """Raise a requisition (status ``pending``)."""
    if body.requesting_store_id == body.source_store_id:
        raise ValueError("Requesting and source stores must differ")
    await _validate_store(db, body.requesting_store_id, body.hospital_id)
    await _validate_store(db, body.source_store_id, body.hospital_id)
    for line in body.lines:
        if await db.get(InventoryItem, line.item_id) is None:
            raise LookupError(f"Item {line.item_id} not found")

    try:
        priority = IndentPriority(body.priority)
    except ValueError as exc:
        raise ValueError(f"Invalid priority '{body.priority}'") from exc

    indent = Indent(
        indent_number=await _next_number(db, Indent, Indent.indent_number, "IND"),
        hospital_id=body.hospital_id,
        requesting_store_id=body.requesting_store_id,
        source_store_id=body.source_store_id,
        priority=priority,
        notes=body.notes,
        raised_by=user_id,
        status=IndentStatus.pending,
    )
    db.add(indent)
    await db.flush()
    for line in body.lines:
        db.add(IndentLine(indent_id=indent.id, item_id=line.item_id, quantity_requested=line.quantity_requested))

    _audit(db, user_id=user_id, action="raise_indent", resource_type="inventory_indent",
           resource_id=indent.id, metadata={"indent_number": indent.indent_number, "lines": len(body.lines)})
    await db.commit()
    return await get_indent(db, indent.id)


async def approve_indent(db: AsyncSession, indent_id: UUID, body: IndentApprove, user_id: Optional[UUID]) -> IndentDetail:
    """Approve a pending indent. Separation of duties: approver ≠ raiser."""
    indent = await db.get(Indent, indent_id)
    if indent is None:
        raise LookupError("Indent not found")
    if indent.status != IndentStatus.pending:
        raise ValueError(f"Indent is {indent.status.value}, cannot approve")
    if user_id is not None and indent.raised_by is not None and user_id == indent.raised_by:
        raise PermissionError("Approver must differ from the raiser (separation of duties)")

    approved_map = {a.line_id: a.quantity_approved for a in body.lines}
    lines = (await db.execute(select(IndentLine).where(IndentLine.indent_id == indent_id))).scalars().all()
    for line in lines:
        # Default to the requested quantity when the approver didn't specify.
        line.quantity_approved = approved_map.get(line.id, line.quantity_requested)

    indent.status = IndentStatus.approved
    indent.approved_by = user_id
    indent.approved_at = datetime.now(timezone.utc)
    _audit(db, user_id=user_id, action="approve_indent", resource_type="inventory_indent",
           resource_id=indent.id, metadata={"indent_number": indent.indent_number})
    await db.commit()
    return await get_indent(db, indent_id)


async def issue_indent(db: AsyncSession, indent_id: UUID, user_id: Optional[UUID]) -> IndentDetail:
    """Issue an approved indent — FEFO-transfer source → requesting store."""
    indent = await db.get(Indent, indent_id)
    if indent is None:
        raise LookupError("Indent not found")
    if indent.status != IndentStatus.approved:
        raise ValueError(f"Indent is {indent.status.value}, cannot issue")

    lines = (await db.execute(select(IndentLine).where(IndentLine.indent_id == indent_id))).scalars().all()
    total_issued = 0
    for line in lines:
        want = line.quantity_approved if line.quantity_approved is not None else line.quantity_requested
        moved = await _transfer_stock_fefo(
            db,
            item_id=line.item_id,
            source_store_id=indent.source_store_id,
            dest_store_id=indent.requesting_store_id,
            quantity=want,
        )
        line.quantity_issued = moved
        total_issued += moved

    indent.status = IndentStatus.issued
    indent.issued_by = user_id
    indent.issued_at = datetime.now(timezone.utc)
    _audit(db, user_id=user_id, action="issue_indent", resource_type="inventory_indent",
           resource_id=indent.id, metadata={"indent_number": indent.indent_number, "total_issued": total_issued})
    await db.commit()
    return await get_indent(db, indent_id)


async def set_indent_status(db: AsyncSession, indent_id: UUID, action: str, user_id: Optional[UUID]) -> IndentDetail:
    """Cancel (by requester) or reject (by approver) an open indent."""
    indent = await db.get(Indent, indent_id)
    if indent is None:
        raise LookupError("Indent not found")
    if action == "cancel":
        if indent.status not in (IndentStatus.pending, IndentStatus.approved):
            raise ValueError("Only pending/approved indents can be cancelled")
        indent.status = IndentStatus.cancelled
    elif action == "reject":
        if indent.status not in (IndentStatus.pending, IndentStatus.approved):
            raise ValueError("Only pending/approved indents can be rejected")
        indent.status = IndentStatus.rejected
    else:
        raise ValueError(f"Unknown action '{action}'")
    _audit(db, user_id=user_id, action=f"{action}_indent", resource_type="inventory_indent",
           resource_id=indent.id, metadata={"indent_number": indent.indent_number})
    await db.commit()
    return await get_indent(db, indent_id)


async def list_indents(
    db: AsyncSession, *, hospital_id: Optional[UUID] = None, status: Optional[str] = None
) -> list[IndentRow]:
    """List indents (most recent first) with store labels + line counts."""
    src = Store.__table__.alias("src")
    req = Store.__table__.alias("req")
    stmt = (
        select(Indent, req.c.name_en, src.c.name_en)
        .join(req, req.c.id == Indent.requesting_store_id)
        .join(src, src.c.id == Indent.source_store_id)
    )
    if hospital_id is not None:
        stmt = stmt.where(Indent.hospital_id == hospital_id)
    if status:
        stmt = stmt.where(Indent.status == status)
    stmt = stmt.order_by(Indent.created_at.desc())

    rows: list[IndentRow] = []
    for indent, req_name, src_name in (await db.execute(stmt)).all():
        count = await db.scalar(select(func.count(IndentLine.id)).where(IndentLine.indent_id == indent.id)) or 0
        row = IndentRow.model_validate(indent)
        row.requesting_store_name_en = req_name
        row.source_store_name_en = src_name
        row.line_count = int(count)
        rows.append(row)
    return rows


async def get_indent(db: AsyncSession, indent_id: UUID) -> IndentDetail:
    """Indent header + lines (item labels joined)."""
    indent = await db.get(Indent, indent_id)
    if indent is None:
        raise LookupError("Indent not found")
    req = await db.get(Store, indent.requesting_store_id)
    src = await db.get(Store, indent.source_store_id)

    line_rows: list[IndentLineRow] = []
    res = (
        await db.execute(
            select(IndentLine, InventoryItem)
            .join(InventoryItem, InventoryItem.id == IndentLine.item_id)
            .where(IndentLine.indent_id == indent_id)
            .order_by(IndentLine.created_at)
        )
    ).all()
    for line, item in res:
        lr = IndentLineRow.model_validate(line)
        lr.item_code = item.item_code
        lr.item_name_en = item.name_en
        line_rows.append(lr)

    detail = IndentDetail.model_validate(indent)
    detail.requesting_store_name_en = req.name_en if req else ""
    detail.source_store_name_en = src.name_en if src else ""
    detail.line_count = len(line_rows)
    detail.lines = line_rows
    return detail


# ── Cycle counts ──────────────────────────────────────────────────────────────


async def create_stock_count(db: AsyncSession, body: StockCountCreate, user_id: Optional[UUID]) -> StockCountDetail:
    """Open a cycle count — snapshot every active batch in the store."""
    await _validate_store(db, body.store_id, body.hospital_id)
    count = StockCount(
        count_number=await _next_number(db, StockCount, StockCount.count_number, "CNT"),
        hospital_id=body.hospital_id,
        store_id=body.store_id,
        counted_by=user_id,
        notes=body.notes,
        status=StockCountStatus.in_progress,
    )
    db.add(count)
    await db.flush()

    batches = (
        (
            await db.execute(
                select(SupplyBatch).where(
                    SupplyBatch.store_id == body.store_id,
                    SupplyBatch.status == SupplyBatchStatus.active,
                )
            )
        )
        .scalars()
        .all()
    )
    for b in batches:
        db.add(
            StockCountLine(
                count_id=count.id,
                batch_id=b.id,
                item_id=b.item_id,
                system_qty=b.quantity_available,
            )
        )

    _audit(db, user_id=user_id, action="open_stock_count", resource_type="inventory_stock_count",
           resource_id=count.id, metadata={"count_number": count.count_number, "lines": len(batches)})
    await db.commit()
    return await get_stock_count(db, count.id)


async def update_count_line(
    db: AsyncSession, count_id: UUID, line_id: UUID, body: StockCountLineUpdate
) -> StockCountDetail:
    """Enter the physical count for one line (only while in progress)."""
    count = await db.get(StockCount, count_id)
    if count is None:
        raise LookupError("Stock count not found")
    if count.status != StockCountStatus.in_progress:
        raise ValueError("Stock count is not in progress")
    line = await db.get(StockCountLine, line_id)
    if line is None or line.count_id != count_id:
        raise LookupError("Count line not found")
    line.counted_qty = body.counted_qty
    line.variance = body.counted_qty - line.system_qty
    line.reason_code = body.reason_code
    await db.commit()
    return await get_stock_count(db, count_id)


async def complete_stock_count(db: AsyncSession, count_id: UUID, user_id: Optional[UUID]) -> StockCountDetail:
    """Apply every counted line's variance back to stock; close the count."""
    count = await db.get(StockCount, count_id)
    if count is None:
        raise LookupError("Stock count not found")
    if count.status != StockCountStatus.in_progress:
        raise ValueError("Stock count is not in progress")

    lines = (await db.execute(select(StockCountLine).where(StockCountLine.count_id == count_id))).scalars().all()
    adjusted = 0
    for line in lines:
        if line.counted_qty is None:
            continue
        batch = await db.get(SupplyBatch, line.batch_id)
        if batch is None:
            continue
        old = batch.quantity_available
        batch.quantity_available = line.counted_qty
        if line.counted_qty == 0 and batch.status == SupplyBatchStatus.active:
            batch.status = SupplyBatchStatus.consumed
        line.variance = line.counted_qty - line.system_qty
        line.applied = True
        if old != line.counted_qty:
            adjusted += 1
            _audit(db, user_id=user_id, action="cycle_count_adjust", resource_type="inventory_supply_batch",
                   resource_id=batch.id, metadata={"count_number": count.count_number, "old_qty": old,
                                                   "new_qty": line.counted_qty, "reason_code": line.reason_code})

    count.status = StockCountStatus.completed
    count.completed_at = datetime.now(timezone.utc)
    _audit(db, user_id=user_id, action="complete_stock_count", resource_type="inventory_stock_count",
           resource_id=count.id, metadata={"count_number": count.count_number, "adjusted_lines": adjusted})
    await db.commit()
    return await get_stock_count(db, count_id)


async def list_stock_counts(
    db: AsyncSession, *, hospital_id: Optional[UUID] = None, store_id: Optional[UUID] = None
) -> list[StockCountRow]:
    """List cycle counts (most recent first) with store label + line counts."""
    stmt = select(StockCount, Store).join(Store, Store.id == StockCount.store_id)
    if hospital_id is not None:
        stmt = stmt.where(StockCount.hospital_id == hospital_id)
    if store_id is not None:
        stmt = stmt.where(StockCount.store_id == store_id)
    stmt = stmt.order_by(StockCount.created_at.desc())

    rows: list[StockCountRow] = []
    for count, store in (await db.execute(stmt)).all():
        n = await db.scalar(select(func.count(StockCountLine.id)).where(StockCountLine.count_id == count.id)) or 0
        row = StockCountRow.model_validate(count)
        row.store_name_en = store.name_en
        row.line_count = int(n)
        rows.append(row)
    return rows


async def get_stock_count(db: AsyncSession, count_id: UUID) -> StockCountDetail:
    """Cycle-count header + lines (item + batch labels joined)."""
    count = await db.get(StockCount, count_id)
    if count is None:
        raise LookupError("Stock count not found")
    store = await db.get(Store, count.store_id)

    line_rows: list[StockCountLineRow] = []
    res = (
        await db.execute(
            select(StockCountLine, InventoryItem, SupplyBatch)
            .join(InventoryItem, InventoryItem.id == StockCountLine.item_id)
            .join(SupplyBatch, SupplyBatch.id == StockCountLine.batch_id)
            .where(StockCountLine.count_id == count_id)
            .order_by(InventoryItem.name_en)
        )
    ).all()
    for line, item, batch in res:
        lr = StockCountLineRow.model_validate(line)
        lr.item_code = item.item_code
        lr.item_name_en = item.name_en
        lr.batch_number = batch.batch_number
        lr.expiry_date = batch.expiry_date
        line_rows.append(lr)

    detail = StockCountDetail.model_validate(count)
    detail.store_name_en = store.name_en if store else ""
    detail.line_count = len(line_rows)
    detail.lines = line_rows
    return detail
