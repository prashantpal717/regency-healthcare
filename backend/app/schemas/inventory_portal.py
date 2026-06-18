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
