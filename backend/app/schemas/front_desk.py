"""Front Desk Portal wire contracts (M19.10)."""

from __future__ import annotations

from datetime import date as date_cls
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, Field, model_validator

from app.schemas.appointment import AppointmentDetail
from app.schemas.opd_booking import OpdBookingResponse


# ── Dashboard ────────────────────────────────────────────────────────
class DashboardCounts(BaseModel):
    appointments: int
    checked_in: int
    waiting: int
    completed: int
    walk_ins: int
    no_shows: int
    expected_fee: int


class DashboardDoctorRow(BaseModel):
    doctor_id: str
    doctor_name: str
    waiting: int
    checked_in: int
    completed: int
    next_token: Optional[int] = None


class DashboardResponse(BaseModel):
    date: str
    counts: DashboardCounts
    by_doctor: list[DashboardDoctorRow]


# ── Patients ─────────────────────────────────────────────────────────
class PatientRow(BaseModel):
    id: str
    name: str
    phone: Optional[str] = None
    age: Optional[int] = None
    gender: Optional[str] = None


class RegisterPatientRequest(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    phone: str = Field(min_length=10, max_length=15)
    dob: Optional[date_cls] = None
    gender: Optional[str] = None  # male / female / other


# ── Booking & Walk-in ────────────────────────────────────────────────
class _ReceptionBookingIdentity(BaseModel):
    """Who the reception is booking for + override flag.

    Reception books under an existing ``patient_id`` (from search/roster)
    OR an inline guest (``patient_name`` + ``patient_phone``, find-or-create
    — no OTP, reception is trusted). ``is_walk_in=True`` is the authorised
    override: it bypasses the cap / no-show / overlap block and instead
    returns an ``overlap_warning`` for a soft confirm.
    """
    patient_id: Optional[UUID] = None
    patient_name: Optional[str] = Field(None, max_length=120)
    patient_phone: Optional[str] = Field(None, min_length=10, max_length=15)
    chief_complaint: Optional[str] = Field(None, max_length=500)
    is_walk_in: bool = False

    @model_validator(mode="after")
    def _require_identity(self) -> "_ReceptionBookingIdentity":
        if self.patient_id is None and not (self.patient_name and self.patient_phone):
            raise ValueError(
                "Select a patient or provide patient_name + patient_phone."
            )
        return self


class ReceptionOpdBookingRequest(_ReceptionBookingIdentity):
    session_id: UUID


class ReceptionSlotBookingRequest(_ReceptionBookingIdentity):
    slot_id: UUID


class ReceptionOpdBookingResponse(OpdBookingResponse):
    overlap_warning: bool = False


class ReceptionSlotBookingResponse(BaseModel):
    appointment: AppointmentDetail
    overlap_warning: bool = False


# ── Check-in ─────────────────────────────────────────────────────────
class CheckinRow(BaseModel):
    appointment_id: str
    patient_name: str
    doctor_name: str
    type: str
    status: str
    token_number: Optional[int] = None
    appointment_time: str            # "HH:MM"
    checked_in_at: Optional[str] = None  # ISO datetime
    is_walk_in: bool = False


class CheckinBoardResponse(BaseModel):
    date: str
    rows: list[CheckinRow]


# ── Billing ──────────────────────────────────────────────────────────
class BillingRow(BaseModel):
    appointment_id: str
    patient_name: str
    doctor_name: str
    type: str
    status: str
    token_number: Optional[int] = None
    appointment_time: str            # "HH:MM"
    consultation_fee: int            # paise
    invoice_id: Optional[str] = None
    invoice_number: Optional[str] = None
    paid: bool = False
    amount_paid: Optional[int] = None  # paise


class BillingBoardResponse(BaseModel):
    date: str
    rows: list[BillingRow]


class CollectFeeRequest(BaseModel):
    appointment_id: UUID
    # Paise; defaults to the doctor's consult fee when omitted.
    amount: Optional[int] = Field(None, ge=0)
    method: str = "cash"                          # cash / card / upi / insurance


class InvoiceLineItemOut(BaseModel):
    description: str
    quantity: int
    unit_price: int  # paise
    total: int       # paise


class InvoiceDetail(BaseModel):
    invoice_id: str
    invoice_number: Optional[str] = None
    invoice_date: str
    status: str
    hospital_name: Optional[str] = None
    patient_name: str
    doctor_name: Optional[str] = None
    line_items: list[InvoiceLineItemOut]
    subtotal: int     # paise
    discount: int     # paise
    tax: int          # paise
    total: int        # paise
    amount_paid: int  # paise
    method: Optional[str] = None
    receipt_no: Optional[str] = None
    paid_at: Optional[str] = None
