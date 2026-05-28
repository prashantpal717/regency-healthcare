"""Pharmacy-workflow models — counters, tokens, substitutions, purchase requests.

This module collects the pharmacy portal's *workflow* tables. The drug
catalogue lives in :mod:`app.models.drug`; the physical stock lives in
:mod:`app.models.inventory`; the order itself extends the existing
:class:`app.models.prescription.PrescriptionFulfillment`.

What lives here
---------------

``PharmacyCounter``
    The physical service counters at each hospital pharmacy. One row per
    counter, scoped to a priority lane (P1 emergency, P2 IPD, P3 OPD).
    The token-display TV screen (F9) reads this table to know which
    counter to call which token from.

``PharmacyToken``
    A queue ticket issued when an order transitions to READY. Token
    codes follow the format ``{LANE}-{COUNTER}-{DAILY_SEQ}``
    (e.g. ``OPD-3-047``). One token per fulfillment; ``status`` tracks
    the patient's collection lifecycle.

``PrescriptionSubstitution``
    Logged drug substitution event (F8). When inventory is short, the
    pharmacy service proposes alternatives ranked by similarity; the
    approval flow lands a row here. Therapeutic substitutions require
    doctor sign-off (``doctor_review_required=True``); generic /
    brand swaps need only senior-pharmacist approval.

``PurchaseRequest``
    A low-stock or near-expiry remediation ticket raised from the
    inventory dashboard (F6). Stays as a record-only entity for the
    MVP — the actual vendor PO workflow is Phase 2 and explicitly out
    of scope per the spec.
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
    UniqueConstraint,
    Uuid,
    func,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, TimestampMixin


# ── Shared enums ──────────────────────────────────────────────────────────


class PharmacyLane(str, enum.Enum):
    """Priority lane the queue groups orders into.

    - ``p1`` Emergency — ICU / ER orders, 5 min SLA, red lane.
    - ``p2`` IPD       — admitted-patient orders, 20 min SLA, orange.
    - ``p3`` OPD       — outpatient orders, 45 min SLA, green.
    """

    p1 = "p1"
    p2 = "p2"
    p3 = "p3"


# ── PharmacyCounter ───────────────────────────────────────────────────────


class PharmacyCounter(Base, TimestampMixin):
    """A physical service counter at a hospital pharmacy."""

    __tablename__ = "pharmacy_counters"
    __table_args__ = (
        UniqueConstraint(
            "hospital_id", "lane", "counter_number",
            name="uq_pharmacy_counters_hospital_lane_no",
        ),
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
    lane: Mapped[PharmacyLane] = mapped_column(
        SAEnum(PharmacyLane, name="pharmacylane", native_enum=False),
        nullable=False,
        index=True,
    )
    # 1-based counter index within the lane; the token format embeds this
    # number (e.g. "OPD-3-047" → counter_number=3).
    counter_number: Mapped[int] = mapped_column(Integer, nullable=False)
    label_en: Mapped[str] = mapped_column(String(60), nullable=False)
    label_hi: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


# ── PharmacyToken ─────────────────────────────────────────────────────────


class TokenStatus(str, enum.Enum):
    """Patient collection lifecycle for an issued token."""

    waiting = "waiting"     # token issued, not yet called
    called = "called"       # appearing on the counter display
    collected = "collected"  # patient picked up
    expired = "expired"     # 30-min unclaimed timeout reached


class PharmacyToken(Base, TimestampMixin):
    """A pickup token tied to one fulfillment."""

    __tablename__ = "pharmacy_tokens"
    __table_args__ = (
        UniqueConstraint("fulfillment_id", name="uq_pharmacy_tokens_fulfillment"),
        UniqueConstraint("token_code", name="uq_pharmacy_tokens_code"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    fulfillment_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("prescription_fulfillments.id"),
        nullable=False,
        index=True,
    )
    counter_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("pharmacy_counters.id"),
        nullable=False,
        index=True,
    )
    # Human-readable code shown to the patient: "{LANE}-{COUNTER}-{SEQ}"
    # e.g. "OPD-3-047". Sequence resets daily per counter.
    token_code: Mapped[str] = mapped_column(String(20), nullable=False)
    # Stored separately from the code so the daily reset query stays cheap.
    daily_sequence: Mapped[int] = mapped_column(Integer, nullable=False)

    status: Mapped[TokenStatus] = mapped_column(
        SAEnum(TokenStatus, name="tokenstatus", native_enum=False),
        nullable=False,
        default=TokenStatus.waiting,
    )
    assigned_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    called_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    collected_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    expired_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)


# ── PrescriptionSubstitution ──────────────────────────────────────────────


class SubstitutionType(str, enum.Enum):
    """What kind of swap was proposed."""

    generic = "generic"          # same generic, different brand
    brand = "brand"              # same molecule, brand→generic or vice versa
    therapeutic = "therapeutic"  # different molecule, same therapeutic class


class SubstitutionStatus(str, enum.Enum):
    proposed = "proposed"
    approved = "approved"
    rejected = "rejected"
    pending_doctor = "pending_doctor"   # therapeutic subs await prescriber sign-off


class PrescriptionSubstitution(Base, TimestampMixin):
    """One proposed (and possibly approved) drug substitution."""

    __tablename__ = "prescription_substitutions"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    fulfillment_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("prescription_fulfillments.id"),
        nullable=False,
        index=True,
    )
    # Optional: which item on the original Rx triggered the substitution.
    # Null when the substitution is recorded at the fulfillment level
    # (e.g. emergency dispensing without a line-item Rx).
    prescription_item_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("prescription_items.id"),
        nullable=True,
    )
    original_drug_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("drug_master.id"),
        nullable=False,
    )
    substitute_drug_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("drug_master.id"),
        nullable=False,
    )
    sub_type: Mapped[SubstitutionType] = mapped_column(
        SAEnum(SubstitutionType, name="substitutiontype", native_enum=False),
        nullable=False,
    )
    status: Mapped[SubstitutionStatus] = mapped_column(
        SAEnum(SubstitutionStatus, name="substitutionstatus", native_enum=False),
        nullable=False,
        default=SubstitutionStatus.proposed,
    )
    # Free-text rationale captured at proposal time ("out of stock",
    # "patient request"). Shown verbatim in the audit trail (F10).
    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    # Therapeutic subs need doctor sign-off; generic/brand only need
    # senior pharmacist approval. This flag is set by the service layer
    # based on `sub_type` and short-circuits the approval flow.
    doctor_review_required: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )
    proposed_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=False
    )
    approved_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    # When the patient was notified about the swap (SMS / push). Null until
    # the notification fires. Used to prevent duplicate notifications.
    patient_notified_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


# ── PurchaseRequest ───────────────────────────────────────────────────────


class PurchaseRequestStatus(str, enum.Enum):
    """Lightweight status. Real PO workflow is Phase 2 and out of scope."""

    pending = "pending"
    approved = "approved"
    rejected = "rejected"
    ordered = "ordered"
    received = "received"
    cancelled = "cancelled"


class PurchaseRequestTrigger(str, enum.Enum):
    """Why the request was raised — for inventory analytics later."""

    low_stock = "low_stock"
    near_expiry = "near_expiry"
    out_of_stock = "out_of_stock"
    manual = "manual"


class PurchaseRequest(Base, TimestampMixin):
    """A request to procure more of a given drug at a given hospital."""

    __tablename__ = "purchase_requests"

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

    quantity_requested: Mapped[int] = mapped_column(Integer, nullable=False)
    trigger: Mapped[PurchaseRequestTrigger] = mapped_column(
        SAEnum(PurchaseRequestTrigger, name="purchaserequesttrigger", native_enum=False),
        nullable=False,
        default=PurchaseRequestTrigger.manual,
    )
    status: Mapped[PurchaseRequestStatus] = mapped_column(
        SAEnum(PurchaseRequestStatus, name="purchaserequeststatus", native_enum=False),
        nullable=False,
        default=PurchaseRequestStatus.pending,
    )

    reason: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    raised_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=False
    )
    raised_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    approved_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    approved_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
