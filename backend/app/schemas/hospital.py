"""Pydantic schemas for hospital endpoints (list and detail)."""

from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class HospitalSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name_en: str
    name_hi: str
    slug: str
    city: str
    # Included on the list response too — the home-page hospital cards need
    # an address line, otherwise we'd have to fire a follow-up detail call
    # for every hospital just to render the card. Column is nullable on the
    # model so the field stays Optional here.
    address_en: str | None = None
    phone: str
    emergency_phone: str
    total_beds: int
    icu_beds: int
    nabh_accredited: bool
    established_year: int | None = None


class HospitalDetail(HospitalSummary):
    address_hi: str | None = None
    lat: Decimal | None = None
    lng: Decimal | None = None
