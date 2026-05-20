"""Pydantic schemas for invoices, line items, and payments."""

from __future__ import annotations

from datetime import date, datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict


class InvoiceLineItemSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    description: str
    description_hi: str | None = None
    category: str
    quantity: int = 1
    unit_price: float
    total: float


class PaymentSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    amount: float
    method: str
    reference_no: str | None = None
    receipt_no: str | None = None
    paid_at: datetime


class InvoiceListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    status: str
    invoice_date: date
    invoice_number: str | None = None
    total: float
    amount_paid: float
    due_date: date | None = None
    hospital_name: str | None = None


class InvoiceDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    patient_id: UUID
    status: str
    invoice_date: date
    invoice_number: str | None = None
    subtotal: float
    discount: float = 0.0
    tax: float = 0.0
    total: float
    amount_paid: float = 0.0
    due_date: date | None = None
    hospital_name: str | None = None
    line_items: list[InvoiceLineItemSummary] = []
    payments: list[PaymentSummary] = []
