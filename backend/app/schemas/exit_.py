"""Pydantic schemas for Exit + auto-FnF. Money is paise."""

from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class CaseCreate(BaseModel):
    employee_id: UUID
    exit_type: str = "resignation"
    reason: str | None = None
    notice_date: date | None = None
    last_working_day: date | None = None
    seed_clearance: bool = True


class ClearanceUpdate(BaseModel):
    status: str  # pending | cleared | blocked
    note: str | None = None


class SettlementCompute(BaseModel):
    final_salary_paise: int = Field(default=0, ge=0)
    leave_encashment_paise: int = Field(default=0, ge=0)
    gratuity_paise: int = Field(default=0, ge=0)
    bonus_paise: int = Field(default=0, ge=0)
    notice_recovery_paise: int = Field(default=0, ge=0)
    other_deduction_paise: int = Field(default=0, ge=0)
    note: str | None = None


class ClearanceInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    department: str
    status: str
    note: str | None = None
    order_index: int


class CaseInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    employee_id: UUID
    employee_name: str
    hospital_id: UUID | None = None
    exit_type: str
    reason: str | None = None
    notice_date: date | None = None
    last_working_day: date | None = None
    status: str
    settlement_status: str
    final_salary_paise: int
    leave_encashment_paise: int
    gratuity_paise: int
    bonus_paise: int
    reimbursement_payable_paise: int
    loan_recovery_paise: int
    notice_recovery_paise: int
    other_deduction_paise: int
    gross_settlement_paise: int
    net_settlement_paise: int
    settlement_note: str | None = None
    settled_at: datetime | None = None
    clearance_complete: bool
    clearance_items: list[ClearanceInfo] = Field(default_factory=list)
