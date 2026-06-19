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
