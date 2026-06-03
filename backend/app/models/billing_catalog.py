"""Billing catalogue models — tariffs, rate plans, payers (Epic E2).

The **single source of truth for prices** in the Billing & Payments
programme. Replaces the scatter of hard-coded fees (``Doctor.consultation_fee_inr``,
``DrugMaster.mrp_paise``) with a priced, payer-aware catalogue:

- :class:`Tariff`      — one priced, GST-tagged billable service.
- :class:`RatePlan`    — a named price list (self-pay default, each TPA /
  corporate / scheme gets its own).
- :class:`TariffRate`  — a payer-specific override of a tariff's price,
  effective-dated. Absent a row, the resolver falls back to
  ``Tariff.base_price_paise`` (the self-pay price).
- :class:`Payer`       — who settles the bill (self-pay / TPA / insurer /
  corporate / government), optionally bound to a rate plan.

**Money invariant (E1):** every price is integer **paise**.

**Tenancy (locked decision — "Regency only for now"):** each row carries a
``tenant_id`` defaulted to :data:`DEFAULT_TENANT_ID` so the schema is
multi-tenant-ready, but row-level isolation is deferred (no ``tenants``
table / FK yet). See ``docs/billing-payments-portal-design.md`` §6.4.
"""

from __future__ import annotations

import enum
import uuid
from datetime import date
from typing import Optional

from sqlalchemy import (
    Boolean,
    Date,
    Enum as SAEnum,
    Float,
    ForeignKey,
    Integer,
    String,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, TimestampMixin

# Single seeded tenant for the current (Regency-only) deployment. Billing
# rows default to this so a future multi-tenant cut is an additive change,
# not a backfill of every table.
DEFAULT_TENANT_ID = uuid.UUID("11111111-1111-1111-1111-111111111111")


class PayerType(str, enum.Enum):
    """Who ultimately settles a bill."""

    self_pay = "self_pay"
    tpa = "tpa"
    insurer = "insurer"
    corporate = "corporate"
    government = "government"


class TariffCategory(str, enum.Enum):
    """Billable-service families. A superset of ``LineItemCategory`` so the
    catalogue can price the full hospital service line (OPD → IPD)."""

    consultation = "consultation"
    procedure = "procedure"
    lab = "lab"
    investigation = "investigation"
    radiology = "radiology"
    bed = "bed"
    ot = "ot"
    nursing = "nursing"
    consumable = "consumable"
    package = "package"
    pharmacy = "pharmacy"
    service = "service"
    other = "other"


class RatePlan(Base, TimestampMixin):
    """A named price list. The default plan is the self-pay tariff."""

    __tablename__ = "rate_plans"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), default=DEFAULT_TENANT_ID, nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(40), nullable=False, unique=True, index=True)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    description: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    # Exactly one plan per tenant should carry this — the self-pay fallback.
    is_default: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Tariff(Base, TimestampMixin):
    """One priced, GST-tagged billable service. ``base_price_paise`` is the
    self-pay price; payer-specific overrides live in :class:`TariffRate`."""

    __tablename__ = "tariffs"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), default=DEFAULT_TENANT_ID, nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(40), nullable=False, unique=True, index=True)
    name_en: Mapped[str] = mapped_column(String(160), nullable=False)
    name_hi: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    category: Mapped[TariffCategory] = mapped_column(
        SAEnum(TariffCategory, name="tariffcategory", native_enum=False), nullable=False, index=True
    )
    # Self-pay / default price, integer paise (E1 invariant).
    base_price_paise: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    # GST: HSN/SAC code + rate (%). Most clinical services are exempt
    # (is_taxable=False); pharmacy/consumables/non-clinical items are taxable.
    hsn_sac: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    gst_rate: Mapped[float] = mapped_column(Float, default=0.0, nullable=False)
    is_taxable: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class TariffRate(Base, TimestampMixin):
    """Payer-specific, effective-dated override of a tariff's price."""

    __tablename__ = "tariff_rates"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), default=DEFAULT_TENANT_ID, nullable=False, index=True
    )
    rate_plan_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("rate_plans.id"),
        nullable=False,
        index=True,
    )
    tariff_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("tariffs.id"), nullable=False, index=True
    )
    price_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    effective_from: Mapped[date] = mapped_column(Date, nullable=False)
    effective_to: Mapped[Optional[date]] = mapped_column(Date, nullable=True)


class Payer(Base, TimestampMixin):
    """Who settles the bill. Self-pay is the baseline; TPA / insurer /
    corporate / government payers bind to a :class:`RatePlan`."""

    __tablename__ = "payers"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), default=DEFAULT_TENANT_ID, nullable=False, index=True
    )
    code: Mapped[str] = mapped_column(String(40), nullable=False, unique=True, index=True)
    type: Mapped[PayerType] = mapped_column(
        SAEnum(PayerType, name="payertype", native_enum=False), nullable=False, index=True
    )
    name: Mapped[str] = mapped_column(String(160), nullable=False)
    rate_plan_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("rate_plans.id"), nullable=True
    )
    # Net credit period for billed (corporate / TPA) payers; null for self-pay.
    credit_terms_days: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    contact_person: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    contact_phone: Mapped[Optional[str]] = mapped_column(String(15), nullable=True)
    contact_email: Mapped[Optional[str]] = mapped_column(String(160), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
