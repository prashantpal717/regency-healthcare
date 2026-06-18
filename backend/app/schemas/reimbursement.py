"""Pydantic schemas for Reimbursements (claims + items). Money is paise."""

from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class ItemCreate(BaseModel):
    description: str = Field(min_length=1, max_length=200)
    amount_paise: int = Field(ge=0)
    expense_date: date | None = None
    receipt_name: str | None = Field(default=None, max_length=200)


class ItemInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    expense_date: date | None = None
    description: str
    amount_paise: int
    receipt_name: str | None = None


class ClaimCreate(BaseModel):
    title: str = Field(min_length=1, max_length=200)
    category: str = "other"
    description: str | None = None
    items: list[ItemCreate] = Field(default_factory=list)


class ApproveRequest(BaseModel):
    approved_paise: int | None = Field(default=None, ge=0)
    note: str | None = None


class RejectRequest(BaseModel):
    note: str | None = None


class PayRequest(BaseModel):
    payment_ref: str | None = Field(default=None, max_length=80)


class ClaimInfo(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    employee_id: UUID
    employee_name: str
    hospital_id: UUID | None = None
    category: str
    title: str
    description: str | None = None
    total_paise: int
    approved_paise: int | None = None
    status: str
    submitted_at: datetime | None = None
    review_note: str | None = None
    paid_at: datetime | None = None
    payment_ref: str | None = None
    items: list[ItemInfo] = Field(default_factory=list)
