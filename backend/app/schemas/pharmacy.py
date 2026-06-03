"""Pydantic schemas for the pharmacy portal MVP wire contract.

These schemas back the new lane-grouped queue, the guided dispensing
workflow, the auto-invoice + token returned on completion, and the
patient-facing order tracking screen. They are intentionally separate
from the legacy :mod:`app.schemas.prescription` schemas — the legacy
flat queue is still reachable at ``GET /api/pharmacy/queue`` for any
client that hasn't migrated, while everything new lives under
``/api/pharmacy/queue/lanes`` and ``/api/pharmacy/orders/*``.

Numeric conventions
-------------------
- Money is exposed as rupees (``float``, e.g. ``135.50``) — the same
  convention :mod:`app.schemas.invoice` uses. Internally the catalogue
  stores ``mrp_paise`` (Integer) — the service layer converts.
- Time deltas are seconds (``int``) for SLA / ETA fields.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


# ── Queue / lanes ─────────────────────────────────────────────────────────


class OrderCard(BaseModel):
    """Compact summary of one order as it appears on a lane card."""

    model_config = ConfigDict(from_attributes=True)

    fulfillment_id: UUID
    prescription_id: UUID
    # Patient + clinician names are denormalised onto the card so the
    # queue render doesn't need a second round-trip per row.
    patient_name: str
    doctor_name: Optional[str] = None
    hospital_name: Optional[str] = None
    lane: Literal["p1", "p2", "p3"]
    is_emergency: bool = False
    priority_score: int
    status: str                               # FulfillmentStatus value
    validation_status: str                    # ValidationStatus value
    item_count: int
    # Seconds since the order entered the queue. Frontend renders this as
    # the live "12 min ago" counter; recomputed on every poll.
    elapsed_seconds: int
    sla_target_seconds: int
    # True when ``elapsed_seconds > sla_target_seconds`` — card turns red.
    sla_breached: bool
    patient_flags: list[str] = Field(default_factory=list)
    flagged_reason: Optional[str] = None
    queued_at: Optional[datetime] = None


class LaneBucket(BaseModel):
    """One priority lane's slice of the queue."""

    lane: Literal["p1", "p2", "p3"]
    label_en: str
    label_hi: str
    sla_target_seconds: int
    color_hex: str
    orders: list[OrderCard]


class LaneQueueResponse(BaseModel):
    """Top-level payload for ``GET /api/pharmacy/queue/lanes``."""

    p1: LaneBucket
    p2: LaneBucket
    p3: LaneBucket
    # True when at least one P1 order is active — drives the dashboard's
    # red pulsing banner. Aggregated here so the frontend doesn't have to
    # walk the orders list.
    has_emergency: bool
    polled_at: datetime


# ── Order detail (dispensing screen) ──────────────────────────────────────


class OrderItemDetail(BaseModel):
    """One prescribed item with its FEFO-picked batch suggestion."""

    model_config = ConfigDict(from_attributes=True)

    item_id: UUID
    drug_id: Optional[UUID] = None        # null when item didn't match any catalogue row
    drug_code: Optional[str] = None
    drug_name: str
    generic_name: Optional[str] = None
    strength: str
    form: str
    dosage: str                            # from Rx ("1 tab")
    frequency: str                         # "OD" / "BD"
    duration_days: Optional[int] = None
    quantity: int                          # dispensed qty
    mrp_paise: int

    # FEFO-picked batch — null when no in-stock active batch exists at
    # this hospital (the dispensing screen surfaces this as "needs sub").
    batch_id: Optional[UUID] = None
    batch_number: Optional[str] = None
    batch_expiry: Optional[date] = None
    batch_quantity_available: Optional[int] = None
    # True when the batch's expiry is within 30 days — UI shows a yellow
    # "near expiry — confirm" warning.
    near_expiry: bool = False

    # Per-item verification state. Lives on the response so the same
    # endpoint serves both initial load and post-verify refresh.
    verified: bool = False
    verified_at: Optional[datetime] = None


class OrderDetail(BaseModel):
    """Everything the dispensing screen needs in one round-trip."""

    model_config = ConfigDict(from_attributes=True)

    fulfillment_id: UUID
    prescription_id: UUID
    patient_id: UUID
    patient_name: str
    doctor_name: Optional[str] = None
    hospital_id: Optional[UUID] = None
    hospital_name: Optional[str] = None
    lane: Literal["p1", "p2", "p3"]
    is_emergency: bool
    status: str
    validation_status: str
    validation_findings: list[dict] = Field(default_factory=list)
    flagged_reason: Optional[str] = None
    senior_review_required: bool = False
    queued_at: Optional[datetime] = None
    picked_at: Optional[datetime] = None
    sla_target_seconds: int
    items: list[OrderItemDetail]


# ── Verify / complete / cancel ────────────────────────────────────────────


class VerifyItemRequest(BaseModel):
    """Scan-verify request body sent from the dispensing screen.

    Either ``barcode`` or ``drug_code`` must be supplied. We accept both
    so the same endpoint works whether the pharmacist scanned a
    manufacturer EAN-13 box or typed the internal SKU.
    """

    item_id: UUID
    barcode: Optional[str] = None
    drug_code: Optional[str] = None
    # Optional batch override — when set, skips the FEFO auto-pick. Used
    # for the senior-pharmacist FEFO override path (out of scope for B2
    # but the field is reserved so we don't break the wire shape later).
    batch_id_override: Optional[UUID] = None


class VerifyItemResponse(BaseModel):
    """Result of one scan-verify attempt."""

    matched: bool
    # When matched=False, message_en / message_hi explain why ("Wrong
    # item — expected Metformin 500mg") so the dispensing UI can render
    # the red alert verbatim without an LLM round-trip.
    message_en: Optional[str] = None
    message_hi: Optional[str] = None
    # When matched=True, item is the refreshed detail (with batch + qty)
    # so the frontend doesn't need a second fetch.
    item: Optional[OrderItemDetail] = None


class CancelOrderRequest(BaseModel):
    reason: str = Field(..., min_length=3, max_length=500)


# ── Invoice + token returned on complete ──────────────────────────────────


class InvoiceLineSummary(BaseModel):
    """Shortened line-item view used in the complete-order response."""

    model_config = ConfigDict(from_attributes=True)

    description: str
    quantity: int
    unit_price: int  # paise
    discount: int = 0  # paise
    tax: int = 0       # paise
    total: int         # paise


class InvoicePreview(BaseModel):
    """Auto-generated invoice summary returned on order completion."""

    model_config = ConfigDict(from_attributes=True)

    invoice_id: UUID
    invoice_number: str
    subtotal: int               # paise
    discount: int               # paise
    tax: int                    # GST total, paise
    total: int                  # net payable, paise
    line_items: list[InvoiceLineSummary] = Field(default_factory=list)


class TokenPreview(BaseModel):
    """Auto-assigned pickup token returned on order completion."""

    model_config = ConfigDict(from_attributes=True)

    token_id: UUID
    token_code: str             # "OPD-3-047"
    counter_label_en: str
    counter_label_hi: Optional[str] = None
    daily_sequence: int


class CompleteOrderResponse(BaseModel):
    """Payload returned by ``POST /api/pharmacy/orders/{id}/complete``."""

    fulfillment_id: UUID
    status: str                 # "ready"
    ready_at: datetime
    invoice: InvoicePreview
    token: TokenPreview


# ── Patient-facing tracking ───────────────────────────────────────────────


class TrackingEvent(BaseModel):
    """One stop on the patient's order-status stepper."""

    step: Literal["received", "validated", "preparing", "ready", "delivered"]
    label_en: str
    label_hi: str
    timestamp: Optional[datetime] = None
    is_current: bool = False
    is_complete: bool = False


# ── B3 — validation pipeline + emergency fast-track ──────────────────────


class ValidationFinding(BaseModel):
    """One row in the dispense-screen's check-by-check list."""

    step: Literal[
        "schema", "drug_master", "safe_quantity",
        "duplicate", "drug_interaction", "patient",
    ]
    result: Literal["pass", "warn", "fail"]
    title_en: str
    title_hi: str
    message_en: str
    message_hi: str
    # Severity is populated only on drug_interaction + critical schema fails.
    severity: Optional[Literal["low", "moderate", "high", "critical"]] = None


class ValidationRunResponse(BaseModel):
    """Payload returned by ``POST /api/pharmacy/orders/{id}/validate``."""

    fulfillment_id: UUID
    validation_status: Literal["passed", "warned", "flagged", "invalid"]
    senior_review_required: bool
    flagged_reason: Optional[str] = None
    findings: list[ValidationFinding]


class EmergencyOrderItem(BaseModel):
    """One drug on an emergency order — keyed by catalogue ``drug_code``."""

    drug_code: str = Field(..., min_length=2, max_length=40)
    quantity: int = Field(..., gt=0, le=999)
    dosage: str = Field(default="1 unit", max_length=80)
    frequency: str = Field(default="SOS", max_length=20)
    duration_days: int = Field(default=1, ge=1, le=180)
    instructions: Optional[str] = Field(default=None, max_length=200)


class EmergencyOrderRequest(BaseModel):
    """Payload for ``POST /api/pharmacy/orders/emergency``.

    Creates a P1 fast-track order. ``patient_id`` and ``hospital_id``
    are required; ``doctor_id`` is optional — when null the service
    attributes the order to any active doctor at the hospital.
    """

    patient_id: UUID
    hospital_id: UUID
    doctor_id: Optional[UUID] = None
    note: Optional[str] = Field(default=None, max_length=400)
    items: list[EmergencyOrderItem] = Field(..., min_length=1, max_length=12)


# ── B4 — Inventory / Substitution / Counter Display / Audit ──────────────


class InventorySummary(BaseModel):
    sku_count: int
    low_stock: int
    near_expiry: int
    out_of_stock: int
    pending_purchase_requests: int


class InventoryAlert(BaseModel):
    kind: Literal["out_of_stock", "near_expiry", "low_stock"]
    drug_id: str
    drug_code: str
    name_en: str
    name_hi: Optional[str] = None
    strength: str
    available_qty: int
    reorder_point: int
    expiry_date: Optional[str] = None
    days_to_expiry: Optional[int] = None
    batch_number: Optional[str] = None
    actions: list[str] = Field(default_factory=list)


class InventoryRow(BaseModel):
    drug_id: str
    drug_code: str
    name_en: str
    name_hi: Optional[str] = None
    generic_name: str
    strength: str
    form: str
    available_qty: int
    reserved_qty: int
    reorder_point: int
    earliest_expiry: Optional[str] = None
    status: Literal["ok", "low", "expiring", "out_of_stock"]


class SubstitutionSuggestion(BaseModel):
    drug_id: str
    drug_code: str
    name_en: str
    name_hi: Optional[str] = None
    generic_name: str
    brand_name: Optional[str] = None
    strength: str
    available_qty: int
    covers_required_qty: bool
    mrp_paise: int
    price_delta_inr: float
    sub_type: Literal["generic", "therapeutic", "brand"]
    bioequivalent: bool
    doctor_review_required: bool


class ProposeSubstitutionRequest(BaseModel):
    prescription_item_id: UUID
    substitute_drug_id: UUID
    reason: Optional[str] = Field(default=None, max_length=400)


class SubstitutionDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    fulfillment_id: UUID
    prescription_item_id: Optional[UUID] = None
    original_drug_id: UUID
    substitute_drug_id: UUID
    original_drug_name: Optional[str] = None
    substitute_drug_name: Optional[str] = None
    sub_type: str
    status: str
    reason: Optional[str] = None
    doctor_review_required: bool
    proposed_by: Optional[UUID] = None
    approved_by: Optional[UUID] = None
    approved_at: Optional[datetime] = None
    created_at: Optional[datetime] = None


class PurchaseRequestCreate(BaseModel):
    drug_id: UUID
    hospital_id: UUID
    quantity_requested: int = Field(..., gt=0, le=10000)
    reason: Optional[str] = Field(default=None, max_length=400)


class PurchaseRequestDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)
    id: UUID
    drug_id: UUID
    drug_code: str
    drug_name_en: str
    drug_name_hi: Optional[str] = None
    hospital_id: UUID
    quantity_requested: int
    trigger: str
    status: str
    reason: Optional[str] = None
    notes: Optional[str] = None
    raised_at: datetime
    raised_by: Optional[UUID] = None
    approved_at: Optional[datetime] = None
    approved_by: Optional[UUID] = None


class CounterDisplayCounter(BaseModel):
    counter_id: str
    counter_number: int
    lane: str
    label_en: str
    label_hi: Optional[str] = None
    now_calling: Optional[str] = None
    waiting: list[str] = Field(default_factory=list)
    recently_served: list[str] = Field(default_factory=list)


class CounterDisplayResponse(BaseModel):
    polled_at: datetime
    counters: list[CounterDisplayCounter]


class AuditLogEntry(BaseModel):
    id: str
    timestamp: datetime
    user_id: Optional[str] = None
    user_email: Optional[str] = None
    action: str
    resource_type: str
    resource_id: Optional[str] = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class AuditLogPage(BaseModel):
    rows: list[AuditLogEntry]
    total: int
    page: int
    size: int


class PatientTrackingResponse(BaseModel):
    """Live order-tracking payload polled every 5 s by the patient screen."""

    fulfillment_id: UUID
    status: str
    is_emergency: bool
    item_summaries: list[str] = Field(default_factory=list)  # ["Metformin 500mg", ...]
    timeline: list[TrackingEvent]
    # Minutes until READY. Null once status >= ready.
    eta_minutes: Optional[int] = None
    # Populated when status >= ready. Counter label is bilingual.
    token_code: Optional[str] = None
    counter_label_en: Optional[str] = None
    counter_label_hi: Optional[str] = None
    # Invoice summary populated once generated (status >= quality_check).
    invoice_total: Optional[int] = None  # paise
    invoice_id: Optional[UUID] = None
