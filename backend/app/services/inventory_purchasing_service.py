"""Inventory portal Phase 4 — purchasing: requisitions → POs → returns.

Vendor-agnostic per ``services/CLAUDE.md``: domain errors only, no FastAPI.

Flow: a **requisition** (intent to procure, often seeded from reorder
suggestions) is approved (SoD: approver ≠ raiser) and **converted** into a
**purchase order** to a vendor. The PO is approved → sent; receiving against
it (Phase 2 GRN with ``po_id``) bumps its received quantities and status.
**Vendor returns** (debit notes) decrement stock FEFO and are audited.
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
    InventoryItem,
    ItemStatus,
    PurchaseOrder,
    PurchaseOrderLine,
    PurchaseOrderStatus,
    PurchaseRequisition,
    PurchaseRequisitionLine,
    RequisitionStatus,
    Store,
    SupplyBatch,
    SupplyBatchStatus,
    Vendor,
    VendorReturn,
    VendorReturnLine,
    VendorReturnReason,
)
from app.schemas.inventory_portal import (
    PurchaseOrderCreate,
    PurchaseOrderDetail,
    PurchaseOrderLineRow,
    PurchaseOrderRow,
    ReorderSuggestion,
    RequisitionConvert,
    RequisitionCreate,
    RequisitionDetail,
    RequisitionLineRow,
    RequisitionRow,
    VendorReturnCreate,
    VendorReturnDetail,
    VendorReturnLineRow,
    VendorReturnRow,
)
from app.services.inventory_portal_service import _on_hand_by_item

# PO statuses considered "open" — used to suppress duplicate reorder of an
# item already covered by an in-flight order (the anti-alert-fatigue rule).
_OPEN_PO = (
    PurchaseOrderStatus.draft,
    PurchaseOrderStatus.approved,
    PurchaseOrderStatus.sent,
    PurchaseOrderStatus.partially_received,
)


def _audit(db, *, user_id, action, resource_type, resource_id, metadata=None) -> None:
    db.add(AuditLog(id=uuid.uuid4(), user_id=user_id, action=action,
                    resource_type=resource_type, resource_id=resource_id, metadata_=metadata or {}))


async def _next_doc(db: AsyncSession, model, column, kind: str) -> str:
    year = date.today().year
    prefix = f"{kind}-{year}-"
    n = await db.scalar(select(func.count(model.id)).where(column.like(f"{prefix}%"))) or 0
    return f"{prefix}{n + 1:06d}"


async def _validate_store(db: AsyncSession, store_id: UUID, hospital_id: UUID) -> Store:
    store = await db.get(Store, store_id)
    if store is None:
        raise LookupError("Store not found")
    if store.hospital_id != hospital_id:
        raise ValueError("Store does not belong to the given hospital")
    return store


# ── Reorder suggestions ───────────────────────────────────────────────────────


async def reorder_suggestions(
    db: AsyncSession, hospital_id: Optional[UUID] = None
) -> list[ReorderSuggestion]:
    """Active items at/below reorder point, with a suggested purchase qty.

    ``suggested_qty`` tops up to ``max_stock`` when set, else to twice the
    reorder point. ``has_open_po`` flags items already covered by an in-flight
    PO so the UI can suppress duplicate ordering.
    """
    rollup = await _on_hand_by_item(db, hospital_id)
    items = (
        (await db.execute(select(InventoryItem).where(InventoryItem.status == ItemStatus.active)))
        .scalars().all()
    )

    # Items already on an open PO (optionally scoped to the hospital).
    open_po_stmt = (
        select(PurchaseOrderLine.item_id)
        .join(PurchaseOrder, PurchaseOrder.id == PurchaseOrderLine.po_id)
        .where(PurchaseOrder.status.in_(_OPEN_PO))
    )
    if hospital_id is not None:
        open_po_stmt = open_po_stmt.where(PurchaseOrder.hospital_id == hospital_id)
    open_items = {r[0] for r in (await db.execute(open_po_stmt)).all()}

    out: list[ReorderSuggestion] = []
    for item in items:
        on_hand = rollup.get(item.id, (0, 0, 0))[0]
        if on_hand > item.reorder_point:
            continue
        target = item.max_stock if item.max_stock else max(item.reorder_point * 2, 1)
        suggested = max(target - on_hand, 1)
        out.append(
            ReorderSuggestion(
                item_id=item.id,
                item_code=item.item_code,
                item_name_en=item.name_en,
                on_hand=on_hand,
                reorder_point=item.reorder_point,
                max_stock=item.max_stock,
                suggested_qty=suggested,
                has_open_po=item.id in open_items,
            )
        )
    out.sort(key=lambda s: (s.has_open_po, s.on_hand))
    return out


# ── Purchase orders ───────────────────────────────────────────────────────────


async def _build_po(
    db: AsyncSession,
    *,
    hospital_id: UUID,
    store_id: UUID,
    vendor_id: UUID,
    expected_date: Optional[date],
    notes: Optional[str],
    lines: list[tuple[UUID, int, Optional[int]]],
    user_id: Optional[UUID],
) -> PurchaseOrder:
    """Shared PO builder used by direct create + requisition conversion."""
    await _validate_store(db, store_id, hospital_id)
    if await db.get(Vendor, vendor_id) is None:
        raise LookupError("Vendor not found")

    po = PurchaseOrder(
        po_number=await _next_doc(db, PurchaseOrder, PurchaseOrder.po_number, "PO"),
        hospital_id=hospital_id, store_id=store_id, vendor_id=vendor_id,
        expected_date=expected_date, notes=notes, raised_by=user_id,
        status=PurchaseOrderStatus.draft,
    )
    db.add(po)
    await db.flush()

    total = 0
    for item_id, qty, unit_cost in lines:
        item = await db.get(InventoryItem, item_id)
        if item is None:
            raise LookupError(f"Item {item_id} not found")
        cost = unit_cost if unit_cost is not None else item.default_cost_paise
        db.add(PurchaseOrderLine(po_id=po.id, item_id=item_id, quantity_ordered=qty,
                                 unit_cost_paise=cost))
        total += qty * (cost or 0)
    po.total_value_paise = total
    return po


async def create_po(db: AsyncSession, body: PurchaseOrderCreate, user_id: Optional[UUID]) -> PurchaseOrderDetail:
    """Create a draft purchase order directly."""
    po = await _build_po(
        db, hospital_id=body.hospital_id, store_id=body.store_id, vendor_id=body.vendor_id,
        expected_date=body.expected_date, notes=body.notes,
        lines=[(l.item_id, l.quantity_ordered, l.unit_cost_paise) for l in body.lines],
        user_id=user_id,
    )
    _audit(db, user_id=user_id, action="create_po", resource_type="inventory_purchase_order",
           resource_id=po.id, metadata={"po_number": po.po_number, "total_value_paise": po.total_value_paise})
    await db.commit()
    return await get_po(db, po.id)


async def approve_po(db: AsyncSession, po_id: UUID, user_id: Optional[UUID]) -> PurchaseOrderDetail:
    """Approve a draft PO (SoD: approver ≠ raiser)."""
    po = await db.get(PurchaseOrder, po_id)
    if po is None:
        raise LookupError("Purchase order not found")
    if po.status != PurchaseOrderStatus.draft:
        raise ValueError(f"PO is {po.status.value}, cannot approve")
    if user_id is not None and po.raised_by is not None and user_id == po.raised_by:
        raise PermissionError("Approver must differ from the raiser (separation of duties)")
    po.status = PurchaseOrderStatus.approved
    po.approved_by = user_id
    po.approved_at = datetime.now(timezone.utc)
    _audit(db, user_id=user_id, action="approve_po", resource_type="inventory_purchase_order",
           resource_id=po.id, metadata={"po_number": po.po_number})
    await db.commit()
    return await get_po(db, po_id)


async def send_po(db: AsyncSession, po_id: UUID, user_id: Optional[UUID]) -> PurchaseOrderDetail:
    """Mark an approved PO as sent to the vendor."""
    po = await db.get(PurchaseOrder, po_id)
    if po is None:
        raise LookupError("Purchase order not found")
    if po.status != PurchaseOrderStatus.approved:
        raise ValueError(f"PO is {po.status.value}, cannot send")
    po.status = PurchaseOrderStatus.sent
    po.sent_at = datetime.now(timezone.utc)
    _audit(db, user_id=user_id, action="send_po", resource_type="inventory_purchase_order",
           resource_id=po.id, metadata={"po_number": po.po_number})
    await db.commit()
    return await get_po(db, po_id)


async def cancel_po(db: AsyncSession, po_id: UUID, user_id: Optional[UUID]) -> PurchaseOrderDetail:
    """Cancel a PO that has not been (fully) received."""
    po = await db.get(PurchaseOrder, po_id)
    if po is None:
        raise LookupError("Purchase order not found")
    if po.status in (PurchaseOrderStatus.received, PurchaseOrderStatus.cancelled):
        raise ValueError(f"PO is {po.status.value}, cannot cancel")
    po.status = PurchaseOrderStatus.cancelled
    _audit(db, user_id=user_id, action="cancel_po", resource_type="inventory_purchase_order",
           resource_id=po.id, metadata={"po_number": po.po_number})
    await db.commit()
    return await get_po(db, po_id)


async def list_pos(
    db: AsyncSession, *, hospital_id: Optional[UUID] = None, status: Optional[str] = None,
    vendor_id: Optional[UUID] = None,
) -> list[PurchaseOrderRow]:
    stmt = (
        select(PurchaseOrder, Store.name_en, Vendor.name_en)
        .join(Store, Store.id == PurchaseOrder.store_id)
        .join(Vendor, Vendor.id == PurchaseOrder.vendor_id)
    )
    if hospital_id is not None:
        stmt = stmt.where(PurchaseOrder.hospital_id == hospital_id)
    if status:
        stmt = stmt.where(PurchaseOrder.status == status)
    if vendor_id is not None:
        stmt = stmt.where(PurchaseOrder.vendor_id == vendor_id)
    stmt = stmt.order_by(PurchaseOrder.created_at.desc())

    rows: list[PurchaseOrderRow] = []
    for po, store_name, vendor_name in (await db.execute(stmt)).all():
        n = await db.scalar(select(func.count(PurchaseOrderLine.id)).where(PurchaseOrderLine.po_id == po.id)) or 0
        row = PurchaseOrderRow.model_validate(po)
        row.store_name_en = store_name
        row.vendor_name_en = vendor_name
        row.line_count = int(n)
        rows.append(row)
    return rows


async def get_po(db: AsyncSession, po_id: UUID) -> PurchaseOrderDetail:
    po = await db.get(PurchaseOrder, po_id)
    if po is None:
        raise LookupError("Purchase order not found")
    store = await db.get(Store, po.store_id)
    vendor = await db.get(Vendor, po.vendor_id)
    line_rows: list[PurchaseOrderLineRow] = []
    res = (
        await db.execute(
            select(PurchaseOrderLine, InventoryItem)
            .join(InventoryItem, InventoryItem.id == PurchaseOrderLine.item_id)
            .where(PurchaseOrderLine.po_id == po_id)
            .order_by(InventoryItem.name_en)
        )
    ).all()
    for line, item in res:
        lr = PurchaseOrderLineRow.model_validate(line)
        lr.item_code = item.item_code
        lr.item_name_en = item.name_en
        line_rows.append(lr)
    detail = PurchaseOrderDetail.model_validate(po)
    detail.store_name_en = store.name_en if store else ""
    detail.vendor_name_en = vendor.name_en if vendor else ""
    detail.line_count = len(line_rows)
    detail.lines = line_rows
    return detail


# ── Requisitions ──────────────────────────────────────────────────────────────


async def create_requisition(db: AsyncSession, body: RequisitionCreate, user_id: Optional[UUID]) -> RequisitionDetail:
    await _validate_store(db, body.store_id, body.hospital_id)
    for line in body.lines:
        if await db.get(InventoryItem, line.item_id) is None:
            raise LookupError(f"Item {line.item_id} not found")
    req = PurchaseRequisition(
        requisition_number=await _next_doc(db, PurchaseRequisition, PurchaseRequisition.requisition_number, "REQ"),
        hospital_id=body.hospital_id, store_id=body.store_id, notes=body.notes,
        raised_by=user_id, status=RequisitionStatus.pending,
    )
    db.add(req)
    await db.flush()
    for line in body.lines:
        db.add(PurchaseRequisitionLine(requisition_id=req.id, item_id=line.item_id,
                                       quantity=line.quantity, suggested_vendor_id=line.suggested_vendor_id))
    _audit(db, user_id=user_id, action="raise_requisition", resource_type="inventory_purchase_requisition",
           resource_id=req.id, metadata={"requisition_number": req.requisition_number, "lines": len(body.lines)})
    await db.commit()
    return await get_requisition(db, req.id)


async def approve_requisition(db: AsyncSession, req_id: UUID, user_id: Optional[UUID]) -> RequisitionDetail:
    req = await db.get(PurchaseRequisition, req_id)
    if req is None:
        raise LookupError("Requisition not found")
    if req.status != RequisitionStatus.pending:
        raise ValueError(f"Requisition is {req.status.value}, cannot approve")
    if user_id is not None and req.raised_by is not None and user_id == req.raised_by:
        raise PermissionError("Approver must differ from the raiser (separation of duties)")
    req.status = RequisitionStatus.approved
    req.approved_by = user_id
    req.approved_at = datetime.now(timezone.utc)
    _audit(db, user_id=user_id, action="approve_requisition", resource_type="inventory_purchase_requisition",
           resource_id=req.id, metadata={"requisition_number": req.requisition_number})
    await db.commit()
    return await get_requisition(db, req_id)


async def reject_requisition(db: AsyncSession, req_id: UUID, user_id: Optional[UUID]) -> RequisitionDetail:
    req = await db.get(PurchaseRequisition, req_id)
    if req is None:
        raise LookupError("Requisition not found")
    if req.status not in (RequisitionStatus.pending, RequisitionStatus.approved):
        raise ValueError(f"Requisition is {req.status.value}, cannot reject")
    req.status = RequisitionStatus.rejected
    _audit(db, user_id=user_id, action="reject_requisition", resource_type="inventory_purchase_requisition",
           resource_id=req.id, metadata={"requisition_number": req.requisition_number})
    await db.commit()
    return await get_requisition(db, req_id)


async def convert_requisition(
    db: AsyncSession, req_id: UUID, body: RequisitionConvert, user_id: Optional[UUID]
) -> PurchaseOrderDetail:
    """Turn an approved requisition into a draft PO for the chosen vendor."""
    req = await db.get(PurchaseRequisition, req_id)
    if req is None:
        raise LookupError("Requisition not found")
    if req.status != RequisitionStatus.approved:
        raise ValueError("Only approved requisitions can be converted")
    req_lines = (
        await db.execute(select(PurchaseRequisitionLine).where(PurchaseRequisitionLine.requisition_id == req_id))
    ).scalars().all()
    po = await _build_po(
        db, hospital_id=req.hospital_id, store_id=req.store_id, vendor_id=body.vendor_id,
        expected_date=body.expected_date, notes=f"From requisition {req.requisition_number}",
        lines=[(l.item_id, l.quantity, None) for l in req_lines], user_id=user_id,
    )
    req.status = RequisitionStatus.converted
    req.po_id = po.id
    _audit(db, user_id=user_id, action="convert_requisition", resource_type="inventory_purchase_requisition",
           resource_id=req.id, metadata={"requisition_number": req.requisition_number, "po_number": po.po_number})
    await db.commit()
    return await get_po(db, po.id)


async def list_requisitions(
    db: AsyncSession, *, hospital_id: Optional[UUID] = None, status: Optional[str] = None
) -> list[RequisitionRow]:
    stmt = select(PurchaseRequisition, Store.name_en).join(Store, Store.id == PurchaseRequisition.store_id)
    if hospital_id is not None:
        stmt = stmt.where(PurchaseRequisition.hospital_id == hospital_id)
    if status:
        stmt = stmt.where(PurchaseRequisition.status == status)
    stmt = stmt.order_by(PurchaseRequisition.created_at.desc())
    rows: list[RequisitionRow] = []
    for req, store_name in (await db.execute(stmt)).all():
        n = await db.scalar(select(func.count(PurchaseRequisitionLine.id)).where(PurchaseRequisitionLine.requisition_id == req.id)) or 0
        row = RequisitionRow.model_validate(req)
        row.store_name_en = store_name
        row.line_count = int(n)
        rows.append(row)
    return rows


async def get_requisition(db: AsyncSession, req_id: UUID) -> RequisitionDetail:
    req = await db.get(PurchaseRequisition, req_id)
    if req is None:
        raise LookupError("Requisition not found")
    store = await db.get(Store, req.store_id)
    line_rows: list[RequisitionLineRow] = []
    res = (
        await db.execute(
            select(PurchaseRequisitionLine, InventoryItem)
            .join(InventoryItem, InventoryItem.id == PurchaseRequisitionLine.item_id)
            .where(PurchaseRequisitionLine.requisition_id == req_id)
            .order_by(InventoryItem.name_en)
        )
    ).all()
    for line, item in res:
        lr = RequisitionLineRow.model_validate(line)
        lr.item_code = item.item_code
        lr.item_name_en = item.name_en
        line_rows.append(lr)
    detail = RequisitionDetail.model_validate(req)
    detail.store_name_en = store.name_en if store else ""
    detail.line_count = len(line_rows)
    detail.lines = line_rows
    return detail


# ── Vendor returns ────────────────────────────────────────────────────────────


async def create_vendor_return(db: AsyncSession, body: VendorReturnCreate, user_id: Optional[UUID]) -> VendorReturnDetail:
    """Return stock to a vendor — decrements batches (specific or FEFO)."""
    await _validate_store(db, body.store_id, body.hospital_id)
    if body.vendor_id is not None and await db.get(Vendor, body.vendor_id) is None:
        raise LookupError("Vendor not found")
    try:
        reason = VendorReturnReason(body.reason)
    except ValueError as exc:
        raise ValueError(f"Invalid reason '{body.reason}'") from exc

    ret = VendorReturn(
        return_number=await _next_doc(db, VendorReturn, VendorReturn.return_number, "RET"),
        hospital_id=body.hospital_id, store_id=body.store_id, vendor_id=body.vendor_id,
        reason=reason, notes=body.notes, created_by=user_id,
    )
    db.add(ret)
    await db.flush()

    total = 0
    for line in body.lines:
        item = await db.get(InventoryItem, line.item_id)
        if item is None:
            raise LookupError(f"Item {line.item_id} not found")
        cost = line.unit_cost_paise if line.unit_cost_paise is not None else item.default_cost_paise
        removed = await _decrement_stock(
            db, item_id=line.item_id, store_id=body.store_id, quantity=line.quantity, batch_id=line.batch_id,
        )
        if removed < line.quantity:
            raise ValueError(f"Insufficient stock to return for '{item.name_en}'")
        db.add(VendorReturnLine(return_id=ret.id, item_id=line.item_id, batch_id=line.batch_id,
                                quantity=line.quantity, unit_cost_paise=cost))
        total += line.quantity * (cost or 0)

    ret.total_value_paise = total
    _audit(db, user_id=user_id, action="return_to_vendor", resource_type="inventory_vendor_return",
           resource_id=ret.id, metadata={"return_number": ret.return_number, "reason": reason.value,
                                         "lines": len(body.lines), "total_value_paise": total})
    await db.commit()
    return await get_vendor_return(db, ret.id)


async def _decrement_stock(
    db: AsyncSession, *, item_id: UUID, store_id: UUID, quantity: int, batch_id: Optional[UUID]
) -> int:
    """Remove ``quantity`` of an item from a store (specific batch or FEFO).

    Returns the amount actually removed (< quantity when stock is short).
    """
    if batch_id is not None:
        batch = await db.get(SupplyBatch, batch_id)
        if batch is None or batch.store_id != store_id or batch.item_id != item_id:
            raise LookupError("Batch not found in this store")
        take = min(batch.quantity_available, quantity)
        batch.quantity_available -= take
        if batch.quantity_available == 0:
            batch.status = SupplyBatchStatus.consumed
        return take

    batches = (
        (
            await db.execute(
                select(SupplyBatch)
                .where(
                    SupplyBatch.item_id == item_id,
                    SupplyBatch.store_id == store_id,
                    SupplyBatch.status == SupplyBatchStatus.active,
                    SupplyBatch.quantity_available > 0,
                )
                .order_by(SupplyBatch.expiry_date.is_(None), SupplyBatch.expiry_date)
            )
        )
        .scalars().all()
    )
    remaining = quantity
    removed = 0
    for b in batches:
        if remaining <= 0:
            break
        take = min(b.quantity_available, remaining)
        b.quantity_available -= take
        if b.quantity_available == 0:
            b.status = SupplyBatchStatus.consumed
        removed += take
        remaining -= take
    return removed


async def list_vendor_returns(
    db: AsyncSession, *, hospital_id: Optional[UUID] = None, vendor_id: Optional[UUID] = None
) -> list[VendorReturnRow]:
    stmt = (
        select(VendorReturn, Store.name_en, Vendor.name_en)
        .join(Store, Store.id == VendorReturn.store_id)
        .outerjoin(Vendor, Vendor.id == VendorReturn.vendor_id)
    )
    if hospital_id is not None:
        stmt = stmt.where(VendorReturn.hospital_id == hospital_id)
    if vendor_id is not None:
        stmt = stmt.where(VendorReturn.vendor_id == vendor_id)
    stmt = stmt.order_by(VendorReturn.created_at.desc())
    rows: list[VendorReturnRow] = []
    for ret, store_name, vendor_name in (await db.execute(stmt)).all():
        n = await db.scalar(select(func.count(VendorReturnLine.id)).where(VendorReturnLine.return_id == ret.id)) or 0
        row = VendorReturnRow.model_validate(ret)
        row.store_name_en = store_name
        row.vendor_name_en = vendor_name
        row.line_count = int(n)
        rows.append(row)
    return rows


async def get_vendor_return(db: AsyncSession, ret_id: UUID) -> VendorReturnDetail:
    ret = await db.get(VendorReturn, ret_id)
    if ret is None:
        raise LookupError("Vendor return not found")
    store = await db.get(Store, ret.store_id)
    vendor = await db.get(Vendor, ret.vendor_id) if ret.vendor_id else None
    line_rows: list[VendorReturnLineRow] = []
    res = (
        await db.execute(
            select(VendorReturnLine, InventoryItem)
            .join(InventoryItem, InventoryItem.id == VendorReturnLine.item_id)
            .where(VendorReturnLine.return_id == ret_id)
            .order_by(InventoryItem.name_en)
        )
    ).all()
    for line, item in res:
        lr = VendorReturnLineRow.model_validate(line)
        lr.item_code = item.item_code
        lr.item_name_en = item.name_en
        line_rows.append(lr)
    detail = VendorReturnDetail.model_validate(ret)
    detail.store_name_en = store.name_en if store else ""
    detail.vendor_name_en = vendor.name_en if vendor else None
    detail.line_count = len(line_rows)
    detail.lines = line_rows
    return detail
