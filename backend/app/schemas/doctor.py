"""Pydantic schemas for doctor listing, search, and profile endpoints."""

from __future__ import annotations

from decimal import Decimal
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class DoctorSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    full_name: str
    qualification: str
    experience_years: int
    photo_initials: str | None = None
    consultation_fee_inr: int | None = None
    rating: Decimal
    total_reviews: int
    is_active: bool
    # Denormalised for listing performance
    specialty_id: UUID
    specialty_name_en: str = ""
    specialty_name_hi: str = ""
    specialty_slug: str = ""
    hospital_id: UUID
    hospital_name_en: str = ""
    hospital_city: str = ""
    available_days: list[str] = []
    languages: list[str] = []
    # 5-digit state medical council registration. Optional on the wire to
    # keep older test fixtures valid; real production rows always carry one.
    registration_number: str | None = None


class DoctorProfile(DoctorSummary):
    bio_en: str | None = None
    bio_hi: str | None = None


class DoctorSearchResult(BaseModel):
    """Returned by Meilisearch — flat document shape."""

    id: str
    full_name: str
    qualification: str
    specialty_name_en: str
    hospital_name_en: str
    hospital_city: str
    experience_years: int
    rating: float
    consultation_fee_inr: int | None = None
    photo_initials: str | None = None
