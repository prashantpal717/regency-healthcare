"""Inventory portal Phase 5 — compliance & safety.

Vendor-agnostic per ``services/CLAUDE.md``: domain errors only, no FastAPI.

Four capabilities:

* **Multi-tier expiry report** — active batches bucketed by horizon
  (expired / ≤7 / ≤30 / ≤90 days), the tiered alert model from the research.
* **Recall management** — raising a recall flips every matching batch to
  ``recalled`` across stores; the trace answers "where did batch X go?" from
  current locations + GRN inbound provenance.
* **Cold-chain excursion register** — a breach quarantines the affected
  batch (irreversible potency loss) until a QA release/discard.
* **Controlled-substance register** — a read-only ledger of inbound/outbound
  movements for ``is_controlled`` items (Schedule H1/X / NDPS oversight).
"""

from __future__ import annotations

import uuid
from datetime import date, datetime, timedelta, timezone
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.inventory_portal import (
    ColdChainBreach,
    ColdChainExcursion,
    ExcursionStatus,
    GoodsReceipt,
    GoodsReceiptLine,
    InventoryItem,
    ItemStatus,
    RecallClass,
    RecallNotice,
    RecallStatus,
    Store,
    SupplyBatch,
    SupplyBatchStatus,
    Vendor,
    VendorReturn,
    VendorReturnLine,
)
from app.schemas.inventory_portal import (
    ControlledMovement,
    ControlledRegisterItem,
    ExcursionCreate,
    ExcursionResolve,
    ExcursionRow,
    ExpiryBatchRow,
    ExpiryReport,
    RecallCreate,
    RecallRow,
    RecallTrace,
    RecallTraceLocation,
    RecallTraceReceipt,
)
from app.services.inventory_portal_service import _on_hand_by_item


def _audit(db, *, user_id, action, resource_type, resource_id, metadata=None) -> None:
    db.add(AuditLog(id=uuid.uuid4(), user_id=user_id, action=action,
                    resource_type=resource_type, resource_id=resource_id, metadata_=metadata or {}))


# ── Multi-tier expiry report ──────────────────────────────────────────────────


async def get_expiry_report(db: AsyncSession, hospital_id: Optional[UUID] = None) -> ExpiryReport:
    """Bucket active, on-hand, dated batches into expired / ≤7 / ≤30 / ≤90."""
    today = date.today()
    horizon = today + timedelta(days=90)
    stmt = (
        select(SupplyBatch, InventoryItem, Store)
        .join(InventoryItem, InventoryItem.id == SupplyBatch.item_id)
        .join(Store, Store.id == SupplyBatch.store_id)
        .where(
            SupplyBatch.status == SupplyBatchStatus.active,
            SupplyBatch.quantity_available > 0,
            SupplyBatch.expiry_date.is_not(None),
            SupplyBatch.expiry_date <= horizon,
        )
        .order_by(SupplyBatch.expiry_date)
    )
    if hospital_id is not None:
        stmt = stmt.where(Store.hospital_id == hospital_id)

    expired: list[ExpiryBatchRow] = []
    within_7: list[ExpiryBatchRow] = []
    within_30: list[ExpiryBatchRow] = []
    within_90: list[ExpiryBatchRow] = []
    for batch, item, store in (await db.execute(stmt)).all():
        days = (batch.expiry_date - today).days
        row = ExpiryBatchRow(
            batch_id=batch.id, item_id=item.id, item_code=item.item_code, item_name_en=item.name_en,
            store_id=store.id, store_name_en=store.name_en, batch_number=batch.batch_number,
            expiry_date=batch.expiry_date, quantity_available=batch.quantity_available,
            days_to_expiry=days, is_cold_chain=item.is_cold_chain, is_controlled=item.is_controlled,
        )
        if days < 0:
            expired.append(row)
        elif days <= 7:
            within_7.append(row)
        elif days <= 30:
            within_30.append(row)
        else:
            within_90.append(row)

    return ExpiryReport(
        expired=expired, within_7=within_7, within_30=within_30, within_90=within_90,
        expired_count=len(expired), within_7_count=len(within_7),
        within_30_count=len(within_30), within_90_count=len(within_90),
    )


# ── Recall management ─────────────────────────────────────────────────────────


async def _next_recall_number(db: AsyncSession) -> str:
    year = date.today().year
    prefix = f"RCL-{year}-"
    n = await db.scalar(select(func.count(RecallNotice.id)).where(RecallNotice.recall_number.like(f"{prefix}%"))) or 0
    return f"{prefix}{n + 1:06d}"


async def create_recall(db: AsyncSession, body: RecallCreate, user_id: Optional[UUID]) -> RecallRow:
    """Raise a recall → quarantine every matching batch to ``recalled``."""
    try:
        rclass = RecallClass(body.recall_class)
    except ValueError as exc:
        raise ValueError(f"Invalid recall class '{body.recall_class}'") from exc

    stmt = select(SupplyBatch).join(Store, Store.id == SupplyBatch.store_id).where(
        SupplyBatch.batch_number == body.batch_number,
        SupplyBatch.status.in_([SupplyBatchStatus.active, SupplyBatchStatus.quarantined]),
    )
    if body.item_id is not None:
        stmt = stmt.where(SupplyBatch.item_id == body.item_id)
    if body.hospital_id is not None:
        stmt = stmt.where(Store.hospital_id == body.hospital_id)
    batches = (await db.execute(stmt)).scalars().all()

    affected_qty = 0
    for b in batches:
        affected_qty += b.quantity_available
        b.status = SupplyBatchStatus.recalled

    recall = RecallNotice(
        recall_number=await _next_recall_number(db),
        hospital_id=body.hospital_id, item_id=body.item_id, batch_number=body.batch_number,
        recall_class=rclass, status=RecallStatus.open, reason=body.reason, notes=body.notes,
        affected_batch_count=len(batches), affected_quantity=affected_qty, initiated_by=user_id,
    )
    db.add(recall)
    await db.flush()
    _audit(db, user_id=user_id, action="raise_recall", resource_type="inventory_recall_notice",
           resource_id=recall.id, metadata={"recall_number": recall.recall_number, "batch_number": body.batch_number,
                                            "affected_batches": len(batches), "affected_quantity": affected_qty})
    await db.commit()
    await db.refresh(recall)
    return RecallRow.model_validate(recall)


async def recall_trace(
    db: AsyncSession, *, batch_number: str, item_id: Optional[UUID] = None, hospital_id: Optional[UUID] = None
) -> RecallTrace:
    """Trace a batch: current locations + GRN inbound provenance + recalls."""
    loc_stmt = (
        select(SupplyBatch, InventoryItem, Store)
        .join(InventoryItem, InventoryItem.id == SupplyBatch.item_id)
        .join(Store, Store.id == SupplyBatch.store_id)
        .where(SupplyBatch.batch_number == batch_number)
    )
    if item_id is not None:
        loc_stmt = loc_stmt.where(SupplyBatch.item_id == item_id)
    if hospital_id is not None:
        loc_stmt = loc_stmt.where(Store.hospital_id == hospital_id)

    locations: list[RecallTraceLocation] = []
    total = 0
    for batch, item, store in (await db.execute(loc_stmt)).all():
        total += batch.quantity_available
        locations.append(RecallTraceLocation(
            batch_id=batch.id, item_id=item.id, item_code=item.item_code, item_name_en=item.name_en,
            store_id=store.id, store_name_en=store.name_en, hospital_id=store.hospital_id,
            quantity_available=batch.quantity_available, status=batch.status.value,
        ))

    rcpt_stmt = (
        select(GoodsReceiptLine, GoodsReceipt, Store, Vendor)
        .join(GoodsReceipt, GoodsReceipt.id == GoodsReceiptLine.grn_id)
        .join(Store, Store.id == GoodsReceipt.store_id)
        .outerjoin(Vendor, Vendor.id == GoodsReceipt.vendor_id)
        .where(GoodsReceiptLine.batch_number == batch_number)
        .order_by(GoodsReceipt.received_at)
    )
    if item_id is not None:
        rcpt_stmt = rcpt_stmt.where(GoodsReceiptLine.item_id == item_id)
    if hospital_id is not None:
        rcpt_stmt = rcpt_stmt.where(GoodsReceipt.hospital_id == hospital_id)

    receipts: list[RecallTraceReceipt] = []
    for line, grn, store, vendor in (await db.execute(rcpt_stmt)).all():
        receipts.append(RecallTraceReceipt(
            grn_number=grn.grn_number, store_name_en=store.name_en,
            vendor_name=vendor.name_en if vendor else None,
            quantity=line.quantity, received_at=grn.received_at,
        ))

    rec_stmt = select(RecallNotice).where(RecallNotice.batch_number == batch_number).order_by(RecallNotice.created_at.desc())
    if item_id is not None:
        rec_stmt = rec_stmt.where(RecallNotice.item_id == item_id)
    recalls = [RecallRow.model_validate(r) for r in (await db.execute(rec_stmt)).scalars().all()]

    return RecallTrace(batch_number=batch_number, item_id=item_id, locations=locations,
                       receipts=receipts, total_on_hand=total, recalls=recalls)


async def list_recalls(db: AsyncSession, hospital_id: Optional[UUID] = None) -> list[RecallRow]:
    stmt = select(RecallNotice).order_by(RecallNotice.created_at.desc())
    if hospital_id is not None:
        stmt = stmt.where(RecallNotice.hospital_id == hospital_id)
    return [RecallRow.model_validate(r) for r in (await db.execute(stmt)).scalars().all()]


async def close_recall(db: AsyncSession, recall_id: UUID, user_id: Optional[UUID]) -> RecallRow:
    recall = await db.get(RecallNotice, recall_id)
    if recall is None:
        raise LookupError("Recall not found")
    if recall.status == RecallStatus.closed:
        raise ValueError("Recall already closed")
    recall.status = RecallStatus.closed
    recall.closed_at = datetime.now(timezone.utc)
    _audit(db, user_id=user_id, action="close_recall", resource_type="inventory_recall_notice",
           resource_id=recall.id, metadata={"recall_number": recall.recall_number})
    await db.commit()
    await db.refresh(recall)
    return RecallRow.model_validate(recall)


# ── Cold-chain excursion register ─────────────────────────────────────────────


async def record_excursion(db: AsyncSession, body: ExcursionCreate, user_id: Optional[UUID]) -> ExcursionRow:
    """Log a temperature excursion; quarantine the affected batch."""
    store = await db.get(Store, body.store_id)
    if store is None:
        raise LookupError("Store not found")
    if store.hospital_id != body.hospital_id:
        raise ValueError("Store does not belong to the given hospital")
    try:
        breach = ColdChainBreach(body.breach_type)
    except ValueError as exc:
        raise ValueError(f"Invalid breach type '{body.breach_type}'") from exc

    exc = ColdChainExcursion(
        hospital_id=body.hospital_id, store_id=body.store_id, item_id=body.item_id, batch_id=body.batch_id,
        temperature_c=body.temperature_c, breach_type=breach, duration_minutes=body.duration_minutes,
        status=ExcursionStatus.open, recorded_by=user_id, notes=body.notes,
    )
    db.add(exc)
    # Quarantine the exposed batch — potency loss is irreversible.
    if body.batch_id is not None:
        batch = await db.get(SupplyBatch, body.batch_id)
        if batch is None:
            raise LookupError("Batch not found")
        if batch.status == SupplyBatchStatus.active:
            batch.status = SupplyBatchStatus.quarantined
    await db.flush()
    _audit(db, user_id=user_id, action="cold_chain_excursion", resource_type="inventory_cold_chain_excursion",
           resource_id=exc.id, metadata={"store_id": str(body.store_id), "temperature_c": body.temperature_c,
                                         "breach_type": breach.value, "batch_id": str(body.batch_id) if body.batch_id else None})
    await db.commit()
    return await _excursion_row(db, exc)


async def resolve_excursion(db: AsyncSession, exc_id: UUID, body: ExcursionResolve, user_id: Optional[UUID]) -> ExcursionRow:
    """Release the quarantined batch back to stock, or discard it."""
    exc = await db.get(ColdChainExcursion, exc_id)
    if exc is None:
        raise LookupError("Excursion not found")
    if exc.status != ExcursionStatus.open:
        raise ValueError("Excursion already resolved")
    batch = await db.get(SupplyBatch, exc.batch_id) if exc.batch_id else None
    if body.action == "release":
        exc.status = ExcursionStatus.released
        if batch is not None and batch.status == SupplyBatchStatus.quarantined:
            batch.status = SupplyBatchStatus.active
    elif body.action == "discard":
        exc.status = ExcursionStatus.discarded
        if batch is not None:
            batch.quantity_available = 0
            batch.status = SupplyBatchStatus.consumed
    else:
        raise ValueError(f"Unknown action '{body.action}'")
    if body.notes:
        exc.notes = body.notes
    _audit(db, user_id=user_id, action="resolve_excursion", resource_type="inventory_cold_chain_excursion",
           resource_id=exc.id, metadata={"action": body.action})
    await db.commit()
    return await _excursion_row(db, exc)


async def list_excursions(
    db: AsyncSession, *, hospital_id: Optional[UUID] = None, store_id: Optional[UUID] = None
) -> list[ExcursionRow]:
    stmt = select(ColdChainExcursion).order_by(ColdChainExcursion.recorded_at.desc())
    if hospital_id is not None:
        stmt = stmt.where(ColdChainExcursion.hospital_id == hospital_id)
    if store_id is not None:
        stmt = stmt.where(ColdChainExcursion.store_id == store_id)
    return [await _excursion_row(db, e) for e in (await db.execute(stmt)).scalars().all()]


async def _excursion_row(db: AsyncSession, exc: ColdChainExcursion) -> ExcursionRow:
    store = await db.get(Store, exc.store_id)
    item = await db.get(InventoryItem, exc.item_id) if exc.item_id else None
    batch = await db.get(SupplyBatch, exc.batch_id) if exc.batch_id else None
    row = ExcursionRow.model_validate(exc)
    row.store_name_en = store.name_en if store else ""
    row.item_name_en = item.name_en if item else None
    row.batch_number = batch.batch_number if batch else None
    return row


# ── Controlled-substance register ─────────────────────────────────────────────


async def controlled_register(db: AsyncSession, hospital_id: Optional[UUID] = None) -> list[ControlledRegisterItem]:
    """Controlled items with current on-hand + recent in/out movements."""
    rollup = await _on_hand_by_item(db, hospital_id)
    items = (
        (await db.execute(
            select(InventoryItem).where(InventoryItem.is_controlled.is_(True), InventoryItem.status == ItemStatus.active)
            .order_by(InventoryItem.name_en)
        )).scalars().all()
    )

    out: list[ControlledRegisterItem] = []
    for item in items:
        on_hand, _avail, _val = rollup.get(item.id, (0, 0, 0))
        batch_count = await db.scalar(
            select(func.count(SupplyBatch.id)).where(
                SupplyBatch.item_id == item.id, SupplyBatch.status == SupplyBatchStatus.active
            )
        ) or 0

        movements: list[ControlledMovement] = []
        # Inbound — goods receipts.
        in_stmt = (
            select(GoodsReceiptLine, GoodsReceipt, Store)
            .join(GoodsReceipt, GoodsReceipt.id == GoodsReceiptLine.grn_id)
            .join(Store, Store.id == GoodsReceipt.store_id)
            .where(GoodsReceiptLine.item_id == item.id)
        )
        if hospital_id is not None:
            in_stmt = in_stmt.where(GoodsReceipt.hospital_id == hospital_id)
        for line, grn, store in (await db.execute(in_stmt)).all():
            movements.append(ControlledMovement(when=grn.received_at, kind="receipt", document=grn.grn_number,
                                                store_name_en=store.name_en, batch_number=line.batch_number, quantity=line.quantity))
        # Outbound — vendor returns.
        out_stmt = (
            select(VendorReturnLine, VendorReturn, Store)
            .join(VendorReturn, VendorReturn.id == VendorReturnLine.return_id)
            .join(Store, Store.id == VendorReturn.store_id)
            .where(VendorReturnLine.item_id == item.id)
        )
        if hospital_id is not None:
            out_stmt = out_stmt.where(VendorReturn.hospital_id == hospital_id)
        for line, ret, store in (await db.execute(out_stmt)).all():
            movements.append(ControlledMovement(when=ret.created_at, kind="return", document=ret.return_number,
                                                store_name_en=store.name_en, batch_number="—", quantity=-line.quantity))

        movements.sort(key=lambda m: m.when, reverse=True)
        out.append(ControlledRegisterItem(item_id=item.id, item_code=item.item_code, item_name_en=item.name_en,
                                          on_hand=on_hand, batch_count=int(batch_count), movements=movements[:25]))
    return out
