"""Pydantic schemas for prescriptions, items, fulfillments, and refills."""

from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class PrescriptionItemSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    drug_name: str
    generic_name: str | None = None
    dosage: str
    frequency: str
    duration_days: int | None = None
    route: str | None = None
    with_food: bool = False
    instructions_en: str | None = None
    instructions_hi: str | None = None


class FulfillmentSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    status: str
    dispensed_at: datetime | None = None
    collected_at: datetime | None = None


class RefillRequestSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    status: str
    requested_at: datetime
    reviewed_at: datetime | None = None
    rejection_reason: str | None = None


class PrescriptionListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    status: str
    prescribed_at: date
    valid_until: date | None = None
    refills_remaining: int = 0
    doctor_name: str | None = None
    hospital_name: str | None = None
    item_count: int = 0
    fulfillment_status: str | None = None
    notes: str | None = None


class PrescriptionDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    patient_id: UUID
    status: str
    prescribed_at: date
    valid_until: date | None = None
    refills_remaining: int = 0
    doctor_name: str | None = None
    hospital_name: str | None = None
    notes: str | None = None
    items: list[PrescriptionItemSummary] = []
    fulfillments: list[FulfillmentSummary] = []
    refill_requests: list[RefillRequestSummary] = []


class RefillRequestCreate(BaseModel):
    prescription_id: UUID


class RefillRequestReview(BaseModel):
    status: str
    rejection_reason: str | None = None
