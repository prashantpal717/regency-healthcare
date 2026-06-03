"""Pydantic schemas for the billing catalogue (Epic E2).

All money fields are integer **paise** (E1 invariant). Used by the
admin billing-config endpoints (`routers/billing_config.py`).
"""

from __future__ import annotations

from datetime import date
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


# ── Rate plans ───────────────────────────────────────────────────────
class RatePlanCreate(BaseModel):
    code: str = Field(min_length=2, max_length=40)
    name: str = Field(min_length=2, max_length=120)
    description: str | None = Field(None, max_length=300)
    is_default: bool = False
    is_active: bool = True


class RatePlanUpdate(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=120)
    description: str | None = Field(None, max_length=300)
    is_default: bool | None = None
    is_active: bool | None = None


class RatePlanOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    code: str
    name: str
    description: str | None = None
    is_default: bool
    is_active: bool


# ── Tariffs ──────────────────────────────────────────────────────────
class TariffCreate(BaseModel):
    code: str = Field(min_length=2, max_length=40)
    name_en: str = Field(min_length=2, max_length=160)
    name_hi: str | None = Field(None, max_length=160)
    category: str
    base_price_paise: int = Field(ge=0)
    hsn_sac: str | None = Field(None, max_length=10)
    gst_rate: float = Field(0.0, ge=0, le=100)
    is_taxable: bool = False
    is_active: bool = True


class TariffUpdate(BaseModel):
    name_en: str | None = Field(None, min_length=2, max_length=160)
    name_hi: str | None = Field(None, max_length=160)
    category: str | None = None
    base_price_paise: int | None = Field(None, ge=0)
    hsn_sac: str | None = Field(None, max_length=10)
    gst_rate: float | None = Field(None, ge=0, le=100)
    is_taxable: bool | None = None
    is_active: bool | None = None


class TariffOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    code: str
    name_en: str
    name_hi: str | None = None
    category: str
    base_price_paise: int  # paise
    hsn_sac: str | None = None
    gst_rate: float
    is_taxable: bool
    is_active: bool


# ── Tariff rates (payer-specific price overrides) ────────────────────
class TariffRateUpsert(BaseModel):
    tariff_id: UUID
    price_paise: int = Field(ge=0)
    effective_from: date | None = None  # defaults to today in the service
    effective_to: date | None = None


class TariffRateOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    rate_plan_id: UUID
    tariff_id: UUID
    price_paise: int  # paise
    effective_from: date
    effective_to: date | None = None


# ── Payers ───────────────────────────────────────────────────────────
class PayerCreate(BaseModel):
    code: str = Field(min_length=2, max_length=40)
    type: str  # self_pay | tpa | insurer | corporate | government
    name: str = Field(min_length=2, max_length=160)
    rate_plan_id: UUID | None = None
    credit_terms_days: int | None = Field(None, ge=0, le=365)
    contact_person: str | None = Field(None, max_length=120)
    contact_phone: str | None = Field(None, max_length=15)
    contact_email: str | None = Field(None, max_length=160)
    is_active: bool = True


class PayerUpdate(BaseModel):
    name: str | None = Field(None, min_length=2, max_length=160)
    type: str | None = None
    rate_plan_id: UUID | None = None
    credit_terms_days: int | None = Field(None, ge=0, le=365)
    contact_person: str | None = Field(None, max_length=120)
    contact_phone: str | None = Field(None, max_length=15)
    contact_email: str | None = Field(None, max_length=160)
    is_active: bool | None = None


class PayerOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    code: str
    type: str
    name: str
    rate_plan_id: UUID | None = None
    credit_terms_days: int | None = None
    contact_person: str | None = None
    contact_phone: str | None = None
    contact_email: str | None = None
    is_active: bool


# ── Packages (E5) ────────────────────────────────────────────────────
class PackageCreate(BaseModel):
    code: str = Field(min_length=2, max_length=40)
    name_en: str = Field(min_length=2, max_length=160)
    name_hi: str | None = Field(None, max_length=160)
    category: str  # maternity | surgery | health_check | other
    price_paise: int = Field(ge=0)
    gst_rate: float = Field(0.0, ge=0, le=100)
    is_taxable: bool = False
    description: str | None = Field(None, max_length=500)
    is_active: bool = True


class PackageOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    code: str
    name_en: str
    name_hi: str | None = None
    category: str
    price_paise: int  # paise
    gst_rate: float
    is_taxable: bool
    description: str | None = None
    is_active: bool


# ── Price resolution (the resolver output — reused by E3 charge capture) ──
class PriceQuote(BaseModel):
    tariff_id: UUID
    tariff_code: str
    name_en: str
    rate_plan_id: UUID | None = None
    unit_price_paise: int   # resolved price (rate-plan override or base)
    gst_rate: float
    is_taxable: bool
    gst_paise: int          # tax on one unit at the resolved price
    total_paise: int        # unit_price + gst
