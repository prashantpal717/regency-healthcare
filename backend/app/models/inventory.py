"""Inventory batches — physical stock of a drug at a hospital pharmacy.

One :class:`InventoryBatch` represents one manufacturer batch of one
drug at one hospital, with its own expiry date and quantity. A single
``DrugMaster`` row can have many ``InventoryBatch`` rows in flight at
the same time — that's how FEFO (First Expiry First Out) works:
during dispensing the pharmacy service picks the active batch with
the earliest ``expiry_date`` first.

Stock arithmetic
----------------
::

    available_for_dispensing = quantity_available - quantity_reserved

``quantity_reserved`` is incremented when a prescription is validated
into the queue (so two pharmacists can't double-dispense the last
strip), and decremented either when the order is dispensed or when
it's cancelled. The reservation logic lives in the pharmacy service
so the model stays a dumb data row.

Statuses
--------
::

    active   — usable stock
    expired  — past expiry_date, blocked by the validation engine
    recalled — vendor recall, blocked + flagged
    consumed — quantity_available reached 0; kept for audit history

The ``status`` column lets the inventory dashboard filter without
recomputing from ``quantity_available + expiry_date`` every query.
"""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime
from typing import Optional

from sqlalchemy import (
    Date,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, TimestampMixin


class BatchStatus(str, enum.Enum):
    """Physical state of a batch — drives the validator's stock-pick filter."""

    active = "active"
    expired = "expired"
    recalled = "recalled"
    consumed = "consumed"


class InventoryBatch(Base, TimestampMixin):
    """One manufacturer batch of one drug at one hospital."""

    __tablename__ = "inventory_batches"
    __table_args__ = (
        # A given (drug, hospital, batch_number) is unique — protects
        # against double-GRN of the same physical box.
        UniqueConstraint(
            "drug_id", "hospital_id", "batch_number",
            name="uq_inventory_batches_drug_hospital_batch",
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    drug_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("drug_master.id"),
        nullable=False,
        index=True,
    )
    hospital_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("hospitals.id"),
        nullable=False,
        index=True,
    )

    # As printed on the manufacturer box; ~10-20 chars typical.
    batch_number: Mapped[str] = mapped_column(String(40), nullable=False)
    mfg_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    # Indexed because the FEFO pick query orders by this column on every
    # validated prescription — needs to be cheap.
    expiry_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)

    # Physical count + reservation count. Both are non-negative integers
    # of the smallest dispensable unit (tablets, ml, drops, etc. depending
    # on the drug's `form`).
    quantity_available: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    quantity_reserved: Mapped[int] = mapped_column(Integer, nullable=False, default=0)

    # Cost (what the hospital paid the vendor) and MRP at receipt time.
    # Stored in paise. Cost is for margin reporting; MRP can drift between
    # batches if the manufacturer raises the price, so it lives here, not
    # only on drug_master.
    cost_price_paise: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    mrp_paise: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)

    status: Mapped[BatchStatus] = mapped_column(
        SAEnum(BatchStatus, name="batchstatus", native_enum=False),
        nullable=False,
        default=BatchStatus.active,
    )

    # Lightweight vendor reference. Full vendor master is Phase 2 (the
    # MVP doesn't ship vendor / PO management — see spec §Out of Scope).
    vendor_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
