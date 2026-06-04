"""Lab order models — the order header and its per-test line items.

The :class:`LabOrder` is the lab portal's equivalent of the prescription
+ fulfillment pair in pharmacy: it is the unit of work that flows through
the lab pipeline (ordered → collected → received → in_progress →
validated → released). It is created by a doctor from the clinical canvas
or by the front desk for a walk-in.

Each ordered test is a :class:`LabOrderItem`. The item — not the header —
carries the SLA / TAT timestamps, because a single order may mix a STAT
electrolyte panel with a routine lipid profile, each with its own
turnaround clock. This mirrors the pharmacy fulfillment timer pattern
(``queued_at`` … ``ready_at``) one level deeper.

Billing bridge: on release the lab service posts one ``charge`` per billed
item to the order's ``account_id`` (``charges.source = "lab"``), priced
through the test's ``tariff_id``. Money stays integer paise end-to-end.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    Integer,
    String,
    Text,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin


class LabOrderPriority(str, enum.Enum):
    """Drives the turnaround SLA and worklist ordering.

    - ``routine`` — standard outpatient turnaround.
    - ``urgent``  — expedited (ward / pre-op).
    - ``stat``    — immediate, fast-tracked with an alert (ICU / ER).
    """

    routine = "routine"
    urgent = "urgent"
    stat = "stat"


class LabOrderStatus(str, enum.Enum):
    """Order-header lifecycle (the coarse state shown on worklists)."""

    ordered = "ordered"          # created, awaiting specimen collection
    collected = "collected"      # at least one specimen drawn + barcoded
    received = "received"        # accessioned into the lab
    in_progress = "in_progress"  # on an analyzer / being processed
    validated = "validated"      # pathologist signed out
    released = "released"        # report published to patient + doctor
    cancelled = "cancelled"


class LabOrderItemStatus(str, enum.Enum):
    """Per-test lifecycle — finer-grained than the header status."""

    ordered = "ordered"
    collected = "collected"
    received = "received"
    in_progress = "in_progress"
    resulted = "resulted"        # raw result captured, pending validation
    validated = "validated"
    released = "released"
    cancelled = "cancelled"
    rejected = "rejected"        # specimen rejected — needs recollection
    referred = "referred"        # sent out to an external/referral lab (L3-C)


class LabOrder(Base, TimestampMixin):
    """One lab order for one patient — a container of ordered tests."""

    __tablename__ = "lab_orders"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("patients.id"),
        nullable=False,
        index=True,
    )
    encounter_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("encounters.id"),
        nullable=True,
    )
    ordered_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("doctors.id"),
        nullable=True,
    )
    hospital_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("hospitals.id"),
        nullable=True,
        index=True,
    )
    # Billing account this order's charges accrue to. Null until the lab
    # service resolves/opens one at release time (walk-in path).
    account_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("billing_accounts.id"),
        nullable=True,
    )

    priority: Mapped[LabOrderPriority] = mapped_column(
        SAEnum(LabOrderPriority, name="laborderpriority", native_enum=False),
        nullable=False,
        default=LabOrderPriority.routine,
        index=True,
    )
    status: Mapped[LabOrderStatus] = mapped_column(
        SAEnum(LabOrderStatus, name="laborderstatus", native_enum=False),
        nullable=False,
        default=LabOrderStatus.ordered,
        index=True,
    )
    clinical_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Whether the patient's fasting requirement was confirmed at collection.
    fasting_confirmed: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    # Where the specimen is collected: "lab" (default) or "home" (L3-C).
    collection_type: Mapped[str] = mapped_column(
        String(10), nullable=False, default="lab"
    )
    home_address: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Requested home-collection slot (phlebotomy worklist).
    scheduled_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # User (any role) who created the order — doctor or front-desk staff.
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("users.id"),
        nullable=True,
    )

    items: Mapped[list[LabOrderItem]] = relationship(
        "LabOrderItem", back_populates="order", lazy="noload"
    )


class LabOrderItem(Base, TimestampMixin):
    """One ordered test on a lab order — carries the SLA / TAT clock."""

    __tablename__ = "lab_order_items"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    order_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("lab_orders.id"),
        nullable=False,
        index=True,
    )
    test_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("test_catalog.id"),
        nullable=False,
        index=True,
    )
    status: Mapped[LabOrderItemStatus] = mapped_column(
        SAEnum(LabOrderItemStatus, name="laborderitemstatus", native_enum=False),
        nullable=False,
        default=LabOrderItemStatus.ordered,
        index=True,
    )

    # SLA target derived from the test's tat_minutes × priority multiplier,
    # stored at order time so the worklist breach query stays cheap.
    sla_target_seconds: Mapped[int] = mapped_column(
        Integer, nullable=False, default=7200
    )
    # Lifecycle timestamps (the TAT clock). Mirror the pharmacy fulfillment
    # timer pattern. Null until the item reaches that state.
    queued_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    collected_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    received_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    result_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    validated_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    released_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # Total collection→release turnaround in seconds, computed on release.
    tat_seconds: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # External lab this test was sent out to (L3-C send-out); null = in-house.
    referred_to: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)

    order: Mapped[LabOrder] = relationship(
        "LabOrder", back_populates="items", lazy="noload"
    )
