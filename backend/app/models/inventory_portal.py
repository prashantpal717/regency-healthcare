"""Inventory portal — general (non-drug) supply chain catalogue & stock.

This is the data foundation for the **Inventory** portal, which manages
*non-pharmaceutical* hospital supplies: consumables, surgical items,
equipment/assets, lab reagents, linen, PPE, instruments, implants and
stationery. Drug stock stays owned by the Pharmacy portal
(:mod:`app.models.inventory` / :mod:`app.models.drug`) — this module
deliberately does **not** touch it.

Three tables, with the **batch as the atomic unit** (the recall- and
FEFO-friendly design every serious hospital inventory system uses):

``InventoryItem``
    The SKU master — one row per distinct stock-keeping item, shared
    across all locations (like ``drug_master``). Carries identity
    (``item_code`` / ``barcode``), bilingual names, classification
    (``category``), unit of measure, reorder thresholds (reorder / min /
    max / par), ABC class, tax (``hsn_code`` / ``gst_rate``), and
    handling flags (``is_cold_chain`` / ``is_controlled`` /
    ``track_expiry``). Read by the dashboard, alerts engine and search.

``Store``
    A physical stocking location *within one hospital* — the central
    store, a sub-store, a ward store, or a department store. Self-
    referential (``parent_store_id``) so sub-stores nest under the
    central store. This is how multi-location (Kanpur / Lucknow /
    Gorakhpur) scoping works: every store carries ``hospital_id`` and
    every batch lives in exactly one store.

``SupplyBatch``
    One physical lot of one item in one store, with its own
    ``batch_number`` + ``expiry_date`` + quantity. The atomic stock row.
    On-hand for an item in a store = ``SUM(quantity_available)`` over its
    active batches; FEFO picks the earliest-expiry active batch first.
    Non-expiring items (e.g. equipment) carry a single batch with
    ``expiry_date = NULL``.

Stock arithmetic (mirrors the pharmacy ``InventoryBatch`` contract)::

    available = quantity_available - quantity_reserved

``quantity_reserved`` is held by indents/transfers (Phase 3) so two
store-keepers can't issue the same last unit; the reservation logic
lives in the service layer, keeping these rows dumb.
"""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum as SAEnum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, TimestampMixin


class ItemCategory(str, enum.Enum):
    """High-level classification of a supply item.

    Drives dashboard grouping, faceted filtering, and which downstream
    workflows apply (e.g. ``equipment`` rarely expires, ``reagent`` is
    usually cold-chain). Stored as VARCHAR (``native_enum=False``) so new
    categories need no migration.
    """

    consumable = "consumable"
    surgical = "surgical"
    equipment = "equipment"
    reagent = "reagent"
    linen = "linen"
    ppe = "ppe"
    instrument = "instrument"
    implant = "implant"
    stationery = "stationery"
    other = "other"


class UnitOfMeasure(str, enum.Enum):
    """The smallest stock-keeping unit an item is counted in."""

    piece = "piece"
    box = "box"
    pack = "pack"
    strip = "strip"
    bottle = "bottle"
    vial = "vial"
    pair = "pair"
    roll = "roll"
    metre = "metre"
    litre = "litre"
    kg = "kg"
    gram = "gram"
    set = "set"
    dozen = "dozen"
    other = "other"


class ItemStatus(str, enum.Enum):
    """Soft lifecycle of an item master row."""

    active = "active"
    inactive = "inactive"


class StoreType(str, enum.Enum):
    """Kind of stocking location, top of the store hierarchy downward."""

    central = "central"
    sub_store = "sub_store"
    ward = "ward"
    department = "department"


class SupplyBatchStatus(str, enum.Enum):
    """Physical state of a batch — drives the stock-visibility filters.

    ::

        active      — usable stock
        quarantined — held pending QA (e.g. cold-chain excursion); blocked
        expired     — past expiry_date; blocked
        recalled    — vendor/regulatory recall; blocked + flagged
        consumed    — quantity_available reached 0; kept for audit history
    """

    active = "active"
    quarantined = "quarantined"
    expired = "expired"
    recalled = "recalled"
    consumed = "consumed"


class InventoryItem(Base, TimestampMixin):
    """One row per distinct non-drug stock-keeping item (the SKU master)."""

    __tablename__ = "inventory_items"
    __table_args__ = (
        UniqueConstraint("item_code", name="uq_inventory_items_code"),
        UniqueConstraint("barcode", name="uq_inventory_items_barcode"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    # Stable internal SKU, e.g. "RH-GLOVE-L-NITRILE". Printed as the
    # barcode on the bin for scan-verify at receiving / picking.
    item_code: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    # Printed barcode payload (GS1/EAN or internal). Distinct from
    # item_code so a single item can carry multiple formats over time.
    barcode: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    # Bilingual display names for label + UI rendering (i18n parity).
    name_en: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    name_hi: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)

    category: Mapped[ItemCategory] = mapped_column(
        SAEnum(ItemCategory, name="itemcategory", native_enum=False),
        nullable=False,
        index=True,
    )
    uom: Mapped[UnitOfMeasure] = mapped_column(
        SAEnum(UnitOfMeasure, name="unitofmeasure", native_enum=False),
        nullable=False,
        default=UnitOfMeasure.piece,
    )
    # Units contained in one purchase pack (e.g. a box of 100 gloves → 100).
    pack_size: Mapped[int] = mapped_column(Integer, nullable=False, default=1)

    # Tax — HSN code + GST slab (0/5/12/18). Stored for GRN/PO costing.
    hsn_code: Mapped[Optional[str]] = mapped_column(String(12), nullable=True)
    gst_rate: Mapped[int] = mapped_column(Integer, nullable=False, default=12)

    # Replenishment thresholds (all in UoM units). reorder_point triggers
    # low-stock alerts; min/max/par drive auto-reorder suggestions later.
    reorder_point: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    min_stock: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    max_stock: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    par_level: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    # ABC velocity class ('A'/'B'/'C'); set by a scheduled job later. Drives
    # alert priority + cycle-count frequency. Nullable until classified.
    abc_class: Mapped[Optional[str]] = mapped_column(String(1), nullable=True)

    # Handling flags. cold_chain → temperature excursion workflow (Phase 5);
    # controlled → register/audit workflow; track_expiry False for durable
    # equipment that never expires (single NULL-expiry batch).
    is_cold_chain: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_controlled: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    track_expiry: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    # Indicative unit cost in paise (per CLAUDE.md money-as-integer rule);
    # batch rows carry the actual paid cost at receipt time.
    default_cost_paise: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    manufacturer: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    description_en: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    status: Mapped[ItemStatus] = mapped_column(
        SAEnum(ItemStatus, name="itemstatus", native_enum=False),
        nullable=False,
        default=ItemStatus.active,
    )


class Store(Base, TimestampMixin):
    """A physical stocking location inside one hospital.

    The store hierarchy (central → sub-store → ward) is modelled with the
    self-referential ``parent_store_id``. ``hospital_id`` is the multi-
    location scoping key — queries filter on it so Kanpur staff never see
    Lucknow stock.
    """

    __tablename__ = "inventory_stores"
    __table_args__ = (
        UniqueConstraint("hospital_id", "code", name="uq_inventory_stores_hospital_code"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    hospital_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("hospitals.id"),
        nullable=False,
        index=True,
    )
    code: Mapped[str] = mapped_column(String(40), nullable=False)
    name_en: Mapped[str] = mapped_column(String(120), nullable=False)
    name_hi: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    store_type: Mapped[StoreType] = mapped_column(
        SAEnum(StoreType, name="storetype", native_enum=False),
        nullable=False,
        default=StoreType.central,
    )
    # Self-reference: sub-stores / ward stores nest under the central store.
    parent_store_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("inventory_stores.id"),
        nullable=True,
        index=True,
    )
    location_desc: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class SupplyBatch(Base, TimestampMixin):
    """One physical lot of one item in one store — the atomic stock row."""

    __tablename__ = "inventory_supply_batches"
    __table_args__ = (
        # A given (item, store, batch_number) is unique — guards against
        # double-receiving the same physical lot into the same store.
        UniqueConstraint(
            "item_id", "store_id", "batch_number",
            name="uq_inventory_supply_batches_item_store_batch",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    item_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("inventory_items.id"),
        nullable=False,
        index=True,
    )
    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("inventory_stores.id"),
        nullable=False,
        index=True,
    )

    # As printed on the supplier carton. "NA" for non-expiring durables.
    batch_number: Mapped[str] = mapped_column(String(40), nullable=False)
    mfg_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    # Indexed — the FEFO pick and near-expiry alert queries both order by
    # this column. Nullable for items where track_expiry is False.
    expiry_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True, index=True)

    quantity_available: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    quantity_reserved: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # Cost actually paid + MRP at receipt, in paise. Cost drives stock
    # valuation + margin reporting; both can drift between batches.
    cost_price_paise: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    mrp_paise: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    status: Mapped[SupplyBatchStatus] = mapped_column(
        SAEnum(SupplyBatchStatus, name="supplybatchstatus", native_enum=False),
        nullable=False,
        default=SupplyBatchStatus.active,
    )

    # Lightweight vendor reference. Full vendor master + GRN linkage lands
    # in Phase 2; until then GRN-lite stamps the supplier name here.
    vendor_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


# ── Phase 2 — Vendors + Goods Receipt (inbound supply chain) ──────────────────


class GoodsReceiptStatus(str, enum.Enum):
    """State of a goods-receipt note."""

    received = "received"
    cancelled = "cancelled"


class Vendor(Base, TimestampMixin):
    """A supplier the hospital procures non-drug supplies from.

    Shared across locations (like the item master). Carries the India-
    specific tax / licensing identifiers (``gstin``, ``drug_license_no``)
    and the GS1 ``gln`` so receiving can reconcile scanned GS1 payloads to
    a known trading partner. ``lead_time_days`` feeds reorder suggestions
    in later phases.
    """

    __tablename__ = "inventory_vendors"
    __table_args__ = (
        UniqueConstraint("code", name="uq_inventory_vendors_code"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    code: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    name_en: Mapped[str] = mapped_column(String(160), nullable=False, index=True)
    name_hi: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)

    # GSTIN (15 chars) + drug/wholesale licence. GLN is the GS1 location id.
    gstin: Mapped[Optional[str]] = mapped_column(String(15), nullable=True)
    drug_license_no: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    gln: Mapped[Optional[str]] = mapped_column(String(13), nullable=True)

    contact_person: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    phone: Mapped[Optional[str]] = mapped_column(String(15), nullable=True)
    email: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    address: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    lead_time_days: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class GoodsReceipt(Base, TimestampMixin):
    """Header for one goods-receipt note (GRN) — a delivery into one store.

    Receiving a GRN is what *creates stock*: each :class:`GoodsReceiptLine`
    upserts a :class:`SupplyBatch` in the destination store. The header
    captures the supplier, invoice reference, who received it and when.
    """

    __tablename__ = "inventory_goods_receipts"
    __table_args__ = (
        UniqueConstraint("grn_number", name="uq_inventory_goods_receipts_number"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    # Human-facing serial, e.g. "GRN-2026-000042". Unique + indexed.
    grn_number: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    hospital_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("hospitals.id"),
        nullable=False,
        index=True,
    )
    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("inventory_stores.id"),
        nullable=False,
        index=True,
    )
    vendor_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("inventory_vendors.id"),
        nullable=True,
        index=True,
    )
    # Phase 4: when a receipt fulfils a purchase order, bumps PO line
    # received quantities + recomputes PO status. NULL for direct receipts.
    po_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("inventory_purchase_orders.id"),
        nullable=True,
        index=True,
    )

    invoice_number: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    invoice_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)

    status: Mapped[GoodsReceiptStatus] = mapped_column(
        SAEnum(GoodsReceiptStatus, name="goodsreceiptstatus", native_enum=False),
        nullable=False,
        default=GoodsReceiptStatus.received,
    )
    # Denormalised total (Σ line qty × cost) in paise — cheap dashboarding.
    total_value_paise: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    received_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class GoodsReceiptLine(Base, TimestampMixin):
    """One received line of a GRN → upserts exactly one supply batch."""

    __tablename__ = "inventory_goods_receipt_lines"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    grn_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("inventory_goods_receipts.id"),
        nullable=False,
        index=True,
    )
    item_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("inventory_items.id"),
        nullable=False,
        index=True,
    )
    batch_number: Mapped[str] = mapped_column(String(40), nullable=False)
    mfg_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    expiry_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    cost_price_paise: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    mrp_paise: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # Link to the batch this line created or topped up (for traceability).
    supply_batch_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("inventory_supply_batches.id"),
        nullable=True,
    )


# ── Phase 3 — Indents (requisition → issue) + cycle counting ──────────────────


class IndentStatus(str, enum.Enum):
    """Lifecycle of a stock requisition between two stores.

    ::

        pending   — raised by the requesting store, awaiting approval
        approved  — approver set the approved quantities (SoD: ≠ raiser)
        issued    — stock moved (FEFO) from source → requesting store
        cancelled — withdrawn by the requester before issue
        rejected  — declined by the approver
    """

    pending = "pending"
    approved = "approved"
    issued = "issued"
    cancelled = "cancelled"
    rejected = "rejected"


class IndentPriority(str, enum.Enum):
    """Urgency of a requisition — drives sort order on the approval board."""

    routine = "routine"
    urgent = "urgent"


class Indent(Base, TimestampMixin):
    """A stock requisition: the requesting store asks a source store for items.

    Issuing an approved indent moves stock FEFO from ``source_store`` into
    ``requesting_store`` — that movement *is* the inter-store transfer, with
    batch identity preserved across stores for recall traceability.
    """

    __tablename__ = "inventory_indents"
    __table_args__ = (
        UniqueConstraint("indent_number", name="uq_inventory_indents_number"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    indent_number: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    hospital_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("hospitals.id"),
        nullable=False,
        index=True,
    )
    # The store that needs stock (destination of the transfer).
    requesting_store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("inventory_stores.id"),
        nullable=False,
        index=True,
    )
    # The store fulfilling the request (source of the transfer).
    source_store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("inventory_stores.id"),
        nullable=False,
        index=True,
    )
    status: Mapped[IndentStatus] = mapped_column(
        SAEnum(IndentStatus, name="indentstatus", native_enum=False),
        nullable=False,
        default=IndentStatus.pending,
    )
    priority: Mapped[IndentPriority] = mapped_column(
        SAEnum(IndentPriority, name="indentpriority", native_enum=False),
        nullable=False,
        default=IndentPriority.routine,
    )

    # Separation of duties: raiser, approver and issuer are tracked distinctly.
    raised_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    approved_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    issued_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    issued_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class IndentLine(Base, TimestampMixin):
    """One requested item on an indent, with requested/approved/issued qty."""

    __tablename__ = "inventory_indent_lines"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    indent_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("inventory_indents.id"),
        nullable=False,
        index=True,
    )
    item_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("inventory_items.id"),
        nullable=False,
        index=True,
    )
    quantity_requested: Mapped[int] = mapped_column(Integer, nullable=False)
    # Set at approval; ``None`` until then. Issue uses approved (or requested).
    quantity_approved: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    quantity_issued: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class StockCountStatus(str, enum.Enum):
    """Lifecycle of a cycle count."""

    in_progress = "in_progress"
    completed = "completed"
    cancelled = "cancelled"


class StockCount(Base, TimestampMixin):
    """A cycle count of a store: snapshot system qty, enter counts, adjust.

    On completion each counted line writes its ``counted_qty`` back onto the
    batch and records the variance — every adjustment audited.
    """

    __tablename__ = "inventory_stock_counts"
    __table_args__ = (
        UniqueConstraint("count_number", name="uq_inventory_stock_counts_number"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    count_number: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    hospital_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("hospitals.id"),
        nullable=False,
        index=True,
    )
    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("inventory_stores.id"),
        nullable=False,
        index=True,
    )
    status: Mapped[StockCountStatus] = mapped_column(
        SAEnum(StockCountStatus, name="stockcountstatus", native_enum=False),
        nullable=False,
        default=StockCountStatus.in_progress,
    )
    counted_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class StockCountLine(Base, TimestampMixin):
    """One batch line in a cycle count: system vs counted, with variance."""

    __tablename__ = "inventory_stock_count_lines"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    count_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("inventory_stock_counts.id"),
        nullable=False,
        index=True,
    )
    batch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("inventory_supply_batches.id"),
        nullable=False,
        index=True,
    )
    item_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("inventory_items.id"),
        nullable=False,
    )
    # Snapshot of quantity_available when the count opened.
    system_qty: Mapped[int] = mapped_column(Integer, nullable=False)
    # Physical count entered by the counter; ``None`` until entered.
    counted_qty: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    variance: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    reason_code: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    # True once the count was completed and the adjustment written to stock.
    applied: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


# ── Phase 4 — Purchase requisitions → POs → returns ───────────────────────────


class RequisitionStatus(str, enum.Enum):
    """Lifecycle of a purchase requisition (intent to procure)."""

    pending = "pending"
    approved = "approved"
    rejected = "rejected"
    converted = "converted"  # turned into a purchase order


class PurchaseOrderStatus(str, enum.Enum):
    """Lifecycle of a purchase order to a vendor.

    ::

        draft              — created, not yet approved
        approved           — approved (SoD: approver ≠ raiser)
        sent               — issued to the vendor
        partially_received — some GRN lines received
        received           — fully received
        cancelled          — withdrawn
    """

    draft = "draft"
    approved = "approved"
    sent = "sent"
    partially_received = "partially_received"
    received = "received"
    cancelled = "cancelled"


class VendorReturnReason(str, enum.Enum):
    """Why stock is being returned to a vendor (debit note)."""

    damaged = "damaged"
    expired = "expired"
    recall = "recall"
    wrong_item = "wrong_item"
    excess = "excess"
    other = "other"


class PurchaseOrder(Base, TimestampMixin):
    """A purchase order issued to a vendor for delivery into a store."""

    __tablename__ = "inventory_purchase_orders"
    __table_args__ = (
        UniqueConstraint("po_number", name="uq_inventory_purchase_orders_number"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    po_number: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    hospital_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("hospitals.id"), nullable=False, index=True
    )
    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("inventory_stores.id"), nullable=False, index=True
    )
    vendor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("inventory_vendors.id"), nullable=False, index=True
    )
    status: Mapped[PurchaseOrderStatus] = mapped_column(
        SAEnum(PurchaseOrderStatus, name="purchaseorderstatus", native_enum=False),
        nullable=False,
        default=PurchaseOrderStatus.draft,
    )
    expected_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    total_value_paise: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    raised_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    approved_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    sent_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class PurchaseOrderLine(Base, TimestampMixin):
    """One ordered item on a PO, tracking ordered vs received quantity."""

    __tablename__ = "inventory_purchase_order_lines"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    po_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("inventory_purchase_orders.id"), nullable=False, index=True
    )
    item_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("inventory_items.id"), nullable=False, index=True
    )
    quantity_ordered: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity_received: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    unit_cost_paise: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)


class PurchaseRequisition(Base, TimestampMixin):
    """An intent to procure, raised before a PO exists (approve → convert)."""

    __tablename__ = "inventory_purchase_requisitions"
    __table_args__ = (
        UniqueConstraint("requisition_number", name="uq_inventory_purchase_requisitions_number"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    requisition_number: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    hospital_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("hospitals.id"), nullable=False, index=True
    )
    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("inventory_stores.id"), nullable=False, index=True
    )
    status: Mapped[RequisitionStatus] = mapped_column(
        SAEnum(RequisitionStatus, name="requisitionstatus", native_enum=False),
        nullable=False,
        default=RequisitionStatus.pending,
    )
    raised_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    approved_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # Set when the requisition is converted into a purchase order.
    po_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("inventory_purchase_orders.id"), nullable=True
    )
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class PurchaseRequisitionLine(Base, TimestampMixin):
    """One requested item + suggested vendor on a purchase requisition."""

    __tablename__ = "inventory_purchase_requisition_lines"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    requisition_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("inventory_purchase_requisitions.id"), nullable=False, index=True
    )
    item_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("inventory_items.id"), nullable=False, index=True
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    suggested_vendor_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("inventory_vendors.id"), nullable=True
    )


class VendorReturn(Base, TimestampMixin):
    """A return of stock to a vendor (debit note) — decrements batches FEFO."""

    __tablename__ = "inventory_vendor_returns"
    __table_args__ = (
        UniqueConstraint("return_number", name="uq_inventory_vendor_returns_number"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    return_number: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    hospital_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("hospitals.id"), nullable=False, index=True
    )
    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("inventory_stores.id"), nullable=False, index=True
    )
    vendor_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("inventory_vendors.id"), nullable=True, index=True
    )
    reason: Mapped[VendorReturnReason] = mapped_column(
        SAEnum(VendorReturnReason, name="vendorreturnreason", native_enum=False),
        nullable=False,
        default=VendorReturnReason.other,
    )
    total_value_paise: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class VendorReturnLine(Base, TimestampMixin):
    """One returned item line — optionally pinned to a specific batch."""

    __tablename__ = "inventory_vendor_return_lines"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    return_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("inventory_vendor_returns.id"), nullable=False, index=True
    )
    item_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("inventory_items.id"), nullable=False, index=True
    )
    batch_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("inventory_supply_batches.id"), nullable=True
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    unit_cost_paise: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)


# ── Phase 5 — compliance & safety (recall + cold-chain) ───────────────────────


class RecallClass(str, enum.Enum):
    """CDSCO recall classification (severity → completion-time expectation).

    ::

        class_i   — serious health risk / death (24–72h)
        class_ii  — temporary or reversible harm (≤10 days)
        class_iii — unlikely to cause harm, e.g. labelling (≤30 days)
    """

    class_i = "class_i"
    class_ii = "class_ii"
    class_iii = "class_iii"


class RecallStatus(str, enum.Enum):
    open = "open"
    closed = "closed"


class ColdChainBreach(str, enum.Enum):
    """Direction of a cold-chain temperature excursion (vaccines: +2–8°C)."""

    high = "high"   # above the upper bound (too warm)
    low = "low"     # below the lower bound (frozen)


class ExcursionStatus(str, enum.Enum):
    """Disposition of stock exposed to a cold-chain excursion.

    ``open`` quarantines the batch pending QA; ``released`` returns it to
    usable stock after review; ``discarded`` writes it off.
    """

    open = "open"
    released = "released"
    discarded = "discarded"


class RecallNotice(Base, TimestampMixin):
    """A recall of a manufacturer batch — quarantines matching stock.

    Raising a recall flips every matching :class:`SupplyBatch` (by item +
    ``batch_number``) to ``recalled`` across stores and snapshots how many
    batches / units were affected. The trace endpoint then answers "where
    did this batch go?" from GRN history + current locations.
    """

    __tablename__ = "inventory_recall_notices"
    __table_args__ = (
        UniqueConstraint("recall_number", name="uq_inventory_recall_notices_number"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    recall_number: Mapped[str] = mapped_column(String(30), nullable=False, index=True)
    # Nullable hospital_id → a group-wide recall across all locations.
    hospital_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("hospitals.id"), nullable=True, index=True
    )
    item_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("inventory_items.id"), nullable=True, index=True
    )
    batch_number: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    recall_class: Mapped[RecallClass] = mapped_column(
        SAEnum(RecallClass, name="recallclass", native_enum=False),
        nullable=False,
        default=RecallClass.class_ii,
    )
    status: Mapped[RecallStatus] = mapped_column(
        SAEnum(RecallStatus, name="recallstatus", native_enum=False),
        nullable=False,
        default=RecallStatus.open,
    )
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Snapshot of impact at recall time.
    affected_batch_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    affected_quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    initiated_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    closed_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class ColdChainExcursion(Base, TimestampMixin):
    """A cold-chain temperature excursion event for a store / batch.

    Potency loss from an excursion is irreversible, so a breach quarantines
    the affected batch (``status = open``) until a manual QA release; the
    register is the audit trail eVIN-style monitoring would feed.
    """

    __tablename__ = "inventory_cold_chain_excursions"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    hospital_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("hospitals.id"), nullable=False, index=True
    )
    store_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("inventory_stores.id"), nullable=False, index=True
    )
    item_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("inventory_items.id"), nullable=True
    )
    batch_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("inventory_supply_batches.id"), nullable=True, index=True
    )
    # Recorded temperature in °C (portable Float per CLAUDE.md).
    temperature_c: Mapped[float] = mapped_column(Float, nullable=False)
    breach_type: Mapped[ColdChainBreach] = mapped_column(
        SAEnum(ColdChainBreach, name="coldchainbreach", native_enum=False), nullable=False
    )
    duration_minutes: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    status: Mapped[ExcursionStatus] = mapped_column(
        SAEnum(ExcursionStatus, name="excursionstatus", native_enum=False),
        nullable=False,
        default=ExcursionStatus.open,
    )
    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    recorded_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


# ── Phase 6 — AI demand forecast (HITL) ───────────────────────────────────────


class ForecastStatus(str, enum.Enum):
    """HITL gate state for an AI demand-forecast suggestion.

    Forecasts are **suggestions only** — never auto-ordered (root CLAUDE.md
    rule #2). ``accepted`` raises a draft requisition for review; ``dismissed``
    discards the suggestion. Nothing mutates stock or procurement directly.
    """

    pending = "pending"
    accepted = "accepted"
    dismissed = "dismissed"


class DemandForecast(Base, TimestampMixin):
    """An AI-assisted reorder suggestion for one item, awaiting HITL review.

    The quantity is computed statistically from recent outflow; the LLM
    contributes a natural-language rationale. The row is a *proposal* —
    accepting it raises a draft requisition (it never orders on its own).
    """

    __tablename__ = "inventory_demand_forecasts"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    hospital_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("hospitals.id"), nullable=False, index=True
    )
    item_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("inventory_items.id"), nullable=False, index=True
    )
    window_days: Mapped[int] = mapped_column(Integer, nullable=False, default=90)
    total_out: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    avg_daily_use: Mapped[float] = mapped_column(Float, nullable=False, default=0.0)
    on_hand: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    lead_time_days: Mapped[int] = mapped_column(Integer, nullable=False, default=7)
    suggested_order_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rationale: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[ForecastStatus] = mapped_column(
        SAEnum(ForecastStatus, name="forecaststatus", native_enum=False),
        nullable=False,
        default=ForecastStatus.pending,
    )
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    decided_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    decided_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # Set when an accepted forecast is turned into a requisition.
    requisition_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("inventory_purchase_requisitions.id"),
        nullable=True,
    )
