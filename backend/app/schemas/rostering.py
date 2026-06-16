"""Pydantic schemas for clinical rostering & skill-mix safety (P3.S2).

Safety evaluation shapes are computed on demand by the service (no result is
persisted) — ``status`` is one of ``safe`` / ``understaffed`` / ``unsafe``
with human-readable ``issues`` for the UI.
"""

from __future__ import annotations

from datetime import date, time
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


# ── Staffing requirements (skill-mix policy) ──────────────────────────
class RequirementCreate(BaseModel):
    department_id: UUID
    shift_id: UUID
    min_total: int = Field(default=1, ge=0)
    min_nurses: int = Field(default=0, ge=0)
    min_doctors: int = Field(default=0, ge=0)
    required_privilege_id: UUID | None = None
    notes: str | None = None


class RequirementInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    department_id: UUID
    department_name_en: str | None = None
    shift_id: UUID
    shift_name_en: str | None = None
    min_total: int
    min_nurses: int
    min_doctors: int
    required_privilege_id: UUID | None = None
    required_privilege_name_en: str | None = None
    notes: str | None = None
    is_active: bool = True


# ── Ward assignment ───────────────────────────────────────────────────
class WardAssignCreate(BaseModel):
    employee_id: UUID
    shift_id: UUID
    department_id: UUID
    date: date
    notes: str | None = None


class RosterEntry(BaseModel):
    """One rostered clinician within a ward-shift cell."""

    assignment_id: UUID
    employee_id: UUID
    employee_name: str
    is_nurse: bool = False
    is_doctor: bool = False


# ── Safety evaluation ─────────────────────────────────────────────────
class ShiftSafety(BaseModel):
    shift_id: UUID
    shift_name_en: str
    start_time: time | None = None
    end_time: time | None = None
    assigned_total: int
    assigned_nurses: int
    assigned_doctors: int
    min_total: int
    min_nurses: int
    min_doctors: int
    required_privilege_id: UUID | None = None
    required_privilege_name_en: str | None = None
    # None = no privilege required; else whether someone on duty holds it.
    required_privilege_covered: bool | None = None
    status: str  # "safe" | "understaffed" | "unsafe" | "unconfigured"
    issues: list[str] = []
    entries: list[RosterEntry] = []


class WardSafetyReport(BaseModel):
    department_id: UUID
    department_name_en: str | None = None
    date: date
    safe: bool
    shifts: list[ShiftSafety] = []
