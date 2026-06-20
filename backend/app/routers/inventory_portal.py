"""Inventory portal — general (non-drug) supply chain endpoints (Phase 1).

The item-master → stores → stock-visibility surface::

    # Dashboard
    GET   /api/inventory/summary          — top-strip KPI roll-up
    GET   /api/inventory/alerts           — grouped at-risk lists

    # Item master
    GET   /api/inventory/items            — search/filter item list + stock
    POST  /api/inventory/items            — create an item   (staff)
    GET   /api/inventory/items/{item_id}  — item detail + stock
    PATCH /api/inventory/items/{item_id}  — update an item    (staff)

    # Stores
    GET   /api/inventory/stores           — list stores (scoped by hospital)
    POST  /api/inventory/stores           — create a store   (staff)

    # Stock
    GET   /api/inventory/batches          — batch-level stock (FEFO order)

Routers stay thin (routers/CLAUDE.md #1): validate input, delegate to
``inventory_portal_service``, map domain errors to HTTP (``ValueError`` →
400, ``LookupError`` → 404). Reads use ``get_optional_user`` so they work
for demo callers while still carrying a user_id into audit when a staff
token is present; mutations require an inventory role via
``get_current_inventory_staff``. The frontend ``<AdminGuard>`` is the
primary RBAC surface, consistent with the other admin portals.
"""

from __future__ import annotations

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.dependencies import (
    CurrentUser,
    get_current_inventory_staff,
    get_optional_user,
)
from app.schemas.inventory_portal import (
    AlertsResponse,
    BatchRow,
    DashboardSummary,
    GoodsReceiptCreate,
    GoodsReceiptDetail,
    GoodsReceiptRow,
    Gs1ParseRequest,
    Gs1ParseResult,
    IndentApprove,
    IndentCreate,
    IndentDetail,
    IndentRow,
    ItemCreate,
    ItemRow,
    ItemUpdate,
    PurchaseOrderCreate,
    PurchaseOrderDetail,
    PurchaseOrderRow,
    ReorderSuggestion,
    RequisitionConvert,
    RequisitionCreate,
    RequisitionDetail,
    RequisitionRow,
    StockCountCreate,
    StockCountDetail,
    StockCountLineUpdate,
    StockCountRow,
    StoreCreate,
    StoreRow,
    VendorCreate,
    VendorReturnCreate,
    VendorReturnDetail,
    VendorReturnRow,
    VendorRow,
    VendorUpdate,
    ControlledRegisterItem,
    ExcursionCreate,
    ExcursionResolve,
    ExcursionRow,
    ExpiryReport,
    RecallCreate,
    RecallRow,
    RecallTrace,
    AnalyticsSummary,
    AtRiskDigest,
    ForecastGenerateResponse,
    ForecastRow,
)
from app.services import inventory_portal_service as svc
from app.services import inventory_procurement_service as proc
from app.services import inventory_movement_service as mv
from app.services import inventory_purchasing_service as pur
from app.services import inventory_compliance_service as comp
from app.services import inventory_analytics_service as anl
from app.services import inventory_forecast_service as fc

router = APIRouter(prefix="/api/inventory", tags=["inventory"])


# ── Dashboard ─────────────────────────────────────────────────────────────────


@router.get("/summary", response_model=DashboardSummary)
async def get_summary(
    hospital_id: Optional[UUID] = Query(None),
    db: AsyncSession = Depends(get_db),
    _user: Optional[CurrentUser] = Depends(get_optional_user),
) -> DashboardSummary:
    """Top-strip KPI roll-up (item counts, stock value, at-risk counts)."""
    return await svc.dashboard_summary(db, hospital_id)


@router.get("/alerts", response_model=AlertsResponse)
async def get_alerts(
    hospital_id: Optional[UUID] = Query(None),
    db: AsyncSession = Depends(get_db),
    _user: Optional[CurrentUser] = Depends(get_optional_user),
) -> AlertsResponse:
    """Grouped at-risk lists: low-stock, out-of-stock, near-expiry, expired."""
    return await svc.get_alerts(db, hospital_id)


# ── Item master ───────────────────────────────────────────────────────────────


@router.get("/items", response_model=list[ItemRow])
async def list_items(
    hospital_id: Optional[UUID] = Query(None),
    search: Optional[str] = Query(None),
    category: Optional[str] = Query(None),
    item_status: Optional[str] = Query(None, alias="status"),
    stock_status: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    _user: Optional[CurrentUser] = Depends(get_optional_user),
) -> list[ItemRow]:
    """Item-master list with live stock roll-up + faceted filters."""
    return await svc.list_items(
        db,
        hospital_id=hospital_id,
        search=search,
        category=category,
        status=item_status,
        stock_status=stock_status,
    )


@router.post("/items", response_model=ItemRow, status_code=status.HTTP_201_CREATED)
async def create_item(
    body: ItemCreate,
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser = Depends(get_current_inventory_staff),
) -> ItemRow:
    """Create an item-master row. 400 on duplicate item_code/barcode."""
    try:
        item = await svc.create_item(db, body)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    return await svc.get_item(db, item.id)


@router.get("/items/{item_id}", response_model=ItemRow)
async def get_item(
    item_id: UUID,
    hospital_id: Optional[UUID] = Query(None),
    db: AsyncSession = Depends(get_db),
    _user: Optional[CurrentUser] = Depends(get_optional_user),
) -> ItemRow:
    """Single item detail enriched with stock roll-up. 404 if missing."""
    try:
        return await svc.get_item(db, item_id, hospital_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.patch("/items/{item_id}", response_model=ItemRow)
async def update_item(
    item_id: UUID,
    body: ItemUpdate,
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser = Depends(get_current_inventory_staff),
) -> ItemRow:
    """Patch an item-master row. 404 if missing."""
    try:
        await svc.update_item(db, item_id, body)
        return await svc.get_item(db, item_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


# ── Stores ────────────────────────────────────────────────────────────────────


@router.get("/stores", response_model=list[StoreRow])
async def list_stores(
    hospital_id: Optional[UUID] = Query(None),
    db: AsyncSession = Depends(get_db),
    _user: Optional[CurrentUser] = Depends(get_optional_user),
) -> list[StoreRow]:
    """List stocking locations, optionally scoped to one hospital."""
    return await svc.list_stores(db, hospital_id)


@router.post("/stores", response_model=StoreRow, status_code=status.HTTP_201_CREATED)
async def create_store(
    body: StoreCreate,
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser = Depends(get_current_inventory_staff),
) -> StoreRow:
    """Create a store. 400 on duplicate code, 404 if parent store missing."""
    try:
        return StoreRow.model_validate(await svc.create_store(db, body))
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


# ── Stock ─────────────────────────────────────────────────────────────────────


@router.get("/batches", response_model=list[BatchRow])
async def list_batches(
    hospital_id: Optional[UUID] = Query(None),
    item_id: Optional[UUID] = Query(None),
    store_id: Optional[UUID] = Query(None),
    batch_status: Optional[str] = Query(None, alias="status"),
    near_expiry: bool = Query(False),
    db: AsyncSession = Depends(get_db),
    _user: Optional[CurrentUser] = Depends(get_optional_user),
) -> list[BatchRow]:
    """Batch-level stock in FEFO order, with item + store labels joined in."""
    return await svc.list_batches(
        db,
        hospital_id=hospital_id,
        item_id=item_id,
        store_id=store_id,
        status=batch_status,
        near_expiry=near_expiry,
    )


# ── Vendors (Phase 2) ─────────────────────────────────────────────────────────


@router.get("/vendors", response_model=list[VendorRow])
async def list_vendors(
    search: Optional[str] = Query(None),
    active_only: bool = Query(False),
    db: AsyncSession = Depends(get_db),
    _user: Optional[CurrentUser] = Depends(get_optional_user),
) -> list[VendorRow]:
    """List suppliers, optionally filtered by search / active flag."""
    return await proc.list_vendors(db, search=search, active_only=active_only)


@router.post("/vendors", response_model=VendorRow, status_code=status.HTTP_201_CREATED)
async def create_vendor(
    body: VendorCreate,
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser = Depends(get_current_inventory_staff),
) -> VendorRow:
    """Create a vendor. 400 on duplicate code."""
    try:
        return VendorRow.model_validate(await proc.create_vendor(db, body))
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


@router.get("/vendors/{vendor_id}", response_model=VendorRow)
async def get_vendor(
    vendor_id: UUID,
    db: AsyncSession = Depends(get_db),
    _user: Optional[CurrentUser] = Depends(get_optional_user),
) -> VendorRow:
    """Single vendor detail. 404 if missing."""
    try:
        return await proc.get_vendor(db, vendor_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.patch("/vendors/{vendor_id}", response_model=VendorRow)
async def update_vendor(
    vendor_id: UUID,
    body: VendorUpdate,
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser = Depends(get_current_inventory_staff),
) -> VendorRow:
    """Patch a vendor. 404 if missing."""
    try:
        return VendorRow.model_validate(await proc.update_vendor(db, vendor_id, body))
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


# ── Goods receipt / GRN (Phase 2) ─────────────────────────────────────────────


@router.get("/goods-receipts", response_model=list[GoodsReceiptRow])
async def list_goods_receipts(
    hospital_id: Optional[UUID] = Query(None),
    store_id: Optional[UUID] = Query(None),
    vendor_id: Optional[UUID] = Query(None),
    db: AsyncSession = Depends(get_db),
    _user: Optional[CurrentUser] = Depends(get_optional_user),
) -> list[GoodsReceiptRow]:
    """Receiving history (most recent first)."""
    return await proc.list_goods_receipts(
        db, hospital_id=hospital_id, store_id=store_id, vendor_id=vendor_id
    )


@router.post(
    "/goods-receipts",
    response_model=GoodsReceiptDetail,
    status_code=status.HTTP_201_CREATED,
)
async def create_goods_receipt(
    body: GoodsReceiptCreate,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_inventory_staff),
) -> GoodsReceiptDetail:
    """Receive a delivery → creates the GRN and upserts a batch per line.

    400 on validation errors (wrong hospital/store, missing expiry on an
    expiry-tracked item); 404 if store / vendor / item not found.
    """
    try:
        return await proc.create_goods_receipt(db, body, user.user_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.get("/goods-receipts/{grn_id}", response_model=GoodsReceiptDetail)
async def get_goods_receipt(
    grn_id: UUID,
    db: AsyncSession = Depends(get_db),
    _user: Optional[CurrentUser] = Depends(get_optional_user),
) -> GoodsReceiptDetail:
    """GRN header + received lines. 404 if missing."""
    try:
        return await proc.get_goods_receipt(db, grn_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.post("/parse-gs1", response_model=Gs1ParseResult)
async def parse_gs1(
    body: Gs1ParseRequest,
    db: AsyncSession = Depends(get_db),
    _user: Optional[CurrentUser] = Depends(get_optional_user),
) -> Gs1ParseResult:
    """Decode a scanned GS1 payload → pre-fill GRN line (scan-to-fill)."""
    return await proc.parse_gs1(db, body.barcode)


# ── Indents / inter-store transfers (Phase 3) ─────────────────────────────────


@router.get("/indents", response_model=list[IndentRow])
async def list_indents(
    hospital_id: Optional[UUID] = Query(None),
    indent_status: Optional[str] = Query(None, alias="status"),
    db: AsyncSession = Depends(get_db),
    _user: Optional[CurrentUser] = Depends(get_optional_user),
) -> list[IndentRow]:
    """List requisitions (most recent first), optionally filtered by status."""
    return await mv.list_indents(db, hospital_id=hospital_id, status=indent_status)


@router.post("/indents", response_model=IndentDetail, status_code=status.HTTP_201_CREATED)
async def create_indent(
    body: IndentCreate,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_inventory_staff),
) -> IndentDetail:
    """Raise a requisition. 400 on bad stores/priority, 404 if item missing."""
    try:
        return await mv.create_indent(db, body, user.user_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.get("/indents/{indent_id}", response_model=IndentDetail)
async def get_indent(
    indent_id: UUID,
    db: AsyncSession = Depends(get_db),
    _user: Optional[CurrentUser] = Depends(get_optional_user),
) -> IndentDetail:
    """Indent header + lines. 404 if missing."""
    try:
        return await mv.get_indent(db, indent_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.post("/indents/{indent_id}/approve", response_model=IndentDetail)
async def approve_indent(
    indent_id: UUID,
    body: IndentApprove,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_inventory_staff),
) -> IndentDetail:
    """Approve a pending indent (approver ≠ raiser). 403 on SoD violation."""
    try:
        return await mv.approve_indent(db, indent_id, body, user.user_id)
    except PermissionError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.post("/indents/{indent_id}/issue", response_model=IndentDetail)
async def issue_indent(
    indent_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_inventory_staff),
) -> IndentDetail:
    """Issue an approved indent — FEFO-transfer source → requesting store."""
    try:
        return await mv.issue_indent(db, indent_id, user.user_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.post("/indents/{indent_id}/cancel", response_model=IndentDetail)
async def cancel_indent(
    indent_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_inventory_staff),
) -> IndentDetail:
    """Cancel an open indent."""
    try:
        return await mv.set_indent_status(db, indent_id, "cancel", user.user_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.post("/indents/{indent_id}/reject", response_model=IndentDetail)
async def reject_indent(
    indent_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_inventory_staff),
) -> IndentDetail:
    """Reject an open indent."""
    try:
        return await mv.set_indent_status(db, indent_id, "reject", user.user_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


# ── Cycle counting (Phase 3) ──────────────────────────────────────────────────


@router.get("/stock-counts", response_model=list[StockCountRow])
async def list_stock_counts(
    hospital_id: Optional[UUID] = Query(None),
    store_id: Optional[UUID] = Query(None),
    db: AsyncSession = Depends(get_db),
    _user: Optional[CurrentUser] = Depends(get_optional_user),
) -> list[StockCountRow]:
    """List cycle counts (most recent first)."""
    return await mv.list_stock_counts(db, hospital_id=hospital_id, store_id=store_id)


@router.post("/stock-counts", response_model=StockCountDetail, status_code=status.HTTP_201_CREATED)
async def create_stock_count(
    body: StockCountCreate,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_inventory_staff),
) -> StockCountDetail:
    """Open a cycle count — snapshots active batches in the store."""
    try:
        return await mv.create_stock_count(db, body, user.user_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.get("/stock-counts/{count_id}", response_model=StockCountDetail)
async def get_stock_count(
    count_id: UUID,
    db: AsyncSession = Depends(get_db),
    _user: Optional[CurrentUser] = Depends(get_optional_user),
) -> StockCountDetail:
    """Cycle-count header + lines. 404 if missing."""
    try:
        return await mv.get_stock_count(db, count_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.patch("/stock-counts/{count_id}/lines/{line_id}", response_model=StockCountDetail)
async def update_count_line(
    count_id: UUID,
    line_id: UUID,
    body: StockCountLineUpdate,
    db: AsyncSession = Depends(get_db),
    _user: CurrentUser = Depends(get_current_inventory_staff),
) -> StockCountDetail:
    """Enter the physical count for one line. 400 if count not in progress."""
    try:
        return await mv.update_count_line(db, count_id, line_id, body)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.post("/stock-counts/{count_id}/complete", response_model=StockCountDetail)
async def complete_stock_count(
    count_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_inventory_staff),
) -> StockCountDetail:
    """Apply counted variances back to stock and close the count."""
    try:
        return await mv.complete_stock_count(db, count_id, user.user_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


# ── Reorder suggestions (Phase 4) ─────────────────────────────────────────────


@router.get("/reorder-suggestions", response_model=list[ReorderSuggestion])
async def reorder_suggestions(
    hospital_id: Optional[UUID] = Query(None),
    db: AsyncSession = Depends(get_db),
    _user: Optional[CurrentUser] = Depends(get_optional_user),
) -> list[ReorderSuggestion]:
    """Items at/below reorder point with a suggested purchase quantity."""
    return await pur.reorder_suggestions(db, hospital_id)


# ── Purchase orders (Phase 4) ─────────────────────────────────────────────────


@router.get("/purchase-orders", response_model=list[PurchaseOrderRow])
async def list_purchase_orders(
    hospital_id: Optional[UUID] = Query(None),
    po_status: Optional[str] = Query(None, alias="status"),
    vendor_id: Optional[UUID] = Query(None),
    db: AsyncSession = Depends(get_db),
    _user: Optional[CurrentUser] = Depends(get_optional_user),
) -> list[PurchaseOrderRow]:
    """List purchase orders (most recent first)."""
    return await pur.list_pos(db, hospital_id=hospital_id, status=po_status, vendor_id=vendor_id)


@router.post("/purchase-orders", response_model=PurchaseOrderDetail, status_code=status.HTTP_201_CREATED)
async def create_purchase_order(
    body: PurchaseOrderCreate,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_inventory_staff),
) -> PurchaseOrderDetail:
    """Create a draft PO. 400 on bad store/hospital; 404 if vendor/item missing."""
    try:
        return await pur.create_po(db, body, user.user_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.get("/purchase-orders/{po_id}", response_model=PurchaseOrderDetail)
async def get_purchase_order(
    po_id: UUID,
    db: AsyncSession = Depends(get_db),
    _user: Optional[CurrentUser] = Depends(get_optional_user),
) -> PurchaseOrderDetail:
    """PO header + lines. 404 if missing."""
    try:
        return await pur.get_po(db, po_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.post("/purchase-orders/{po_id}/approve", response_model=PurchaseOrderDetail)
async def approve_purchase_order(
    po_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_inventory_staff),
) -> PurchaseOrderDetail:
    """Approve a draft PO (approver ≠ raiser → 403)."""
    try:
        return await pur.approve_po(db, po_id, user.user_id)
    except PermissionError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.post("/purchase-orders/{po_id}/send", response_model=PurchaseOrderDetail)
async def send_purchase_order(
    po_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_inventory_staff),
) -> PurchaseOrderDetail:
    """Mark an approved PO as sent to the vendor."""
    try:
        return await pur.send_po(db, po_id, user.user_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.post("/purchase-orders/{po_id}/cancel", response_model=PurchaseOrderDetail)
async def cancel_purchase_order(
    po_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_inventory_staff),
) -> PurchaseOrderDetail:
    """Cancel a PO that is not fully received."""
    try:
        return await pur.cancel_po(db, po_id, user.user_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


# ── Purchase requisitions (Phase 4) ───────────────────────────────────────────


@router.get("/requisitions", response_model=list[RequisitionRow])
async def list_requisitions(
    hospital_id: Optional[UUID] = Query(None),
    req_status: Optional[str] = Query(None, alias="status"),
    db: AsyncSession = Depends(get_db),
    _user: Optional[CurrentUser] = Depends(get_optional_user),
) -> list[RequisitionRow]:
    """List purchase requisitions (most recent first)."""
    return await pur.list_requisitions(db, hospital_id=hospital_id, status=req_status)


@router.post("/requisitions", response_model=RequisitionDetail, status_code=status.HTTP_201_CREATED)
async def create_requisition(
    body: RequisitionCreate,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_inventory_staff),
) -> RequisitionDetail:
    """Raise a purchase requisition. 400 bad store; 404 if item missing."""
    try:
        return await pur.create_requisition(db, body, user.user_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.get("/requisitions/{req_id}", response_model=RequisitionDetail)
async def get_requisition(
    req_id: UUID,
    db: AsyncSession = Depends(get_db),
    _user: Optional[CurrentUser] = Depends(get_optional_user),
) -> RequisitionDetail:
    """Requisition header + lines. 404 if missing."""
    try:
        return await pur.get_requisition(db, req_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.post("/requisitions/{req_id}/approve", response_model=RequisitionDetail)
async def approve_requisition(
    req_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_inventory_staff),
) -> RequisitionDetail:
    """Approve a pending requisition (approver ≠ raiser → 403)."""
    try:
        return await pur.approve_requisition(db, req_id, user.user_id)
    except PermissionError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.post("/requisitions/{req_id}/reject", response_model=RequisitionDetail)
async def reject_requisition(
    req_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_inventory_staff),
) -> RequisitionDetail:
    """Reject an open requisition."""
    try:
        return await pur.reject_requisition(db, req_id, user.user_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.post("/requisitions/{req_id}/convert", response_model=PurchaseOrderDetail, status_code=status.HTTP_201_CREATED)
async def convert_requisition(
    req_id: UUID,
    body: RequisitionConvert,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_inventory_staff),
) -> PurchaseOrderDetail:
    """Convert an approved requisition into a draft PO for a vendor."""
    try:
        return await pur.convert_requisition(db, req_id, body, user.user_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


# ── Vendor returns (Phase 4) ──────────────────────────────────────────────────


@router.get("/returns", response_model=list[VendorReturnRow])
async def list_vendor_returns(
    hospital_id: Optional[UUID] = Query(None),
    vendor_id: Optional[UUID] = Query(None),
    db: AsyncSession = Depends(get_db),
    _user: Optional[CurrentUser] = Depends(get_optional_user),
) -> list[VendorReturnRow]:
    """List vendor returns (most recent first)."""
    return await pur.list_vendor_returns(db, hospital_id=hospital_id, vendor_id=vendor_id)


@router.post("/returns", response_model=VendorReturnDetail, status_code=status.HTTP_201_CREATED)
async def create_vendor_return(
    body: VendorReturnCreate,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_inventory_staff),
) -> VendorReturnDetail:
    """Return stock to a vendor. 400 on insufficient stock / bad store."""
    try:
        return await pur.create_vendor_return(db, body, user.user_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.get("/returns/{ret_id}", response_model=VendorReturnDetail)
async def get_vendor_return(
    ret_id: UUID,
    db: AsyncSession = Depends(get_db),
    _user: Optional[CurrentUser] = Depends(get_optional_user),
) -> VendorReturnDetail:
    """Vendor return header + lines. 404 if missing."""
    try:
        return await pur.get_vendor_return(db, ret_id)
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


# ── Multi-tier expiry report (Phase 5) ────────────────────────────────────────


@router.get("/expiry-report", response_model=ExpiryReport)
async def expiry_report(
    hospital_id: Optional[UUID] = Query(None),
    db: AsyncSession = Depends(get_db),
    _user: Optional[CurrentUser] = Depends(get_optional_user),
) -> ExpiryReport:
    """Active on-hand batches bucketed by expiry horizon (expired/≤7/≤30/≤90)."""
    return await comp.get_expiry_report(db, hospital_id)


# ── Recall management (Phase 5) ───────────────────────────────────────────────


@router.get("/recalls", response_model=list[RecallRow])
async def list_recalls(
    hospital_id: Optional[UUID] = Query(None),
    db: AsyncSession = Depends(get_db),
    _user: Optional[CurrentUser] = Depends(get_optional_user),
) -> list[RecallRow]:
    """List recall notices (most recent first)."""
    return await comp.list_recalls(db, hospital_id)


@router.post("/recalls", response_model=RecallRow, status_code=status.HTTP_201_CREATED)
async def create_recall(
    body: RecallCreate,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_inventory_staff),
) -> RecallRow:
    """Raise a recall → quarantines every matching batch across stores."""
    try:
        return await comp.create_recall(db, body, user.user_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc


@router.get("/recall-trace", response_model=RecallTrace)
async def recall_trace(
    batch_number: str = Query(...),
    item_id: Optional[UUID] = Query(None),
    hospital_id: Optional[UUID] = Query(None),
    db: AsyncSession = Depends(get_db),
    _user: Optional[CurrentUser] = Depends(get_optional_user),
) -> RecallTrace:
    """Trace a batch: current locations + GRN inbound provenance + recalls."""
    return await comp.recall_trace(db, batch_number=batch_number, item_id=item_id, hospital_id=hospital_id)


@router.post("/recalls/{recall_id}/close", response_model=RecallRow)
async def close_recall(
    recall_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_inventory_staff),
) -> RecallRow:
    """Close an open recall."""
    try:
        return await comp.close_recall(db, recall_id, user.user_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


# ── Cold-chain excursion register (Phase 5) ───────────────────────────────────


@router.get("/cold-chain", response_model=list[ExcursionRow])
async def list_excursions(
    hospital_id: Optional[UUID] = Query(None),
    store_id: Optional[UUID] = Query(None),
    db: AsyncSession = Depends(get_db),
    _user: Optional[CurrentUser] = Depends(get_optional_user),
) -> list[ExcursionRow]:
    """List cold-chain excursions (most recent first)."""
    return await comp.list_excursions(db, hospital_id=hospital_id, store_id=store_id)


@router.post("/cold-chain", response_model=ExcursionRow, status_code=status.HTTP_201_CREATED)
async def record_excursion(
    body: ExcursionCreate,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_inventory_staff),
) -> ExcursionRow:
    """Log a temperature excursion → quarantines the affected batch."""
    try:
        return await comp.record_excursion(db, body, user.user_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.post("/cold-chain/{exc_id}/resolve", response_model=ExcursionRow)
async def resolve_excursion(
    exc_id: UUID,
    body: ExcursionResolve,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_inventory_staff),
) -> ExcursionRow:
    """Release the quarantined batch back to stock, or discard it."""
    try:
        return await comp.resolve_excursion(db, exc_id, body, user.user_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


# ── Controlled-substance register (Phase 5) ───────────────────────────────────


@router.get("/controlled-register", response_model=list[ControlledRegisterItem])
async def controlled_register(
    hospital_id: Optional[UUID] = Query(None),
    db: AsyncSession = Depends(get_db),
    _user: Optional[CurrentUser] = Depends(get_optional_user),
) -> list[ControlledRegisterItem]:
    """Controlled items with on-hand + recent inbound/outbound movements."""
    return await comp.controlled_register(db, hospital_id)


# ── Analytics & reporting (Phase 6) ───────────────────────────────────────────


@router.get("/analytics", response_model=AnalyticsSummary)
async def analytics(
    hospital_id: Optional[UUID] = Query(None),
    db: AsyncSession = Depends(get_db),
    _user: Optional[CurrentUser] = Depends(get_optional_user),
) -> AnalyticsSummary:
    """Dashboard roll-up: value-by-category, ABC, movers, at-risk counts."""
    return await anl.analytics_summary(db, hospital_id)


@router.get("/digest", response_model=AtRiskDigest)
async def digest(
    hospital_id: Optional[UUID] = Query(None),
    db: AsyncSession = Depends(get_db),
    _user: Optional[CurrentUser] = Depends(get_optional_user),
) -> AtRiskDigest:
    """The daily at-risk digest content (low stock, expiring, recalls, excursions)."""
    return await anl.at_risk_digest(db, hospital_id)


@router.get("/reports/valuation.csv")
async def valuation_csv(
    hospital_id: Optional[UUID] = Query(None),
    db: AsyncSession = Depends(get_db),
    _user: Optional[CurrentUser] = Depends(get_optional_user),
) -> Response:
    """Stock-valuation report as CSV."""
    body = await anl.valuation_csv(db, hospital_id)
    return Response(content=body, media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=stock_valuation.csv"})


@router.get("/reports/expiry.csv")
async def expiry_csv(
    hospital_id: Optional[UUID] = Query(None),
    db: AsyncSession = Depends(get_db),
    _user: Optional[CurrentUser] = Depends(get_optional_user),
) -> Response:
    """Expiry report as CSV."""
    body = await anl.expiry_csv(db, hospital_id)
    return Response(content=body, media_type="text/csv",
                    headers={"Content-Disposition": "attachment; filename=expiry_report.csv"})


# ── AI demand forecast — HITL (Phase 6) ───────────────────────────────────────


@router.get("/forecasts", response_model=list[ForecastRow])
async def list_forecasts(
    hospital_id: Optional[UUID] = Query(None),
    forecast_status: Optional[str] = Query(None, alias="status"),
    db: AsyncSession = Depends(get_db),
    _user: Optional[CurrentUser] = Depends(get_optional_user),
) -> list[ForecastRow]:
    """List demand-forecast suggestions (most-needed first)."""
    return await fc.list_forecasts(db, hospital_id=hospital_id, status=forecast_status)


@router.post("/forecasts/generate", response_model=ForecastGenerateResponse)
async def generate_forecasts(
    hospital_id: UUID = Query(...),
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_inventory_staff),
) -> ForecastGenerateResponse:
    """Recompute AI reorder suggestions for a hospital (suggestions only)."""
    return await fc.generate_forecasts(db, hospital_id, user.user_id)


@router.post("/forecasts/{forecast_id}/accept", response_model=ForecastRow)
async def accept_forecast(
    forecast_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_inventory_staff),
) -> ForecastRow:
    """HITL accept → raise a draft requisition. 400 if not pending / no store."""
    try:
        return await fc.accept_forecast(db, forecast_id, user.user_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc


@router.post("/forecasts/{forecast_id}/dismiss", response_model=ForecastRow)
async def dismiss_forecast(
    forecast_id: UUID,
    db: AsyncSession = Depends(get_db),
    user: CurrentUser = Depends(get_current_inventory_staff),
) -> ForecastRow:
    """HITL dismiss → discard the suggestion."""
    try:
        return await fc.dismiss_forecast(db, forecast_id, user.user_id)
    except ValueError as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    except LookupError as exc:
        raise HTTPException(status.HTTP_404_NOT_FOUND, str(exc)) from exc
