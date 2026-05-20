"""Pydantic schemas for lab reports, result items, and AI summaries."""

from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class LabResultItemSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    loinc_code: str | None = None
    test_name_en: str
    test_name_hi: str | None = None
    value: float
    unit: str
    reference_min: float | None = None
    reference_max: float | None = None
    status: str
    method: str | None = None


class LabReportSummarySummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    summary_en: str
    summary_hi: str | None = None
    generated_at: datetime


class LabReportListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    panel_name: str
    panel_name_hi: str | None = None
    status: str
    report_date: date
    has_critical: bool = False
    released_at: datetime | None = None
    ordered_by_name: str | None = None
    hospital_name: str | None = None


class LabReportDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    patient_id: UUID
    panel_name: str
    panel_name_hi: str | None = None
    status: str
    report_date: date
    has_critical: bool = False
    released_at: datetime | None = None
    ordered_by_name: str | None = None
    hospital_name: str | None = None
    result_items: list[LabResultItemSummary] = []
    summary: LabReportSummarySummary | None = None


class LabTrendingPoint(BaseModel):
    date: date
    value: float
    status: str


class LabTrendingResponse(BaseModel):
    test_name_en: str
    test_name_hi: str | None = None
    loinc_code: str
    unit: str
    reference_min: float | None = None
    reference_max: float | None = None
    data_points: list[LabTrendingPoint] = []
