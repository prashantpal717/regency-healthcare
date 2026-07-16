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


# ── Combined command-centre payload ──────────────────────────────────────────
#
# Wire shapes below mirror the frontend contract (`OpsDashboardData` in
# `frontend/lib/api.ts`): the dashboard consumes one combined payload, not
# the per-resource lists above. Field names are the frontend's — e.g.
# ``key``/``trend``/``severity`` rather than the ORM's
# ``metric_type``/``trend_direction``/``alert_level``.


class DashboardMetric(BaseModel):
    """KPI card in the frontend's wire shape."""

    key: str
    value_current: float
    value_total: float | None = None
    unit: str | None = None
    trend: str
    alert_level: str
    delta_label: str | None = None
    sub_label: str | None = None
    status_label: str | None = None


class DashboardAlert(BaseModel):
    """Alert in the frontend's wire shape (message = ORM ``description``)."""

    id: UUID
    title: str
    message: str
    severity: str
    created_at: datetime
    status: str
    action_required: str | None = None
    resolved_at: datetime | None = None


class DashboardDepartmentLoad(BaseModel):
    """Department bar; patient/wait figures default to 0 until an
    ingestion source provides them (the ORM stores only the load %)."""

    department_name: str
    load_percent: int
    current_patients: int = 0
    average_wait_minutes: int = 0


class NetworkFacility(BaseModel):
    """One tile of the cross-facility network band."""

    facility_id: UUID
    name: str
    city: str
    occupancy_pct: int
    icu_free: int
    opd_waiting: int
    critical_alerts: int
    status: str


class OperationsDashboard(BaseModel):
    """Combined payload for ``GET /api/operations/dashboard``.

    Extended demo panels (flow, ED, OT, service lines, …) are intentionally
    absent — the frontend treats them as optional and hides their sections.
    """

    facility_id: UUID
    metrics: list[DashboardMetric]
    alerts: list[DashboardAlert]
    department_loads: list[DashboardDepartmentLoad]
    network: list[NetworkFacility]
