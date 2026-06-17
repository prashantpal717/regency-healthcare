"""Pydantic schemas for payroll anomaly detection (AI-assisted, HITL-gated)."""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class AnomalyInfo(BaseModel):
    """One flagged payroll anomaly. ``detail`` carries numeric evidence the
    frontend localises into an explanation (i18n parity)."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    payroll_run_id: UUID
    payslip_id: UUID | None = None
    employee_id: UUID
    employee_name: str
    anomaly_type: str
    severity: str
    score: float
    detail: dict[str, Any]
    status: str
    reviewed_at: datetime | None = None


class AnomalyScanResult(BaseModel):
    """The outcome of a run scan: findings + an advisory LLM summary."""

    model_config = ConfigDict(from_attributes=True)

    run_id: UUID
    period: str
    scanned_payslips: int
    flagged: int
    severity_counts: dict[str, int]
    summary: str
    anomalies: list[AnomalyInfo]


class AnomalyScanRequest(BaseModel):
    language: str = "en"


class AnomalyDecision(BaseModel):
    action: str = Field(description="acknowledge | dismiss")
