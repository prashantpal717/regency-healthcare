"""Pydantic schemas for locum / contract management (HR programme P3.S4).

Money fields are integer paise (E1 invariant); the UI formats to INR at the
edge. ``credentialed`` on the engagement detail mirrors the activation gate —
whether the locum currently holds a verified credentialing record.
"""

from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


# ── Engagement ────────────────────────────────────────────────────────
class EngagementCreate(BaseModel):
    employee_id: UUID
    department_id: UUID | None = None
    agency: str | None = None
    start_date: date
    end_date: date | None = None
    rate_basis: str = "per_shift"
    rate_paise: int = Field(default=0, ge=0)
    notes: str | None = None


class EngagementDecision(BaseModel):
    """Lifecycle transition: 'activate' | 'complete' | 'cancel'."""

    action: str
    notes: str | None = None


class EngagementInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    employee_id: UUID
    employee_name: str | None = None
    department_id: UUID | None = None
    department_name_en: str | None = None
    agency: str | None = None
    start_date: date
    end_date: date | None = None
    rate_basis: str
    rate_paise: int
    status: str
    notes: str | None = None
    activated_at: datetime | None = None
    # Whether the locum currently holds a verified credentialing record.
    credentialed: bool = False
    # Pay roll-up across logged sessions.
    sessions_count: int = 0
    total_payable_paise: int = 0
    unpaid_paise: int = 0


# ── Sessions ──────────────────────────────────────────────────────────
class SessionCreate(BaseModel):
    date: date
    units: float = Field(default=1.0, gt=0)
    notes: str | None = None


class SessionInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    engagement_id: UUID
    date: date
    units: float
    amount_paise: int
    notes: str | None = None
    is_paid: bool = False


class EngagementDetail(EngagementInfo):
    sessions: list[SessionInfo] = []
