"""Pydantic schemas for health records and lab reports."""

from __future__ import annotations

from datetime import date
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class HealthRecordSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    record_type: str
    title: str
    description: str | None = None
    recorded_date: date
    recorded_by_name: str = ""


class ReportSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    report_type: str
    report_date: date
    status: str
    summary_en: str | None = None
    summary_hi: str | None = None


class ReportDetail(ReportSummary):
    findings: dict[str, Any] | None = None
    ordered_by_name: str = ""
    appointment_id: UUID | None = None
