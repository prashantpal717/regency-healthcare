"""Pydantic schemas for the operations dashboard (metrics, alerts, loads)."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class MetricCard(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    metric_type: str
    value_current: float
    value_total: float | None = None
    unit: str | None = None
    trend_direction: str
    trend_value: float
    ai_note: str | None = None
    alert_level: str
    recorded_at: datetime


class AlertCard(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    alert_level: str
    title: str
    description: str
    action_required: str | None = None
    is_active: bool
    generated_at: datetime
    resolved_at: datetime | None = None


class DepartmentLoadItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    department_name: str
    load_percent: int


class FacilityInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name_en: str
    name_hi: str
    slug: str
    city: str


class PlatformStats(BaseModel):
    total_doctors: int
    total_facilities: int
    years_of_trust: int
    total_specialties: int
    total_cities: int
    nabh_accredited: int
