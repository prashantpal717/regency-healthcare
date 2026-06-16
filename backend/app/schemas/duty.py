"""Pydantic schemas for on-call duty & CME/CPD (HR programme P3.S3).

The CME summary derives renewal-eligibility against an **illustrative** credit
threshold — like the statutory rates, the figure is a configurable default
that must be verified against the relevant council's CME policy before
operational use.
"""

from __future__ import annotations

from datetime import date
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


# ── On-call rota ──────────────────────────────────────────────────────
class OnCallCreate(BaseModel):
    department_id: UUID
    employee_id: UUID
    date: date
    role: str = "primary"
    contact_phone: str | None = None
    notes: str | None = None


class OnCallInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    department_id: UUID
    department_name_en: str | None = None
    employee_id: UUID
    employee_name: str | None = None
    date: date
    role: str
    contact_phone: str | None = None
    notes: str | None = None


# ── CME / CPD ─────────────────────────────────────────────────────────
class CmeCreate(BaseModel):
    employee_id: UUID
    title: str = Field(min_length=1, max_length=200)
    provider: str | None = None
    category: str = "other"
    credits: float = Field(default=0.0, ge=0)
    activity_date: date
    license_type: str | None = None
    certificate_url: str | None = None


class CmeInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    employee_id: UUID
    employee_name: str | None = None
    title: str
    provider: str | None = None
    category: str
    credits: float
    activity_date: date
    license_type: str | None = None
    certificate_url: str | None = None
    is_verified: bool = False


class CmeSummary(BaseModel):
    """Per-employee CME credit summary against an illustrative renewal target."""

    employee_id: UUID
    employee_name: str | None = None
    window_from: date
    window_to: date
    total_credits: float
    required_credits: float
    eligible: bool
    shortfall: float
    records: list[CmeInfo] = []
