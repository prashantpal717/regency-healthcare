"""Pydantic schemas for Loans (request, review, repayment schedule). Paise."""

from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class LoanRequest(BaseModel):
    loan_type: str = "salary_advance"
    principal_paise: int = Field(gt=0)
    tenure_months: int = Field(ge=1, le=120)
    reason: str | None = None


class ApproveRequest(BaseModel):
    interest_rate: float | None = Field(default=None, ge=0, le=100)
    tenure_months: int | None = Field(default=None, ge=1, le=120)
    note: str | None = None


class RejectRequest(BaseModel):
    note: str | None = None


class RepaymentInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    installment_no: int
    due_date: date | None = None
    amount_paise: int
    status: str
    paid_on: date | None = None


class LoanInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    employee_id: UUID
    employee_name: str
    hospital_id: UUID | None = None
    loan_type: str
    principal_paise: int
    interest_rate: float
    tenure_months: int
    emi_paise: int
    total_payable_paise: int
    outstanding_paise: int
    reason: str | None = None
    status: str
    review_note: str | None = None
    disbursed_at: datetime | None = None
    repayments: list[RepaymentInfo] = Field(default_factory=list)
