"""Pydantic schemas for Credentialing & Privileging (HR programme P3.S1).

Read shapes derive ``days_to_expiry`` in the service so the UI can render a
countdown without re-deriving it. Write shapes accept string enum values and
the service coerces them, raising ``ValueError`` (→ 400) on a bad value —
consistent with the rest of the HR programme.
"""

from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


# ── Privilege catalogue ───────────────────────────────────────────────
class PrivilegeSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    code: str
    name_en: str
    name_hi: str | None = None
    category: str
    description: str | None = None
    department_id: UUID | None = None
    specialty_id: UUID | None = None
    is_active: bool = True


class PrivilegeCreate(BaseModel):
    code: str = Field(min_length=1, max_length=40)
    name_en: str = Field(min_length=1, max_length=160)
    name_hi: str | None = None
    category: str
    description: str | None = None
    department_id: UUID | None = None
    specialty_id: UUID | None = None


# ── Credentialing dossier ─────────────────────────────────────────────
class CredentialingOpen(BaseModel):
    """Open (or refresh) a clinician's credentialing dossier."""

    employee_id: UUID
    verified_qualifications: list = []
    notes: str | None = None


class CredentialingDecision(BaseModel):
    """Medical-director / HR verification decision (HITL gate)."""

    action: str = Field(description="'verify' or 'reject'")
    primary_source_verified: bool = False
    # Months until re-verification is due (applied on 'verify'). Default 24mo.
    valid_for_months: int = Field(default=24, ge=1, le=120)
    notes: str | None = None


class CredentialingInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    employee_id: UUID
    employee_name: str | None = None
    employee_code: str | None = None
    status: str
    verified_qualifications: list = []
    primary_source_verified: bool = False
    notes: str | None = None
    reviewed_by: UUID | None = None
    reviewed_at: datetime | None = None
    valid_until: date | None = None
    # Days until re-verification is due (negative = overdue). None if open-ended.
    days_to_expiry: int | None = None


# ── Privilege grants (the HITL lifecycle) ─────────────────────────────
class GrantRequest(BaseModel):
    """Request a privilege for an employee (status starts ``requested``)."""

    employee_id: UUID
    privilege_id: UUID
    scope: dict | None = None
    notes: str | None = None


class GrantDecision(BaseModel):
    """Authoriser's grant/deny/revoke decision (HITL gate)."""

    action: str = Field(description="'grant', 'deny' or 'revoke'")
    # Months the grant stays valid (applied on 'grant'). Default 24mo.
    valid_for_months: int = Field(default=24, ge=1, le=120)
    scope: dict | None = None
    notes: str | None = None


class GrantInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    employee_id: UUID
    employee_name: str | None = None
    privilege_id: UUID
    privilege_code: str | None = None
    privilege_name_en: str | None = None
    category: str | None = None
    status: str
    scope: dict | None = None
    requested_by: UUID | None = None
    decided_by: UUID | None = None
    decided_at: datetime | None = None
    granted_on: date | None = None
    expires_on: date | None = None
    notes: str | None = None
    days_to_expiry: int | None = None
