"""Pydantic schemas for medication list and summary responses."""

from __future__ import annotations

from datetime import date
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class MedicationSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    generic_name: str | None = None
    dose: str
    frequency: str
    with_food: bool
    status: str
    refill_due: bool
    prescribed_at: date
    valid_until: date | None = None
    prescribed_by_name: str = ""
