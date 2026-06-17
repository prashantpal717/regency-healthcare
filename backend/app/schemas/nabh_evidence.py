"""Pydantic schemas for the NABH HRM evidence pack (HR programme A3).

Transport shapes for the read-only compliance dossier assembled by
:mod:`app.services.nabh_evidence_service`. Every element carries a stable
``code`` + ``status`` + a free-form ``metrics`` bag of numbers/booleans; the
frontend ``t.nabh.*`` namespace owns all display labels (i18n parity), so no
user-facing strings are serialised here.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class EvidenceElement(BaseModel):
    """One NABH HRM objective element evaluated for an employee."""

    model_config = ConfigDict(from_attributes=True)

    code: str                       # e.g. "HRM.CRED" — frontend maps to a label
    status: str                     # compliant | attention | gap | not_applicable
    applicable: bool
    metrics: dict[str, Any]         # element-specific numbers/booleans


class EmployeeEvidencePack(BaseModel):
    """The full per-employee evidence pack with its compliance roll-up."""

    model_config = ConfigDict(from_attributes=True)

    employee_id: UUID
    employee_code: str
    employee_name: str
    department: str | None = None
    designation: str | None = None
    hospital: str | None = None
    is_clinical: bool
    generated_at: datetime
    elements: list[EvidenceElement]
    # Roll-up
    score: int
    applicable_count: int
    compliant_count: int
    attention_count: int
    gap_count: int
    readiness: str                  # ready | minor_gaps | action_required


class FacilityElementStat(BaseModel):
    """Aggregate compliance counts for one element across the workforce."""

    model_config = ConfigDict(from_attributes=True)

    code: str
    applies_to: str                 # "all" | "clinical"
    compliant: int
    attention: int
    gap: int
    applicable: int
    not_applicable: int


class StaffGap(BaseModel):
    """A staff member carrying at least one gap element (assessor follow-up)."""

    model_config = ConfigDict(from_attributes=True)

    employee_id: UUID
    employee_code: str
    employee_name: str
    gap_codes: list[str]
    gap_count: int


class FacilitySummary(BaseModel):
    """Facility-wide NABH HRM readiness — the assessor-facing rollup."""

    model_config = ConfigDict(from_attributes=True)

    generated_at: datetime
    hospital_id: UUID | None = None
    department_id: UUID | None = None
    total_staff: int
    clinical_staff: int
    readiness_score: int
    staff_with_gaps: int
    elements: list[FacilityElementStat]
    gaps: list[StaffGap]
