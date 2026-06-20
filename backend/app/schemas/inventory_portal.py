"""Pydantic v2 request/response DTOs for the Inventory portal (Phase 1).

Contracts for ``/api/inventory/*``. Read models set
``from_attributes=True`` so they serialise straight from ORM rows;
enum-typed fields serialise to their string values.

The service layer owns business rules (on-hand aggregation, FEFO, alert
thresholds); these schemas only shape the wire payloads and do light
input validation.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.inventory_portal import (
    ItemCategory,
    ItemStatus,
    StoreType,
    SupplyBatchStatus,
    UnitOfMeasure,
)

# ── Items ─────────────────────────────────────────────────────────────────────


class ItemCreate(BaseModel):
    """Request body for ``POST /api/inventory/items``."""

    item_code: str = Field(..., min_length=2, max_length=40)
    name_en: str = Field(..., min_length=2, max_length=200)
    name_hi: Optional[str] = Field(None, max_length=200)
    category: ItemCategory
    uom: UnitOfMeasure = UnitOfMeasure.piece
    pack_size: int = Field(1, ge=1)
    barcode: Optional[str] = Field(None, max_length=64)
    hsn_code: Optional[str] = Field(None, max_length=12)
    gst_rate: int = Field(12, ge=0, le=28)
    reorder_point: int = Field(0, ge=0)
    min_stock: int = Field(0, ge=0)
    max_stock: Optional[int] = Field(None, ge=0)
    par_level: Optional[int] = Field(None, ge=0)
    is_cold_chain: bool = False
    is_controlled: bool = False
    track_expiry: bool = True
    default_cost_paise: Optional[int] = Field(None, ge=0)
    manufacturer: Optional[str] = Field(None, max_length=120)
    description_en: Optional[str] = None


class ItemUpdate(BaseModel):
    """Partial update for an item. Only provided fields are written."""

    name_en: Optional[str] = Field(None, min_length=2, max_length=200)
    name_hi: Optional[str] = Field(None, max_length=200)
    category: Optional[ItemCategory] = None
    uom: Optional[UnitOfMeasure] = None
    pack_size: Optional[int] = Field(None, ge=1)
    barcode: Optional[str] = Field(None, max_length=64)
    hsn_code: Optional[str] = Field(None, max_length=12)
    gst_rate: Optional[int] = Field(None, ge=0, le=28)
    reorder_point: Optional[int] = Field(None, ge=0)
    min_stock: Optional[int] = Field(None, ge=0)
    max_stock: Optional[int] = Field(None, ge=0)
    par_level: Optional[int] = Field(None, ge=0)
    abc_class: Optional[str] = Field(None, max_length=1)
    is_cold_chain: Optional[bool] = None
    is_controlled: Optional[bool] = None
    track_expiry: Optional[bool] = None
    default_cost_paise: Optional[int] = Field(None, ge=0)
    manufacturer: Optional[str] = Field(None, max_length=120)
    description_en: Optional[str] = None
    status: Optional[ItemStatus] = None


class ItemRow(BaseModel):
    """An item-master row enriched with live stock roll-up for the list view."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    item_code: str
    barcode: Optional[str] = None
    name_en: str
    name_hi: Optional[str] = None
    category: ItemCategory
    uom: UnitOfMeasure
    pack_size: int
    hsn_code: Optional[str] = None
    gst_rate: int
    reorder_point: int
    min_stock: int
    max_stock: Optional[int] = None
    par_level: Optional[int] = None
    abc_class: Optional[str] = None
    is_cold_chain: bool
    is_controlled: bool
    track_expiry: bool
    default_cost_paise: Optional[int] = None
    manufacturer: Optional[str] = None
    status: ItemStatus
    # Live roll-up across stocking locations (computed by the service).
    total_on_hand: int = 0
    total_available: int = 0
    stock_value_paise: int = 0
    # Derived stock health: "ok" | "low" | "out". Lets the UI colour rows
    # without re-deriving from on_hand vs reorder_point.
    stock_status: str = "ok"


# ── Stores ────────────────────────────────────────────────────────────────────


class StoreCreate(BaseModel):
    """Request body for ``POST /api/inventory/stores``."""

    hospital_id: UUID
    code: str = Field(..., min_length=1, max_length=40)
    name_en: str = Field(..., min_length=2, max_length=120)
    name_hi: Optional[str] = Field(None, max_length=120)
    store_type: StoreType = StoreType.central
    parent_store_id: Optional[UUID] = None
    location_desc: Optional[str] = Field(None, max_length=200)


class StoreRow(BaseModel):
    """A store row for the store list + dropdowns."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    hospital_id: UUID
    code: str
    name_en: str
    name_hi: Optional[str] = None
    store_type: StoreType
    parent_store_id: Optional[UUID] = None
    location_desc: Optional[str] = None
    is_active: bool


# ── Batches ───────────────────────────────────────────────────────────────────


class BatchRow(BaseModel):
    """A supply-batch row joined with item + store labels for the stock view."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    item_id: UUID
    item_code: str = ""
    item_name_en: str = ""
    store_id: UUID
    store_name_en: str = ""
    batch_number: str
    mfg_date: Optional[date] = None
    expiry_date: Optional[date] = None
    quantity_available: int
    quantity_reserved: int
    cost_price_paise: Optional[int] = None
    mrp_paise: Optional[int] = None
    status: SupplyBatchStatus
    vendor_name: Optional[str] = None
    received_at: datetime
    # Days until expiry (negative = already expired); None for durables.
    days_to_expiry: Optional[int] = None


# ── Dashboard + alerts ──────────────────────────────────────────────────────


class DashboardSummary(BaseModel):
    """Top-strip KPIs for the inventory dashboard landing page."""

    total_items: int
    active_items: int
    total_stock_value_paise: int
    low_stock_count: int
    out_of_stock_count: int
    near_expiry_count: int
    expired_count: int
    quarantined_count: int
    store_count: int


class AlertItem(BaseModel):
    """A single at-risk entry surfaced on the dashboard's alert zone."""

    item_id: UUID
    item_code: str
    item_name_en: str
    category: ItemCategory
    # "low_stock" | "out_of_stock" | "near_expiry" | "expired"
    alert_type: str
    on_hand: int
    reorder_point: int
    # Populated for expiry alerts only.
    batch_number: Optional[str] = None
    store_name_en: Optional[str] = None
    expiry_date: Optional[date] = None
    days_to_expiry: Optional[int] = None


class AlertsResponse(BaseModel):
    """Grouped at-risk lists for the dashboard."""

    low_stock: list[AlertItem]
    out_of_stock: list[AlertItem]
    near_expiry: list[AlertItem]
    expired: list[AlertItem]


# ── Phase 2 — Vendors ───────────────────────────────────────────────────────


class VendorCreate(BaseModel):
    """Request body for ``POST /api/inventory/vendors``."""

    code: str = Field(..., min_length=1, max_length=40)
    name_en: str = Field(..., min_length=2, max_length=160)
    name_hi: Optional[str] = Field(None, max_length=160)
    gstin: Optional[str] = Field(None, max_length=15)
    drug_license_no: Optional[str] = Field(None, max_length=40)
    gln: Optional[str] = Field(None, max_length=13)
    contact_person: Optional[str] = Field(None, max_length=120)
    phone: Optional[str] = Field(None, max_length=15)
    email: Optional[str] = Field(None, max_length=120)
    address: Optional[str] = None
    lead_time_days: Optional[int] = Field(None, ge=0)


class VendorUpdate(BaseModel):
    """Partial update for a vendor. Only provided fields are written."""

    name_en: Optional[str] = Field(None, min_length=2, max_length=160)
    name_hi: Optional[str] = Field(None, max_length=160)
    gstin: Optional[str] = Field(None, max_length=15)
    drug_license_no: Optional[str] = Field(None, max_length=40)
    gln: Optional[str] = Field(None, max_length=13)
    contact_person: Optional[str] = Field(None, max_length=120)
    phone: Optional[str] = Field(None, max_length=15)
    email: Optional[str] = Field(None, max_length=120)
    address: Optional[str] = None
    lead_time_days: Optional[int] = Field(None, ge=0)
    is_active: Optional[bool] = None


class VendorRow(BaseModel):
    """A vendor row for the list + receiving dropdown."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    code: str
    name_en: str
    name_hi: Optional[str] = None
    gstin: Optional[str] = None
    drug_license_no: Optional[str] = None
    gln: Optional[str] = None
    contact_person: Optional[str] = None
    phone: Optional[str] = None
    email: Optional[str] = None
    address: Optional[str] = None
    lead_time_days: Optional[int] = None
    is_active: bool


# ── Phase 2 — Goods Receipt (GRN) ────────────────────────────────────────────


class GoodsReceiptLineInput(BaseModel):
    """One received line submitted with a GRN."""

    item_id: UUID
    batch_number: str = Field(..., min_length=1, max_length=40)
    quantity: int = Field(..., gt=0)
    expiry_date: Optional[date] = None
    mfg_date: Optional[date] = None
    cost_price_paise: Optional[int] = Field(None, ge=0)
    mrp_paise: Optional[int] = Field(None, ge=0)


class GoodsReceiptCreate(BaseModel):
    """Request body for ``POST /api/inventory/goods-receipts``."""

    hospital_id: UUID
    store_id: UUID
    vendor_id: Optional[UUID] = None
    # Phase 4: when set, receiving bumps the PO's received quantities + status.
    po_id: Optional[UUID] = None
    invoice_number: Optional[str] = Field(None, max_length=60)
    invoice_date: Optional[date] = None
    notes: Optional[str] = None
    lines: list[GoodsReceiptLineInput] = Field(..., min_length=1)


class GoodsReceiptLineRow(BaseModel):
    """A persisted GRN line, with the item label joined for display."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    item_id: UUID
    item_code: str = ""
    item_name_en: str = ""
    batch_number: str
    mfg_date: Optional[date] = None
    expiry_date: Optional[date] = None
    quantity: int
    cost_price_paise: Optional[int] = None
    mrp_paise: Optional[int] = None
    supply_batch_id: Optional[UUID] = None


class GoodsReceiptRow(BaseModel):
    """GRN header row for the receiving-history list."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    grn_number: str
    hospital_id: UUID
    store_id: UUID
    store_name_en: str = ""
    vendor_id: Optional[UUID] = None
    vendor_name_en: Optional[str] = None
    invoice_number: Optional[str] = None
    invoice_date: Optional[date] = None
    status: str
    total_value_paise: int
    received_at: datetime
    line_count: int = 0


class GoodsReceiptDetail(GoodsReceiptRow):
    """GRN header + its received lines."""

    notes: Optional[str] = None
    lines: list[GoodsReceiptLineRow] = []


# ── Phase 2 — GS1 barcode parsing (scan-to-fill) ─────────────────────────────


class Gs1ParseRequest(BaseModel):
    """A raw scanned GS1 (DataMatrix / GS1-128) payload."""

    barcode: str = Field(..., min_length=1)


class Gs1ParseResult(BaseModel):
    """Decoded GS1 application identifiers used to pre-fill a GRN line."""

    gtin: Optional[str] = None
    batch_number: Optional[str] = None
    expiry_date: Optional[date] = None
    mfg_date: Optional[date] = None
    # The item matched by GTIN ↔ barcode, when one exists.
    item_id: Optional[UUID] = None
    item_code: Optional[str] = None
    item_name_en: Optional[str] = None


# ── Phase 3 — Indents (requisition → issue / transfer) ───────────────────────


class IndentLineInput(BaseModel):
    """A requested item line on a new indent."""

    item_id: UUID
    quantity_requested: int = Field(..., gt=0)


class IndentCreate(BaseModel):
    """Request body for ``POST /api/inventory/indents``."""

    hospital_id: UUID
    requesting_store_id: UUID
    source_store_id: UUID
    priority: str = "routine"
    notes: Optional[str] = None
    lines: list[IndentLineInput] = Field(..., min_length=1)


class IndentApproveLine(BaseModel):
    """An approved quantity for one indent line."""

    line_id: UUID
    quantity_approved: int = Field(..., ge=0)


class IndentApprove(BaseModel):
    """Approval payload — per-line approved quantities (default = requested)."""

    lines: list[IndentApproveLine] = []


class IndentLineRow(BaseModel):
    """An indent line with the item label joined for display."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    item_id: UUID
    item_code: str = ""
    item_name_en: str = ""
    quantity_requested: int
    quantity_approved: Optional[int] = None
    quantity_issued: int


class IndentRow(BaseModel):
    """Indent header row for the requisition list."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    indent_number: str
    hospital_id: UUID
    requesting_store_id: UUID
    requesting_store_name_en: str = ""
    source_store_id: UUID
    source_store_name_en: str = ""
    status: str
    priority: str
    notes: Optional[str] = None
    created_at: datetime
    line_count: int = 0


class IndentDetail(IndentRow):
    """Indent header + its lines."""

    lines: list[IndentLineRow] = []


# ── Phase 3 — Cycle counts ───────────────────────────────────────────────────


class StockCountCreate(BaseModel):
    """Request body for ``POST /api/inventory/stock-counts``.

    Snapshots every active batch in the store as a count line.
    """

    hospital_id: UUID
    store_id: UUID
    notes: Optional[str] = None


class StockCountLineUpdate(BaseModel):
    """Enter the physical count for one line."""

    counted_qty: int = Field(..., ge=0)
    reason_code: Optional[str] = Field(None, max_length=40)


class StockCountLineRow(BaseModel):
    """A cycle-count line: system vs counted, with variance + item/batch labels."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    batch_id: UUID
    item_id: UUID
    item_code: str = ""
    item_name_en: str = ""
    batch_number: str = ""
    expiry_date: Optional[date] = None
    system_qty: int
    counted_qty: Optional[int] = None
    variance: Optional[int] = None
    reason_code: Optional[str] = None
    applied: bool


class StockCountRow(BaseModel):
    """Cycle-count header row for the list."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    count_number: str
    hospital_id: UUID
    store_id: UUID
    store_name_en: str = ""
    status: str
    notes: Optional[str] = None
    created_at: datetime
    line_count: int = 0


class StockCountDetail(StockCountRow):
    """Cycle-count header + its lines."""

    lines: list[StockCountLineRow] = []


# ── Phase 4 — reorder suggestions ────────────────────────────────────────────


class ReorderSuggestion(BaseModel):
    """A below-reorder item with a suggested purchase quantity."""

    item_id: UUID
    item_code: str
    item_name_en: str
    on_hand: int
    reorder_point: int
    max_stock: Optional[int] = None
    suggested_qty: int
    # True when an open (draft/approved/sent) PO already covers this item —
    # the UI suppresses re-ordering to avoid duplicate POs (alert-fatigue).
    has_open_po: bool = False


# ── Phase 4 — Purchase orders ────────────────────────────────────────────────


class PurchaseOrderLineInput(BaseModel):
    item_id: UUID
    quantity_ordered: int = Field(..., gt=0)
    unit_cost_paise: Optional[int] = Field(None, ge=0)


class PurchaseOrderCreate(BaseModel):
    """Request body for ``POST /api/inventory/purchase-orders``."""

    hospital_id: UUID
    store_id: UUID
    vendor_id: UUID
    expected_date: Optional[date] = None
    notes: Optional[str] = None
    lines: list[PurchaseOrderLineInput] = Field(..., min_length=1)


class PurchaseOrderLineRow(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    item_id: UUID
    item_code: str = ""
    item_name_en: str = ""
    quantity_ordered: int
    quantity_received: int
    unit_cost_paise: Optional[int] = None


class PurchaseOrderRow(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    po_number: str
    hospital_id: UUID
    store_id: UUID
    store_name_en: str = ""
    vendor_id: UUID
    vendor_name_en: str = ""
    status: str
    expected_date: Optional[date] = None
    total_value_paise: int
    notes: Optional[str] = None
    created_at: datetime
    line_count: int = 0


class PurchaseOrderDetail(PurchaseOrderRow):
    lines: list[PurchaseOrderLineRow] = []


# ── Phase 4 — Purchase requisitions ──────────────────────────────────────────


class RequisitionLineInput(BaseModel):
    item_id: UUID
    quantity: int = Field(..., gt=0)
    suggested_vendor_id: Optional[UUID] = None


class RequisitionCreate(BaseModel):
    """Request body for ``POST /api/inventory/requisitions``."""

    hospital_id: UUID
    store_id: UUID
    notes: Optional[str] = None
    lines: list[RequisitionLineInput] = Field(..., min_length=1)


class RequisitionConvert(BaseModel):
    """Convert an approved requisition into a PO for one vendor."""

    vendor_id: UUID
    expected_date: Optional[date] = None


class RequisitionLineRow(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    item_id: UUID
    item_code: str = ""
    item_name_en: str = ""
    quantity: int
    suggested_vendor_id: Optional[UUID] = None


class RequisitionRow(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    requisition_number: str
    hospital_id: UUID
    store_id: UUID
    store_name_en: str = ""
    status: str
    po_id: Optional[UUID] = None
    notes: Optional[str] = None
    created_at: datetime
    line_count: int = 0


class RequisitionDetail(RequisitionRow):
    lines: list[RequisitionLineRow] = []


# ── Phase 4 — Vendor returns ─────────────────────────────────────────────────


class VendorReturnLineInput(BaseModel):
    item_id: UUID
    quantity: int = Field(..., gt=0)
    batch_id: Optional[UUID] = None
    unit_cost_paise: Optional[int] = Field(None, ge=0)


class VendorReturnCreate(BaseModel):
    """Request body for ``POST /api/inventory/returns``."""

    hospital_id: UUID
    store_id: UUID
    vendor_id: Optional[UUID] = None
    reason: str = "other"
    notes: Optional[str] = None
    lines: list[VendorReturnLineInput] = Field(..., min_length=1)


class VendorReturnLineRow(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    item_id: UUID
    item_code: str = ""
    item_name_en: str = ""
    batch_id: Optional[UUID] = None
    quantity: int
    unit_cost_paise: Optional[int] = None


class VendorReturnRow(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    return_number: str
    hospital_id: UUID
    store_id: UUID
    store_name_en: str = ""
    vendor_id: Optional[UUID] = None
    vendor_name_en: Optional[str] = None
    reason: str
    total_value_paise: int
    notes: Optional[str] = None
    created_at: datetime
    line_count: int = 0


class VendorReturnDetail(VendorReturnRow):
    lines: list[VendorReturnLineRow] = []


# ── Phase 5 — multi-tier expiry report ───────────────────────────────────────


class ExpiryBatchRow(BaseModel):
    """A batch in an expiry tier, with item + store labels + days-to-expiry."""

    batch_id: UUID
    item_id: UUID
    item_code: str
    item_name_en: str
    store_id: UUID
    store_name_en: str
    batch_number: str
    expiry_date: date
    quantity_available: int
    days_to_expiry: int
    is_cold_chain: bool = False
    is_controlled: bool = False


class ExpiryReport(BaseModel):
    """Batches bucketed by expiry horizon (the 90/30/7 tiered alert model)."""

    expired: list[ExpiryBatchRow]
    within_7: list[ExpiryBatchRow]
    within_30: list[ExpiryBatchRow]
    within_90: list[ExpiryBatchRow]
    expired_count: int
    within_7_count: int
    within_30_count: int
    within_90_count: int


# ── Phase 5 — recall management ──────────────────────────────────────────────


class RecallCreate(BaseModel):
    """Request body for ``POST /api/inventory/recalls`` — quarantines stock."""

    batch_number: str = Field(..., min_length=1, max_length=40)
    item_id: Optional[UUID] = None
    hospital_id: Optional[UUID] = None  # None → group-wide
    recall_class: str = "class_ii"
    reason: Optional[str] = None
    notes: Optional[str] = None


class RecallRow(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    recall_number: str
    hospital_id: Optional[UUID] = None
    item_id: Optional[UUID] = None
    batch_number: str
    recall_class: str
    status: str
    reason: Optional[str] = None
    affected_batch_count: int
    affected_quantity: int
    notes: Optional[str] = None
    created_at: datetime


class RecallTraceLocation(BaseModel):
    """A current location holding the recalled batch."""

    batch_id: UUID
    item_id: UUID
    item_code: str
    item_name_en: str
    store_id: UUID
    store_name_en: str
    hospital_id: UUID
    quantity_available: int
    status: str


class RecallTraceReceipt(BaseModel):
    """A GRN that brought the batch in — the inbound provenance."""

    grn_number: str
    store_name_en: str
    vendor_name: Optional[str] = None
    quantity: int
    received_at: datetime


class RecallTrace(BaseModel):
    """Answer to "where did batch X go?" — locations + inbound provenance."""

    batch_number: str
    item_id: Optional[UUID] = None
    locations: list[RecallTraceLocation]
    receipts: list[RecallTraceReceipt]
    total_on_hand: int
    recalls: list[RecallRow]


# ── Phase 5 — cold-chain excursion register ──────────────────────────────────


class ExcursionCreate(BaseModel):
    """Request body for ``POST /api/inventory/cold-chain`` — logs a breach."""

    hospital_id: UUID
    store_id: UUID
    temperature_c: float
    breach_type: str  # "high" | "low"
    item_id: Optional[UUID] = None
    batch_id: Optional[UUID] = None
    duration_minutes: Optional[int] = Field(None, ge=0)
    notes: Optional[str] = None


class ExcursionResolve(BaseModel):
    """Resolve an open excursion: release back to stock or discard."""

    action: str  # "release" | "discard"
    notes: Optional[str] = None


class ExcursionRow(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    hospital_id: UUID
    store_id: UUID
    store_name_en: str = ""
    item_id: Optional[UUID] = None
    item_name_en: Optional[str] = None
    batch_id: Optional[UUID] = None
    batch_number: Optional[str] = None
    temperature_c: float
    breach_type: str
    duration_minutes: Optional[int] = None
    status: str
    recorded_at: datetime
    notes: Optional[str] = None


# ── Phase 5 — controlled-substance register ──────────────────────────────────


class ControlledMovement(BaseModel):
    """One inbound/outbound movement of a controlled item (register row)."""

    when: datetime
    kind: str  # "receipt" | "return"
    document: str  # GRN / RET number
    store_name_en: str
    batch_number: str
    quantity: int  # +in / -out


class ControlledRegisterItem(BaseModel):
    """A controlled item with current on-hand + recent movements."""

    item_id: UUID
    item_code: str
    item_name_en: str
    on_hand: int
    batch_count: int
    movements: list[ControlledMovement]


# ── Phase 6 — analytics ──────────────────────────────────────────────────────


class CategoryValue(BaseModel):
    category: str
    value_paise: int
    item_count: int


class AbcBucket(BaseModel):
    abc_class: str  # "A" | "B" | "C"
    item_count: int
    value_paise: int


class MoverItem(BaseModel):
    item_id: UUID
    item_code: str
    item_name_en: str
    out_qty: int


class AnalyticsSummary(BaseModel):
    """Roll-up metrics for the analytics dashboard."""

    total_items: int
    active_items: int
    total_stock_value_paise: int
    stock_out_count: int
    low_stock_count: int
    near_expiry_count: int
    expired_count: int
    open_recalls: int
    open_excursions: int
    value_by_category: list[CategoryValue]
    abc: list[AbcBucket]
    fast_movers: list[MoverItem]
    slow_movers: list[MoverItem]


class DigestRow(BaseModel):
    label: str
    detail: str


class AtRiskDigest(BaseModel):
    """The daily-digest content — what a notification would summarise."""

    generated_at: datetime
    low_stock_count: int
    expiring_30_count: int
    open_recalls: int
    open_excursions: int
    low_stock: list[DigestRow]
    expiring_30: list[DigestRow]


# ── Phase 6 — AI demand forecast (HITL) ──────────────────────────────────────


class ForecastRow(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    item_id: UUID
    item_code: str = ""
    item_name_en: str = ""
    window_days: int
    total_out: int
    avg_daily_use: float
    on_hand: int
    lead_time_days: int
    suggested_order_qty: int
    rationale: Optional[str] = None
    status: str
    requisition_id: Optional[UUID] = None
    created_at: datetime


class ForecastGenerateResponse(BaseModel):
    """Result of a forecast run — an AI briefing + the gated suggestions."""

    generated: int
    briefing: str
    forecasts: list[ForecastRow]
