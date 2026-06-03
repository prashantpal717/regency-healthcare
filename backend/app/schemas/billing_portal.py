"""Request schemas for the billing portal (Epic E4).

Responses are returned as plain dicts assembled by
:mod:`app.services.billing.portal_service` (all money integer paise).
Only the request bodies need validation, defined here.
"""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, Field


class AddChargeRequest(BaseModel):
    description: str = Field(min_length=1, max_length=255)
    category: str  # consultation | lab | pharmacy | procedure | room | other
    quantity: int = Field(1, ge=1, le=9999)
    tariff_id: UUID | None = None
    unit_price_paise: int | None = Field(None, ge=0)
    gst_rate: float | None = Field(None, ge=0, le=100)
    is_taxable: bool | None = None
    discount_paise: int = Field(0, ge=0)


class CollectRequest(BaseModel):
    amount_paise: int = Field(gt=0)
    method: str = "cash"  # cash | card | upi | insurance
    reference_no: str | None = Field(None, max_length=50)


class DiscountRequest(BaseModel):
    amount_paise: int = Field(gt=0)
    reason: str = Field(min_length=2, max_length=200)


class RefundRequest(BaseModel):
    amount_paise: int = Field(gt=0)
    method: str = "cash"
    reason: str = Field(min_length=2, max_length=200)


# ── IPD + packages (E5) ──────────────────────────────────────────────
class OpenIpdRequest(BaseModel):
    patient_id: UUID
    hospital_id: UUID | None = None
    payer_id: UUID | None = None


class AdvanceRequest(BaseModel):
    amount_paise: int = Field(gt=0)
    method: str = "cash"


class ApplyPackageRequest(BaseModel):
    package_id: UUID
