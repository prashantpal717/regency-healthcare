"""Invoice and payment models — billing lifecycle.

An :class:`Invoice` is created by billing staff and linked to a patient
encounter.  Each invoice contains :class:`InvoiceLineItem` rows (consultation
fees, lab charges, pharmacy, procedures, room charges) and tracks
:class:`Payment` events (cash, card, UPI).

Invoice status is derived from total vs paid::

    unpaid → partial → paid

**Money invariant (E1):** every monetary column on these models is an
**integer number of paise** (1 rupee = 100 paise) — never a float. Rupee
formatting happens only at the UI edge. See
:mod:`app.services.billing.money` and ``docs/billing-payments-portal-design.md``.

Phase 1 records manual payments made at the billing desk.  Phase 2 adds
an online payment gateway.
"""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime
from typing import TYPE_CHECKING, Optional

from sqlalchemy import (
    Date,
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

if TYPE_CHECKING:
    from app.models.patient import Patient
    from app.models.encounter import Encounter


class InvoiceStatus(str, enum.Enum):
    unpaid = "unpaid"
    partial = "partial"
    paid = "paid"


class PaymentMethod(str, enum.Enum):
    cash = "cash"
    card = "card"
    upi = "upi"
    insurance = "insurance"


class LineItemCategory(str, enum.Enum):
    consultation = "consultation"
    lab = "lab"
    pharmacy = "pharmacy"
    procedure = "procedure"
    room = "room"
    other = "other"


class Invoice(Base, TimestampMixin):
    __tablename__ = "invoices"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("patients.id"), nullable=False, index=True
    )
    encounter_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("encounters.id"), nullable=True
    )
    # M19.10 Front Desk — set when reception collects a consultation fee
    # against a specific appointment (idempotency + billing board link).
    appointment_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("appointments.id"), nullable=True, index=True
    )
    hospital_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("hospitals.id"), nullable=True
    )
    # E3 — the accrual account this invoice was generated from (when any).
    account_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("billing_accounts.id"),
        nullable=True,
        index=True,
    )
    status: Mapped[InvoiceStatus] = mapped_column(
        SAEnum(InvoiceStatus, name="invoicestatus", native_enum=False), nullable=False
    )
    # All money columns are integer paise (1 rupee = 100 paise). See E1.
    subtotal: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    discount: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    tax: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    total: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    amount_paid: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    due_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    invoice_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    invoice_number: Mapped[Optional[str]] = mapped_column(String(30), nullable=True, unique=True)
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )

    line_items: Mapped[list[InvoiceLineItem]] = relationship(
        "InvoiceLineItem", back_populates="invoice", lazy="noload"
    )
    payments: Mapped[list[Payment]] = relationship(
        "Payment", back_populates="invoice", lazy="noload"
    )

    patient: Mapped[Patient] = relationship("Patient", lazy="noload")


class InvoiceLineItem(Base, TimestampMixin):
    __tablename__ = "invoice_line_items"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    invoice_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("invoices.id"), nullable=False, index=True
    )
    description: Mapped[str] = mapped_column(String, nullable=False)
    description_hi: Mapped[Optional[str]] = mapped_column(String, nullable=True)
    category: Mapped[LineItemCategory] = mapped_column(
        SAEnum(LineItemCategory, name="lineitemcategory", native_enum=False), nullable=False
    )
    quantity: Mapped[int] = mapped_column(Integer, default=1, nullable=False)
    # Integer paise (1 rupee = 100 paise). See E1.
    unit_price: Mapped[int] = mapped_column(Integer, nullable=False)
    total: Mapped[int] = mapped_column(Integer, nullable=False)

    invoice: Mapped[Invoice] = relationship(
        "Invoice", back_populates="line_items", lazy="noload"
    )


class Payment(Base, TimestampMixin):
    __tablename__ = "payments"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    # Nullable since E5: account-level deposits/advances carry no invoice.
    invoice_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("invoices.id"), nullable=True, index=True
    )
    # E3 — the accrual account this payment settles (advances + receipts).
    account_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("billing_accounts.id"),
        nullable=True,
        index=True,
    )
    # Integer paise (1 rupee = 100 paise). See E1.
    amount: Mapped[int] = mapped_column(Integer, nullable=False)
    method: Mapped[PaymentMethod] = mapped_column(
        SAEnum(PaymentMethod, name="paymentmethod", native_enum=False), nullable=False
    )
    reference_no: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    receipt_no: Mapped[Optional[str]] = mapped_column(String(30), nullable=True)
    recorded_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    paid_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    invoice: Mapped[Invoice] = relationship(
        "Invoice", back_populates="payments", lazy="noload"
    )
