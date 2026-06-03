"""Pydantic schemas for invoices, line items, and payments.

All monetary fields are **integer paise** (1 rupee = 100 paise) per the E1
money invariant; the frontend formats them to rupees at the UI edge.
"""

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
    unit_price: int  # paise
    total: int       # paise


class PaymentSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    amount: int      # paise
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
    total: int        # paise
    amount_paid: int  # paise
    due_date: date | None = None
    hospital_name: str | None = None


class InvoiceDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    patient_id: UUID
    status: str
    invoice_date: date
    invoice_number: str | None = None
    subtotal: int       # paise
    discount: int = 0   # paise
    tax: int = 0        # paise
    total: int          # paise
    amount_paid: int = 0  # paise
    due_date: date | None = None
    hospital_name: str | None = None
    line_items: list[InvoiceLineItemSummary] = []
    payments: list[PaymentSummary] = []
