"""Pydantic schemas for the IPD bed-management & admission API (`/api/ipd/*`).

Request bodies validate input; response models shape the dicts returned by
:mod:`app.services.ipd_service`. Transport concerns only — no business logic
lives here (see ``routers/CLAUDE.md`` #1).
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class WardItem(BaseModel):
    id: UUID
    hospital_id: UUID
    code: str
    name_en: str
    name_hi: str | None = None
    ward_type: str
    floor: str | None = None
    is_active: bool
    total_beds: int = 0
    occupied_beds: int = 0
    vacant_beds: int = 0


class BedItem(BaseModel):
    id: UUID
    ward_id: UUID
    ward_code: str | None = None
    ward_name: str | None = None
    bed_number: str
    status: str
    bed_class: str | None = None
    is_active: bool


class BedBoardWard(BaseModel):
    """A ward plus its beds — the shape the ward/bed board renders."""

    ward: WardItem
    beds: list[BedItem] = []


class AttendantInfo(BaseModel):
    """Minimal next-of-kin contact captured at admission (DPDP-minimised)."""

    model_config = ConfigDict(str_strip_whitespace=True)

    name: str = Field(max_length=120)
    relation: str = Field(max_length=60)
    phone: str = Field(max_length=15)
    # Explicit consent for WhatsApp updates (D6) — separate from
    # capture_consent's DPDP data-processing consent; gates whether the
    # attendant service may message this number at all.
    whatsapp_opt_in: bool = False


class AdmissionItem(BaseModel):
    id: UUID
    patient_id: UUID
    patient_name: str
    patient_age: int | None = None
    patient_gender: str | None = None
    attending_doctor_id: UUID | None = None
    doctor_name: str | None = None
    ward_id: UUID | None = None
    ward_name: str | None = None
    bed_id: UUID | None = None
    bed_number: str | None = None
    status: str
    admission_diagnosis: str | None = None
    admitted_at: datetime
    discharged_at: datetime | None = None
    encounter_id: UUID | None = None
    billing_account_id: UUID | None = None
    # G1 admission-desk fields (nullable — Phase-0/nurse-portal admissions
    # never populate them).
    admission_no: str | None = None
    admission_type: str | None = None
    admission_source: str | None = None
    payer_mode: str | None = None
    expected_discharge_at: datetime | None = None
    attendant: AttendantInfo | None = None
    discharge_type: str | None = None
    discharge_notes: str | None = None


class TpaPreAuthInput(BaseModel):
    """TPA pre-auth step captured at admission time (D4 generic fields).

    Per-TPA quirks stay out of this shape — they land in the claim's
    ``nhcx_payload`` (E6 pattern) once the claim exists.
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    payer_id: UUID
    policy_no: str | None = Field(default=None, max_length=60)
    member_id: str | None = Field(default=None, max_length=60)
    sum_insured_paise: int | None = None
    estimated_cost_paise: int = Field(default=0, ge=0)
    preauth_no: str | None = Field(default=None, max_length=60)
    approved_amount_paise: int | None = None
    valid_until: date | None = None
    document_ref: str | None = Field(default=None, max_length=200)


class CreateAdmissionRequest(BaseModel):
    """Admit a patient into a bed.

    ``bed_id`` is optional so a patient can be admitted to the ward queue
    before a bed is assigned; assigning later flips the bed to ``occupied``.
    The G1 admission-desk fields below are all optional — the nurse
    portal's direct-admit flow keeps working with none of them set; the
    Front-Desk/IPD admit wizard populates them.
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    patient_id: UUID
    bed_id: UUID | None = None
    attending_doctor_id: UUID | None = None
    hospital_id: UUID | None = None
    admission_diagnosis: str | None = Field(default=None, max_length=500)
    encounter_id: UUID | None = None
    billing_account_id: UUID | None = None
    admission_type: str | None = None
    admission_source: str | None = None
    payer_mode: str | None = None
    expected_discharge_at: datetime | None = None
    attendant: AttendantInfo | None = None
    admission_request_id: UUID | None = None
    # When true, the service captures a DPDP consent row (purpose
    # "ipd_admission", timestamp + policy version) before persisting.
    capture_consent: bool = False
    # TPA pre-auth wizard step (D4) — requires billing_account_id to be set,
    # since a claim is always opened against a billing account.
    preauth: TpaPreAuthInput | None = None


class SetEddRequest(BaseModel):
    """Doctor sets/updates the expected discharge date — feeds the EDD
    queue (command-centre dashboard) and the nightly reminder job."""

    expected_discharge_at: datetime


class TransferRequest(BaseModel):
    """Move an admitted patient to a different bed."""

    bed_id: UUID
    reason: str | None = Field(default=None, max_length=200)


class DischargeAdmissionRequest(BaseModel):
    """Discharge an admitted patient.

    ``free_bed_to`` controls the post-discharge bed state: ``cleaning``
    (default, turnover) or ``vacant`` (immediately re-bookable).
    """

    free_bed_to: str = "cleaning"
    discharge_type: str = "routine"
    discharge_notes: str | None = Field(default=None, max_length=4000)


# ── Admission requests (G3) ─────────────────────────────────────────────────

class AdmissionRequestCreate(BaseModel):
    """A doctor's "advise admission" action on an encounter.

    ``requested_by`` is not client-supplied — the router stamps it from the
    caller's authenticated ``doctor_id`` so a doctor can only raise a
    request under their own name.
    """

    model_config = ConfigDict(str_strip_whitespace=True)

    patient_id: UUID
    encounter_id: UUID | None = None
    urgency: str = "routine"
    preferred_ward_type: str | None = None
    preferred_bed_class: str | None = None
    provisional_diagnosis: str | None = Field(default=None, max_length=500)


class AdmissionRequestDecision(BaseModel):
    """Approve or cancel a queued admission request.

    ``decided_by`` is not client-supplied — the router stamps it from the
    caller's authenticated ``user_id``.
    """

    notes: str | None = Field(default=None, max_length=500)


class AdmissionRequestItem(BaseModel):
    id: UUID
    patient_id: UUID
    patient_name: str
    encounter_id: UUID | None = None
    requested_by: UUID
    doctor_name: str | None = None
    urgency: str
    preferred_ward_type: str | None = None
    preferred_bed_class: str | None = None
    provisional_diagnosis: str | None = None
    status: str
    decided_by: UUID | None = None
    decided_at: datetime | None = None
    admission_id: UUID | None = None
    notes: str | None = None
    created_at: datetime


# ── Housekeeping (G5) ────────────────────────────────────────────────────────

class HousekeepingTaskItem(BaseModel):
    id: UUID
    bed_id: UUID
    bed_number: str | None = None
    ward_name: str | None = None
    admission_id: UUID | None = None
    status: str
    assigned_to: UUID | None = None
    started_at: datetime | None = None
    completed_at: datetime | None = None
    created_at: datetime


class HousekeepingTaskUpdate(BaseModel):
    """Move a turnover task through pending → in_progress → done."""

    status: str
    assigned_to: UUID | None = None


# ── Command-centre dashboard (subset of G10 — full analytics land in P3) ────

class IpdDashboard(BaseModel):
    hospital_id: UUID | None = None
    total_beds: int = 0
    occupied_beds: int = 0
    vacant_beds: int = 0
    cleaning_beds: int = 0
    blocked_beds: int = 0
    occupancy_pct: float = 0.0
    admissions_today: int = 0
    expected_discharges_today: int = 0
    expected_discharges_tomorrow: int = 0
    pending_admission_requests: int = 0
    pending_housekeeping_tasks: int = 0
    census: int = 0
    alos_days: float = 0.0


# ── Milestone discharge workflow (G6, Phase 3) ──────────────────────────────

class DischargeWorkflowItem(BaseModel):
    id: UUID
    admission_id: UUID
    state: str
    initiated_by: UUID | None = None
    initiated_at: datetime
    nursing_status: str
    nursing_cleared_by: UUID | None = None
    nursing_cleared_at: datetime | None = None
    pharmacy_status: str
    pharmacy_cleared_by: UUID | None = None
    pharmacy_cleared_at: datetime | None = None
    lab_status: str
    lab_cleared_by: UUID | None = None
    lab_cleared_at: datetime | None = None
    billing_status: str
    billing_cleared_by: UUID | None = None
    billing_cleared_at: datetime | None = None
    gate_pass_no: str | None = None
    completed_at: datetime | None = None


class ClearanceRequest(BaseModel):
    """Clear one discharge-workflow gate. ``clearance_type`` selects which."""

    clearance_type: Literal["nursing", "pharmacy", "lab", "billing"]


class FinalizeDischargeRequest(BaseModel):
    discharge_type: str = "routine"
    discharge_notes: str | None = Field(default=None, max_length=4000)
    free_bed_to: str = "cleaning"


class DischargeSummaryItem(BaseModel):
    id: UUID
    admission_id: UUID
    ai_draft: str | None = None
    final_text: str | None = None
    status: str
    signed_by: UUID | None = None
    signed_at: datetime | None = None
    created_at: datetime


class DischargeSummarySignRequest(BaseModel):
    final_text: str = Field(min_length=1, max_length=20000)


class DischargeFinalizeResult(AdmissionItem):
    """The discharged admission plus the gate pass issued on finalize."""

    gate_pass_no: str | None = None


class DischargeClearanceQueueItem(BaseModel):
    """One row of the pharmacy/lab "pending discharge clearances" worklist."""

    admission_id: UUID
    admission_no: str | None = None
    patient_name: str
    ward_name: str | None = None
    bed_number: str | None = None
    workflow_id: UUID
    workflow_state: str
    initiated_at: datetime


# ── Billing clearance (Phase 3, feeds the discharge billing gate) ──────────

class BillingClearanceStatus(BaseModel):
    """What the cashier sees before clearing the discharge billing gate."""

    admission_id: UUID
    billing_account_id: UUID | None = None
    outstanding_paise: int = 0
    is_clear: bool = True
    claim_status: str | None = None


# ── Patient-portal "My admission" card (Phase 3) ────────────────────────────

class PatientAdmissionCard(BaseModel):
    admission_id: UUID
    status: str
    ward_name: str | None = None
    bed_number: str | None = None
    doctor_name: str | None = None
    admitted_at: datetime
    discharged_at: datetime | None = None
    day_count: int
    billing_account_id: UUID | None = None
    # Populated only once the discharge summary is doctor-signed (HITL) —
    # never the unreviewed ``ai_draft``.
    discharge_summary_final_text: str | None = None
