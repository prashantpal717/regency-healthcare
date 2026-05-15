"""Pydantic schemas for specialty endpoints (list and detail)."""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict


class SpecialtySummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name_en: str
    name_hi: str
    slug: str
    icon_name: str | None = None
    description_en: str | None = None
    description_hi: str | None = None
    sort_order: int
    doctor_count: int = 0


class SpecialtyDetail(SpecialtySummary):
    description_en: str | None = None
    description_hi: str | None = None
