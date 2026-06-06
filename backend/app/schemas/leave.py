"""Pydantic schemas for leave (HR programme S2)."""

from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class LeaveTypeSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    code: str
    name_en: str
    name_hi: str | None = None
    annual_quota: float = 0
    is_paid: bool = True
    carry_forward: bool = False
    is_active: bool = True


class LeaveTypeCreate(BaseModel):
    code: str = Field(min_length=1, max_length=10)
    name_en: str = Field(min_length=1, max_length=80)
    name_hi: str | None = None
    annual_quota: float = 0
    is_paid: bool = True
    carry_forward: bool = False


class LeaveBalanceInfo(BaseModel):
    leave_type_id: UUID
    code: str
    name_en: str
    year: int
    allocated: float
    used: float
    balance: float


class LeaveRequestInfo(BaseModel):
    id: UUID
    employee_id: UUID
    employee_name: str | None = None
    leave_type_id: UUID
    leave_code: str
    leave_name_en: str
    start_date: date
    end_date: date
    days: float
    reason: str | None = None
    status: str
    decided_at: datetime | None = None
    decision_note: str | None = None


class LeaveApply(BaseModel):
    leave_type_id: UUID
    start_date: date
    end_date: date
    reason: str | None = None
    # Half-day single-date request → counts as 0.5 instead of 1.
    half_day: bool = False


class LeaveDecision(BaseModel):
    action: str  # "approve" | "reject"
    note: str | None = None
