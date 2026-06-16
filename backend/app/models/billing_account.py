"""Billing account & charge models — the accrual ledger (Epic E3).

The piece that turns scattered, point-in-time invoice writes into a single
accrual model: clinical/ops modules **post charges** to a
:class:`BillingAccount`; the account accrues them over the life of a visit
or admission, tracks advances, and is the source an :class:`~app.models.invoice.Invoice`
is generated *from*.

- :class:`BillingAccount` — one accrual container per visit / episode.
- :class:`Charge` — one posted, priced charge line (pre-invoice). Priced via
  the E2 tariff resolver when tariff-linked, or ad-hoc (pharmacy drugs, etc.).

**Money invariant (E1):** every amount is integer **paise**.
**Tenancy (decision #1):** ``tenant_id`` defaulted to the single seeded tenant.

See ``docs/billing-payments-portal-design.md`` §5.4 / §6.1.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    Float,
    ForeignKey,
    Integer,
    String,
    Uuid,
)
from sqlalchemy import (
    Enum as SAEnum,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, TimestampMixin
from app.models.billing_catalog import DEFAULT_TENANT_ID
from app.models.invoice import LineItemCategory


class BillingAccountStatus(str, enum.Enum):
    """Lifecycle of an accrual container."""

    open = "open"            # accruing charges
    finalised = "finalised"  # billed (invoice generated), awaiting settlement
    closed = "closed"        # settled in full
    cancelled = "cancelled"  # voided (e.g. visit cancelled)


class BillingAccountType(str, enum.Enum):
    """What kind of episode the account bills for (E5)."""

    opd = "opd"
    ipd = "ipd"
    pharmacy = "pharmacy"


class ChargeSource(str, enum.Enum):
    """Which module emitted a charge — for routing + revenue attribution."""

    front_desk = "front_desk"
    pharmacy = "pharmacy"
    opd = "opd"
    lab = "lab"
    ipd = "ipd"
    # Blood Bank (Phase 2) — issue/processing charge for a transfused unit.
    # VARCHAR (native_enum=False) → adding this needs no migration.
    blood_bank = "blood_bank"
    manual = "manual"


class BillingAccount(Base, TimestampMixin):
    """One accrual container per visit / episode.

    Bound to a patient and (optionally) an appointment / encounter so charges
    from every module land in one place. ``payer_id`` + ``rate_plan_id`` drive
    pricing; ``advance_paise`` tracks deposits collected up front.
    """

    __tablename__ = "billing_accounts"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), default=DEFAULT_TENANT_ID, nullable=False, index=True
    )
    account_number: Mapped[str | None] = mapped_column(String(40), nullable=True, unique=True)
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("patients.id"), nullable=False, index=True
    )
    appointment_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("appointments.id"),
        nullable=True,
        index=True,
    )
    encounter_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("encounters.id"), nullable=True, index=True
    )
    hospital_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("hospitals.id"), nullable=True
    )
    payer_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("payers.id"), nullable=True
    )
    rate_plan_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("rate_plans.id"), nullable=True
    )
    status: Mapped[BillingAccountStatus] = mapped_column(
        SAEnum(BillingAccountStatus, name="billingaccountstatus", native_enum=False),
        default=BillingAccountStatus.open,
        nullable=False,
        index=True,
    )
    # OPD / IPD / pharmacy (E5). IPD accounts also carry admit/discharge stamps.
    account_type: Mapped[BillingAccountType] = mapped_column(
        SAEnum(BillingAccountType, name="billingaccounttype", native_enum=False),
        default=BillingAccountType.opd,
        nullable=False,
        index=True,
    )
    admitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    discharged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # Deposits/advances collected against the account (integer paise).
    advance_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )


class Charge(Base, TimestampMixin):
    """One posted, priced charge line on an account (pre-invoice)."""

    __tablename__ = "charges"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), default=DEFAULT_TENANT_ID, nullable=False, index=True
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("billing_accounts.id"),
        nullable=False,
        index=True,
    )
    # Set when the charge originated from a catalogue tariff (null for ad-hoc
    # charges such as pharmacy drugs priced off the drug master).
    tariff_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("tariffs.id"), nullable=True
    )
    source: Mapped[ChargeSource] = mapped_column(
        SAEnum(ChargeSource, name="chargesource", native_enum=False), nullable=False, index=True
    )
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    description_hi: Mapped[str | None] = mapped_column(String(255), nullable=True)
    category: Mapped[LineItemCategory] = mapped_column(
        SAEnum(LineItemCategory, name="lineitemcategory", native_enum=False), nullable=False
    )
    quantity: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    # All money integer paise (E1).
    unit_price_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    discount_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    gst_rate: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    gst_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    # Set once the charge is rolled into an invoice (prevents double-billing).
    invoice_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("invoices.id"), nullable=True, index=True
    )
    posted_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    is_reversed: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    reversed_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    reversed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
