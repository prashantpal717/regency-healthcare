"""Inventory portal Phase 2 — vendors + goods receipt (GRN) + GS1 parsing.

Vendor-agnostic per ``services/CLAUDE.md``: domain errors only, no FastAPI.

The heart of this module is :func:`create_goods_receipt` — receiving a GRN
is what *creates stock*. Each received line upserts a :class:`SupplyBatch`
in the destination store (top-up if the batch already exists, else create),
links it back to the GRN line for traceability, and re-activates any batch
that had been consumed/expired. Receipts are append-only and audited.
"""

from __future__ import annotations

import calendar
import re
import uuid
from datetime import date
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.audit_log import AuditLog
from app.models.inventory_portal import (
    GoodsReceipt,
    GoodsReceiptLine,
    GoodsReceiptStatus,
    InventoryItem,
    PurchaseOrder,
    PurchaseOrderLine,
    PurchaseOrderStatus,
    Store,
    SupplyBatch,
    SupplyBatchStatus,
    Vendor,
)
from app.schemas.inventory_portal import (
    GoodsReceiptCreate,
    GoodsReceiptDetail,
    GoodsReceiptLineRow,
    GoodsReceiptRow,
    Gs1ParseResult,
    VendorCreate,
    VendorRow,
    VendorUpdate,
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


# ── Vendors ───────────────────────────────────────────────────────────────────


async def create_vendor(db: AsyncSession, body: VendorCreate) -> Vendor:
    """Create a vendor. Raises ``ValueError`` on duplicate code."""
    dup = await db.scalar(select(Vendor).where(Vendor.code == body.code))
    if dup is not None:
        raise ValueError(f"Vendor code '{body.code}' already exists")
    vendor = Vendor(**body.model_dump())
    db.add(vendor)
    await db.commit()
    await db.refresh(vendor)
    return vendor


async def update_vendor(db: AsyncSession, vendor_id: UUID, body: VendorUpdate) -> Vendor:
    """Patch a vendor. Raises ``LookupError`` if missing."""
    vendor = await db.get(Vendor, vendor_id)
    if vendor is None:
        raise LookupError("Vendor not found")
    for field, value in body.model_dump(exclude_unset=True).items():
        setattr(vendor, field, value)
    await db.commit()
    await db.refresh(vendor)
    return vendor


async def list_vendors(
    db: AsyncSession, *, search: Optional[str] = None, active_only: bool = False
) -> list[VendorRow]:
    """List vendors, optionally filtered by free-text search / active flag."""
    stmt = select(Vendor)
    if search:
        like = f"%{search.strip()}%"
        stmt = stmt.where(or_(Vendor.code.ilike(like), Vendor.name_en.ilike(like)))
    if active_only:
        stmt = stmt.where(Vendor.is_active.is_(True))
    stmt = stmt.order_by(Vendor.name_en)
    vendors = (await db.execute(stmt)).scalars().all()
    return [VendorRow.model_validate(v) for v in vendors]


async def get_vendor(db: AsyncSession, vendor_id: UUID) -> VendorRow:
    """Return one vendor. Raises ``LookupError`` if missing."""
    vendor = await db.get(Vendor, vendor_id)
    if vendor is None:
        raise LookupError("Vendor not found")
    return VendorRow.model_validate(vendor)


# ── Goods receipt (GRN) ───────────────────────────────────────────────────────


async def _next_grn_number(db: AsyncSession) -> str:
    """Generate the next ``GRN-<year>-<6-digit-seq>`` serial."""
    year = date.today().year
    prefix = f"GRN-{year}-"
    count = (
        await db.scalar(
            select(func.count(GoodsReceipt.id)).where(
                GoodsReceipt.grn_number.like(f"{prefix}%")
            )
        )
        or 0
    )
    return f"{prefix}{count + 1:06d}"


async def create_goods_receipt(
    db: AsyncSession, body: GoodsReceiptCreate, user_id: Optional[UUID]
) -> GoodsReceiptDetail:
    """Receive a delivery: create the GRN and upsert a batch per line.

    Validations (all → ``ValueError`` / ``LookupError``):
      * store exists and belongs to ``hospital_id``,
      * vendor exists when supplied,
      * every line item exists,
      * expiry is mandatory for items with ``track_expiry``.
    """
    store = await db.get(Store, body.store_id)
    if store is None:
        raise LookupError("Store not found")
    if store.hospital_id != body.hospital_id:
        raise ValueError("Store does not belong to the given hospital")

    vendor: Optional[Vendor] = None
    if body.vendor_id is not None:
        vendor = await db.get(Vendor, body.vendor_id)
        if vendor is None:
            raise LookupError("Vendor not found")

    po: Optional[PurchaseOrder] = None
    if body.po_id is not None:
        po = await db.get(PurchaseOrder, body.po_id)
        if po is None:
            raise LookupError("Purchase order not found")
        if po.hospital_id != body.hospital_id:
            raise ValueError("Purchase order belongs to a different hospital")

    # Pre-validate all lines before writing anything.
    items: dict[UUID, InventoryItem] = {}
    for line in body.lines:
        item = items.get(line.item_id) or await db.get(InventoryItem, line.item_id)
        if item is None:
            raise LookupError(f"Item {line.item_id} not found")
        if item.track_expiry and line.expiry_date is None:
            raise ValueError(f"Expiry date is required for '{item.name_en}'")
        items[line.item_id] = item

    grn = GoodsReceipt(
        grn_number=await _next_grn_number(db),
        hospital_id=body.hospital_id,
        store_id=body.store_id,
        vendor_id=body.vendor_id,
        po_id=body.po_id,
        invoice_number=body.invoice_number,
        invoice_date=body.invoice_date,
        notes=body.notes,
        received_by=user_id,
        status=GoodsReceiptStatus.received,
    )
    db.add(grn)
    await db.flush()

    total = 0
    for line in body.lines:
        item = items[line.item_id]
        cost = line.cost_price_paise if line.cost_price_paise is not None else item.default_cost_paise

        batch = await db.scalar(
            select(SupplyBatch).where(
                SupplyBatch.item_id == line.item_id,
                SupplyBatch.store_id == body.store_id,
                SupplyBatch.batch_number == line.batch_number,
            )
        )
        if batch is None:
            batch = SupplyBatch(
                item_id=line.item_id,
                store_id=body.store_id,
                batch_number=line.batch_number,
                mfg_date=line.mfg_date,
                expiry_date=line.expiry_date,
                quantity_available=line.quantity,
                cost_price_paise=cost,
                mrp_paise=line.mrp_paise,
                status=SupplyBatchStatus.active,
                vendor_name=vendor.name_en if vendor else None,
            )
            db.add(batch)
            await db.flush()
        else:
            # Top up an existing lot and refresh its receipt-time attributes.
            batch.quantity_available += line.quantity
            if line.expiry_date is not None:
                batch.expiry_date = line.expiry_date
            if line.mfg_date is not None:
                batch.mfg_date = line.mfg_date
            if cost is not None:
                batch.cost_price_paise = cost
            if line.mrp_paise is not None:
                batch.mrp_paise = line.mrp_paise
            if vendor is not None:
                batch.vendor_name = vendor.name_en
            # Receiving fresh stock re-activates a depleted/blocked batch.
            if batch.status != SupplyBatchStatus.active:
                batch.status = SupplyBatchStatus.active

        db.add(
            GoodsReceiptLine(
                grn_id=grn.id,
                item_id=line.item_id,
                batch_number=line.batch_number,
                mfg_date=line.mfg_date,
                expiry_date=line.expiry_date,
                quantity=line.quantity,
                cost_price_paise=cost,
                mrp_paise=line.mrp_paise,
                supply_batch_id=batch.id,
            )
        )
        total += line.quantity * (cost or 0)

    grn.total_value_paise = total

    # Phase 4: receiving against a PO bumps its line received-qty + status.
    if po is not None:
        po_lines = (
            await db.execute(select(PurchaseOrderLine).where(PurchaseOrderLine.po_id == po.id))
        ).scalars().all()
        received_by_item: dict[UUID, int] = {}
        for line in body.lines:
            received_by_item[line.item_id] = received_by_item.get(line.item_id, 0) + line.quantity
        for pol in po_lines:
            got = received_by_item.get(pol.item_id, 0)
            if got:
                pol.quantity_received += got
        fully = all(pol.quantity_received >= pol.quantity_ordered for pol in po_lines)
        any_recv = any(pol.quantity_received > 0 for pol in po_lines)
        if fully:
            po.status = PurchaseOrderStatus.received
        elif any_recv:
            po.status = PurchaseOrderStatus.partially_received

    _audit(
        db,
        user_id=user_id,
        action="receive_goods",
        resource_type="inventory_goods_receipt",
        resource_id=grn.id,
        metadata={
            "grn_number": grn.grn_number,
            "store_id": str(body.store_id),
            "vendor_id": str(body.vendor_id) if body.vendor_id else None,
            "po_id": str(body.po_id) if body.po_id else None,
            "line_count": len(body.lines),
            "total_value_paise": total,
        },
    )
    await db.commit()
    return await get_goods_receipt(db, grn.id)


async def list_goods_receipts(
    db: AsyncSession,
    *,
    hospital_id: Optional[UUID] = None,
    store_id: Optional[UUID] = None,
    vendor_id: Optional[UUID] = None,
) -> list[GoodsReceiptRow]:
    """List GRN headers (most recent first) with store/vendor labels + counts."""
    stmt = (
        select(GoodsReceipt, Store, Vendor)
        .join(Store, Store.id == GoodsReceipt.store_id)
        .outerjoin(Vendor, Vendor.id == GoodsReceipt.vendor_id)
    )
    if hospital_id is not None:
        stmt = stmt.where(GoodsReceipt.hospital_id == hospital_id)
    if store_id is not None:
        stmt = stmt.where(GoodsReceipt.store_id == store_id)
    if vendor_id is not None:
        stmt = stmt.where(GoodsReceipt.vendor_id == vendor_id)
    stmt = stmt.order_by(GoodsReceipt.received_at.desc())

    rows: list[GoodsReceiptRow] = []
    for grn, store, vendor in (await db.execute(stmt)).all():
        count = (
            await db.scalar(
                select(func.count(GoodsReceiptLine.id)).where(
                    GoodsReceiptLine.grn_id == grn.id
                )
            )
            or 0
        )
        row = GoodsReceiptRow.model_validate(grn)
        row.store_name_en = store.name_en
        row.vendor_name_en = vendor.name_en if vendor else None
        row.line_count = int(count)
        rows.append(row)
    return rows


async def get_goods_receipt(db: AsyncSession, grn_id: UUID) -> GoodsReceiptDetail:
    """Return a GRN header + its received lines. Raises ``LookupError``."""
    grn = await db.get(GoodsReceipt, grn_id)
    if grn is None:
        raise LookupError("Goods receipt not found")
    store = await db.get(Store, grn.store_id)
    vendor = await db.get(Vendor, grn.vendor_id) if grn.vendor_id else None

    line_rows: list[GoodsReceiptLineRow] = []
    res = (
        await db.execute(
            select(GoodsReceiptLine, InventoryItem)
            .join(InventoryItem, InventoryItem.id == GoodsReceiptLine.item_id)
            .where(GoodsReceiptLine.grn_id == grn_id)
            .order_by(GoodsReceiptLine.created_at)
        )
    ).all()
    for line, item in res:
        lr = GoodsReceiptLineRow.model_validate(line)
        lr.item_code = item.item_code
        lr.item_name_en = item.name_en
        line_rows.append(lr)

    detail = GoodsReceiptDetail.model_validate(grn)
    detail.store_name_en = store.name_en if store else ""
    detail.vendor_name_en = vendor.name_en if vendor else None
    detail.line_count = len(line_rows)
    detail.lines = line_rows
    return detail


# ── GS1 barcode parsing (scan-to-fill) ───────────────────────────────────────

# Fixed-length GS1 Application Identifiers we care about for receiving.
_GS1_FIXED = {"01": 14, "17": 6, "11": 6}
# Variable-length AIs (terminated by FNC1 / GS char or end of string).
_GS1_VARIABLE = {"10", "21"}
_GS = "\x1d"  # FNC1 / Group Separator


def _gs1_date(yymmdd: str) -> Optional[date]:
    """Decode a GS1 YYMMDD date. ``DD == 00`` means end-of-month."""
    if len(yymmdd) != 6 or not yymmdd.isdigit():
        return None
    yy, mm, dd = int(yymmdd[:2]), int(yymmdd[2:4]), int(yymmdd[4:6])
    year = 2000 + yy
    if not 1 <= mm <= 12:
        return None
    if dd == 0:
        dd = calendar.monthrange(year, mm)[1]
    try:
        return date(year, mm, dd)
    except ValueError:
        return None


def parse_gs1_string(barcode: str) -> dict[str, Optional[str]]:
    """Parse a GS1 (DataMatrix / GS1-128) payload into AI fields.

    Handles both the human-readable parenthesised form
    ``(01)08901234567890(17)261231(10)LOT123`` and the raw FNC1/GS-
    separated form. Returns ``{gtin, batch_number, expiry, mfg}`` strings.
    """
    out: dict[str, Optional[str]] = {"gtin": None, "batch_number": None, "expiry": None, "mfg": None}

    # Parenthesised form: (AI)value(AI)value...
    if "(" in barcode:
        for ai, val in re.findall(r"\((\d{2,4})\)([^(]*)", barcode):
            _gs1_assign(out, ai, val.strip())
        return out

    # Raw form: walk AIs left to right.
    s = barcode.replace(_GS, _GS)  # keep separators
    i = 0
    while i < len(s):
        ai = s[i : i + 2]
        i += 2
        if ai in _GS1_FIXED:
            length = _GS1_FIXED[ai]
            val = s[i : i + length]
            i += length
            _gs1_assign(out, ai, val)
        elif ai in _GS1_VARIABLE:
            end = s.find(_GS, i)
            if end == -1:
                val = s[i:]
                i = len(s)
            else:
                val = s[i:end]
                i = end + 1
            _gs1_assign(out, ai, val)
        else:
            # Unknown AI — stop rather than mis-parse.
            break
    return out


def _gs1_assign(out: dict[str, Optional[str]], ai: str, val: str) -> None:
    if ai == "01":
        out["gtin"] = val
    elif ai == "10":
        out["batch_number"] = val
    elif ai == "17":
        out["expiry"] = val
    elif ai == "11":
        out["mfg"] = val


async def parse_gs1(db: AsyncSession, barcode: str) -> Gs1ParseResult:
    """Decode a scanned GS1 payload and match it to an item by GTIN/barcode."""
    parsed = parse_gs1_string(barcode)
    result = Gs1ParseResult(
        gtin=parsed["gtin"],
        batch_number=parsed["batch_number"],
        expiry_date=_gs1_date(parsed["expiry"]) if parsed["expiry"] else None,
        mfg_date=_gs1_date(parsed["mfg"]) if parsed["mfg"] else None,
    )
    # Try to resolve the item: barcode column may hold the GTIN, or the
    # whole scanned string equals an item_code for internal labels.
    candidates = [c for c in (parsed["gtin"], barcode.strip()) if c]
    if candidates:
        item = await db.scalar(
            select(InventoryItem).where(
                or_(
                    InventoryItem.barcode.in_(candidates),
                    InventoryItem.item_code.in_(candidates),
                )
            )
        )
        if item is not None:
            result.item_id = item.id
            result.item_code = item.item_code
            result.item_name_en = item.name_en
    return result
