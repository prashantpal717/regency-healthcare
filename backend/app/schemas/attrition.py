"""Pydantic schemas for Attrition prediction (scan, risks, HITL action)."""

from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ScanRequest(BaseModel):
    hospital_id: UUID | None = None
    language: str = "en"


class ActionRequest(BaseModel):
    language: str = "en"


class DecisionRequest(BaseModel):
    decision: str = Field(description="acknowledge | dismiss")
    note: str | None = None


class RiskInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    employee_id: UUID
    employee_name: str
    hospital_id: UUID | None = None
    score: float
    band: str
    factors: list[str] = Field(default_factory=list)
    recommended_action: str | None = None
    ai_action_status: str
    status: str
    review_note: str | None = None
    last_scan_at: datetime | None = None


class ScanResult(BaseModel):
    scanned: int
    flagged: int
    by_band: dict[str, int]
    briefing: str
    risks: list[RiskInfo] = Field(default_factory=list)
