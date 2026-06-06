"""Pydantic schemas for attendance & shifts (HR programme S2)."""

from __future__ import annotations

from datetime import date, datetime, time
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ShiftSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name_en: str
    name_hi: str | None = None
    code: str | None = None
    start_time: time
    end_time: time
    is_active: bool = True


class ShiftCreate(BaseModel):
    name_en: str = Field(min_length=1, max_length=80)
    name_hi: str | None = None
    code: str | None = None
    start_time: time
    end_time: time
    hospital_id: UUID | None = None


class ShiftAssignmentCreate(BaseModel):
    employee_id: UUID
    shift_id: UUID
    date: date
    notes: str | None = None


class ShiftAssignmentInfo(BaseModel):
    id: UUID
    date: date
    shift_id: UUID
    shift_name_en: str
    start_time: time
    end_time: time
    employee_id: UUID


class AttendanceRecordInfo(BaseModel):
    id: UUID
    employee_id: UUID
    date: date
    check_in: datetime | None = None
    check_out: datetime | None = None
    status: str
    source: str
    worked_minutes: int | None = None
    is_regularized: bool = False


class AttendanceRecordCreate(BaseModel):
    employee_id: UUID
    date: date
    status: str
    check_in: datetime | None = None
    check_out: datetime | None = None
    source: str = "manual"


class AttendanceSummary(BaseModel):
    """Aggregated counts for a date range (used by ESS + HR views)."""

    present: int = 0
    absent: int = 0
    late: int = 0
    on_leave: int = 0
    week_off: int = 0
    holiday: int = 0
    half_day: int = 0
    total: int = 0
    records: list[AttendanceRecordInfo] = []
