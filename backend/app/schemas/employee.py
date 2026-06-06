"""Pydantic schemas for the Employee/HR domain (HR programme S1).

Response schemas deliberately expose **masked** statutory identifiers — PAN
is masked here and Aadhaar/bank are stored as last-4 only (see
``app.models.employee``). HR onboarding accepts full Aadhaar/bank on input
but the service persists only the last four digits.
"""

from __future__ import annotations

from datetime import date
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


# ── Org structure ─────────────────────────────────────────────────────
class DepartmentSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    hospital_id: UUID
    name_en: str
    name_hi: str | None = None
    code: str | None = None
    is_active: bool = True


class DepartmentCreate(BaseModel):
    hospital_id: UUID
    name_en: str = Field(min_length=1, max_length=120)
    name_hi: str | None = None
    code: str | None = None


class DesignationSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name_en: str
    name_hi: str | None = None
    grade: str | None = None
    is_active: bool = True


class DesignationCreate(BaseModel):
    name_en: str = Field(min_length=1, max_length=120)
    name_hi: str | None = None
    grade: str | None = None


# ── Child records ─────────────────────────────────────────────────────
class EmployeeDocumentInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    doc_type: str
    title: str
    file_url: str | None = None
    is_verified: bool = False


class EmployeeLicenseInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    license_type: str
    license_number: str | None = None
    issuing_authority: str | None = None
    issued_on: date | None = None
    expires_on: date | None = None
    status: str
    # Derived in the service — days until expiry (negative = already expired).
    days_to_expiry: int | None = None


# ── Employee read shapes ──────────────────────────────────────────────
class EmployeeSummary(BaseModel):
    """Directory row — denormalised for listing performance."""

    id: UUID
    employee_code: str
    full_name: str
    employment_type: str
    status: str
    is_active: bool
    hospital_id: UUID
    hospital_name_en: str = ""
    department_id: UUID | None = None
    department_name_en: str | None = None
    designation_id: UUID | None = None
    designation_name_en: str | None = None
    date_of_joining: date | None = None


class EmployeeDetail(EmployeeSummary):
    """Full personal file — statutory IDs masked."""

    user_id: UUID | None = None
    doctor_id: UUID | None = None
    date_of_birth: date | None = None
    gender: str | None = None
    blood_group: str | None = None
    personal_email: str | None = None
    personal_phone: str | None = None
    emergency_contact: dict | None = None
    reporting_manager_id: UUID | None = None
    reporting_manager_name: str | None = None
    date_of_exit: date | None = None
    qualifications: list = []
    # Statutory (masked)
    uan: str | None = None
    esic_number: str | None = None
    pan_masked: str | None = None
    aadhaar_masked: str | None = None
    bank_account_masked: str | None = None
    bank_ifsc: str | None = None
    bank_name: str | None = None
    # Staff health
    immunizations: list = []
    last_health_check: date | None = None
    documents: list[EmployeeDocumentInfo] = []
    licenses: list[EmployeeLicenseInfo] = []


class EmployeeListResponse(BaseModel):
    items: list[EmployeeSummary]
    total: int
    page: int
    size: int


# ── Employee write shapes ─────────────────────────────────────────────
class EmployeeCreate(BaseModel):
    """HR onboarding payload. Full Aadhaar/bank accepted but only last-4 is
    persisted (see service)."""

    employee_code: str | None = None  # auto-generated when omitted
    full_name: str = Field(min_length=1, max_length=160)
    hospital_id: UUID
    employment_type: str
    status: str = "active"
    department_id: UUID | None = None
    designation_id: UUID | None = None
    reporting_manager_id: UUID | None = None
    user_id: UUID | None = None
    doctor_id: UUID | None = None
    date_of_birth: date | None = None
    gender: str | None = None
    blood_group: str | None = None
    personal_email: str | None = None
    personal_phone: str | None = None
    emergency_contact: dict | None = None
    date_of_joining: date | None = None
    qualifications: list = []
    uan: str | None = None
    esic_number: str | None = None
    pan: str | None = None
    aadhaar: str | None = None          # full on input → last-4 persisted
    bank_account: str | None = None     # full on input → last-4 persisted
    bank_ifsc: str | None = None
    bank_name: str | None = None
    immunizations: list = []
    last_health_check: date | None = None


class EmployeeUpdate(BaseModel):
    """Partial update — every field optional."""

    full_name: str | None = None
    department_id: UUID | None = None
    designation_id: UUID | None = None
    reporting_manager_id: UUID | None = None
    employment_type: str | None = None
    status: str | None = None
    personal_email: str | None = None
    personal_phone: str | None = None
    emergency_contact: dict | None = None
    date_of_exit: date | None = None
    qualifications: list | None = None
    blood_group: str | None = None
    immunizations: list | None = None
    last_health_check: date | None = None
    is_active: bool | None = None


# ── ESS (employee self-service) ───────────────────────────────────────
class MyProfile(BaseModel):
    """Read-only profile the signed-in employee sees in ESS."""

    id: UUID
    employee_code: str
    full_name: str
    employment_type: str
    status: str
    hospital_name_en: str = ""
    department_name_en: str | None = None
    designation_name_en: str | None = None
    date_of_joining: date | None = None
    blood_group: str | None = None
    personal_email: str | None = None
    personal_phone: str | None = None
    licenses: list[EmployeeLicenseInfo] = []


class EmployeeDashboard(BaseModel):
    """ESS landing summary (replaces the S0 MSW stub)."""

    display_name: str
    employee_code: str | None = None
    licenses_total: int = 0
    licenses_expiring: int = 0
    modules: list[dict] = []
