"""Pydantic v2 request/response DTOs for the Blood Bank portal (Phase 0–1).

Contracts for ``/api/blood-bank/*``. Read models set
``from_attributes=True`` so they serialise straight from ORM rows. Enum-typed
fields serialise to their string values (e.g. ``"A+"``, ``"available"``).

The service layer owns business rules (eligibility, FEFO, the screening HITL
gate); these schemas only shape the wire payloads and do light input
validation.
"""

from __future__ import annotations

from datetime import date, datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field

from app.models.blood_bank import (
    BloodGroup,
    BloodRequestStatus,
    BloodUnitStatus,
    CampStatus,
    ComponentType,
    CrossmatchMethod,
    CrossmatchResult,
    CrossmatchStatus,
    DeferralType,
    DonationStatus,
    DonationType,
    DonorStatus,
    ReactionSeverity,
    ReactionType,
    RequestPriority,
    ScreeningResult,
    ScreeningStatus,
    TransfusionStatus,
)
from app.models.patient import Gender

# ── Donors ──────────────────────────────────────────────────────────────────


class DonorCreate(BaseModel):
    """Request body for ``POST /api/blood-bank/donors``."""

    full_name: str = Field(..., min_length=2, max_length=120)
    blood_group: Optional[BloodGroup] = None
    date_of_birth: Optional[date] = None
    gender: Optional[Gender] = None
    mobile: Optional[str] = Field(None, max_length=15)
    email: Optional[str] = Field(None, max_length=120)
    address_line1: Optional[str] = None
    city: Optional[str] = None
    district: Optional[str] = None
    state: Optional[str] = None
    pincode: Optional[str] = Field(None, max_length=10)
    occupation: Optional[str] = None
    weight_kg: Optional[Decimal] = None
    last_donation_date: Optional[date] = None
    registered_hospital_id: Optional[UUID] = None
    patient_id: Optional[UUID] = None
    # DPDP donor consent — must be captured at registration.
    consent_data_processing: bool = False


class DonorUpdate(BaseModel):
    """Partial update for a donor profile. Only provided fields are written."""

    full_name: Optional[str] = Field(None, min_length=2, max_length=120)
    blood_group: Optional[BloodGroup] = None
    date_of_birth: Optional[date] = None
    gender: Optional[Gender] = None
    mobile: Optional[str] = Field(None, max_length=15)
    email: Optional[str] = Field(None, max_length=120)
    address_line1: Optional[str] = None
    city: Optional[str] = None
    district: Optional[str] = None
    state: Optional[str] = None
    pincode: Optional[str] = Field(None, max_length=10)
    occupation: Optional[str] = None
    weight_kg: Optional[Decimal] = None


class DonorDeferRequest(BaseModel):
    """Defer or reinstate a donor. ``action`` = ``defer`` | ``reinstate``."""

    action: str = Field(..., pattern="^(defer|reinstate)$")
    deferral_type: DeferralType = DeferralType.temporary
    reason: Optional[str] = Field(None, max_length=300)
    deferred_until: Optional[date] = None


class DonorEligibility(BaseModel):
    """Computed eligibility verdict shown on the donor card + collection form."""

    eligible: bool
    reasons: list[str] = []
    next_eligible_date: Optional[date] = None


class DonorListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    donor_code: str
    full_name: str
    blood_group: Optional[BloodGroup] = None
    gender: Optional[Gender] = None
    mobile: Optional[str] = None
    status: DonorStatus
    total_donations: int
    last_donation_date: Optional[date] = None


class DonorDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    donor_code: str
    patient_id: Optional[UUID] = None
    full_name: str
    blood_group: Optional[BloodGroup] = None
    date_of_birth: Optional[date] = None
    gender: Optional[Gender] = None
    mobile: Optional[str] = None
    email: Optional[str] = None
    address_line1: Optional[str] = None
    city: Optional[str] = None
    district: Optional[str] = None
    state: Optional[str] = None
    pincode: Optional[str] = None
    occupation: Optional[str] = None
    weight_kg: Optional[Decimal] = None
    last_donation_date: Optional[date] = None
    total_donations: int
    status: DonorStatus
    deferral_type: DeferralType
    deferral_reason: Optional[str] = None
    deferred_until: Optional[date] = None
    registered_hospital_id: Optional[UUID] = None
    consent_data_processing: bool
    consent_policy_version: Optional[str] = None
    created_at: Optional[datetime] = None
    eligibility: Optional[DonorEligibility] = None


# ── Donations ─────────────────────────────────────────────────────────────────


class DonationCreate(BaseModel):
    """Request body for ``POST /api/blood-bank/donations`` (record a collection)."""

    donor_id: UUID
    hospital_id: Optional[UUID] = None
    donation_type: DonationType = DonationType.voluntary
    bag_number: Optional[str] = Field(None, max_length=40)
    volume_ml: Optional[int] = Field(None, ge=0, le=1000)
    # Pre-donation eligibility vitals (NABH donor examination record).
    hemoglobin: Optional[Decimal] = None
    bp_systolic: Optional[int] = None
    bp_diastolic: Optional[int] = None
    pulse: Optional[int] = None
    weight_kg: Optional[Decimal] = None
    temperature_c: Optional[Decimal] = None
    camp_name: Optional[str] = Field(None, max_length=120)
    camp_id: Optional[UUID] = None
    notes: Optional[str] = None


class ComponentSpec(BaseModel):
    """One component to prepare when separating a donation into units."""

    component_type: ComponentType
    volume_ml: Optional[int] = Field(None, ge=0, le=1000)
    storage_location: Optional[str] = Field(None, max_length=60)


class SeparateRequest(BaseModel):
    """Request body for ``POST /api/blood-bank/donations/{id}/separate``."""

    components: list[ComponentSpec] = Field(..., min_length=1)


class DonationListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    donation_code: str
    donor_id: UUID
    donor_name: Optional[str] = None
    blood_group: Optional[BloodGroup] = None
    donation_type: DonationType
    donation_date: datetime
    status: DonationStatus
    screening_status: Optional[ScreeningStatus] = None
    unit_count: int = 0


class DonationDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    donation_code: str
    donor_id: UUID
    donor_name: Optional[str] = None
    donor_code: Optional[str] = None
    hospital_id: Optional[UUID] = None
    donation_type: DonationType
    donation_date: datetime
    bag_number: Optional[str] = None
    blood_group: Optional[BloodGroup] = None
    volume_ml: Optional[int] = None
    hemoglobin: Optional[Decimal] = None
    bp_systolic: Optional[int] = None
    bp_diastolic: Optional[int] = None
    pulse: Optional[int] = None
    weight_kg: Optional[Decimal] = None
    temperature_c: Optional[Decimal] = None
    status: DonationStatus
    camp_name: Optional[str] = None
    notes: Optional[str] = None
    created_at: Optional[datetime] = None
    screening: Optional["ScreeningDetail"] = None
    units: list["UnitListItem"] = []


# ── Screening (self-contained typing + TTI, with HITL release gate) ───────────


class ScreeningResultEntry(BaseModel):
    """Request body for ``POST /api/blood-bank/donations/{id}/screening``.

    Captures the confirmatory ABO group and the five mandatory TTI markers.
    Leaves the screening in ``entered`` status, awaiting officer review.
    """

    abo_group: Optional[BloodGroup] = None
    hiv: ScreeningResult = ScreeningResult.pending
    hbsag: ScreeningResult = ScreeningResult.pending
    hcv: ScreeningResult = ScreeningResult.pending
    syphilis: ScreeningResult = ScreeningResult.pending
    malaria: ScreeningResult = ScreeningResult.pending
    remarks: Optional[str] = Field(None, max_length=300)


class ScreeningReviewRequest(BaseModel):
    """HITL gate body for ``POST .../screening/review``.

    ``action`` = ``accept`` (release units to inventory) | ``reject`` (discard).
    A reject — or any reactive marker — discards every unit from the donation.
    """

    action: str = Field(..., pattern="^(accept|reject)$")
    remarks: Optional[str] = Field(None, max_length=300)


class ScreeningDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    donation_id: UUID
    abo_group: Optional[BloodGroup] = None
    hiv: ScreeningResult
    hbsag: ScreeningResult
    hcv: ScreeningResult
    syphilis: ScreeningResult
    malaria: ScreeningResult
    status: ScreeningStatus
    tested_at: Optional[datetime] = None
    reviewed_at: Optional[datetime] = None
    remarks: Optional[str] = None


# ── Units / inventory ─────────────────────────────────────────────────────────


class UnitListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    unit_number: str
    donation_id: UUID
    component_type: ComponentType
    blood_group: BloodGroup
    volume_ml: Optional[int] = None
    collected_at: datetime
    expiry_date: datetime
    status: BloodUnitStatus
    storage_location: Optional[str] = None
    # Computed convenience flags for the inventory board.
    days_to_expiry: Optional[int] = None
    is_expiring_soon: bool = False


class UnitDiscardRequest(BaseModel):
    """Request body for ``POST /api/blood-bank/units/{id}/discard``."""

    reason: str = Field(..., min_length=2, max_length=200)


class StockCell(BaseModel):
    """Available-unit count for one (component, group) bucket."""

    component_type: ComponentType
    blood_group: BloodGroup
    available: int


class BloodBankMetrics(BaseModel):
    """KPI roll-up for the blood-bank dashboard header."""

    total_donors: int
    active_donors: int
    available_units: int
    quarantine_units: int
    reserved_units: int
    expiring_soon: int          # available units within the expiry window
    expired_units: int
    pending_screening: int      # donations awaiting result entry or review
    donations_today: int
    # Available units grouped by blood group (for the stock-by-group chart).
    by_group: dict[str, int] = {}
    # Full (component × group) availability grid.
    stock_grid: list[StockCell] = []
    # Phase 2 — open clinical requests awaiting fulfilment.
    open_requests: int = 0


# ══════════════════════════════════════════════════════════════════════════════
# Phase 2 — clinical transfusion loop
# ══════════════════════════════════════════════════════════════════════════════


class RequestCreate(BaseModel):
    """Request body for ``POST /api/blood-bank/requests``."""

    patient_id: UUID
    component_type: ComponentType
    blood_group: BloodGroup
    units_required: int = Field(1, ge=1, le=20)
    priority: RequestPriority = RequestPriority.routine
    ordered_by: Optional[UUID] = None
    hospital_id: Optional[UUID] = None
    account_id: Optional[UUID] = None
    indication: Optional[str] = Field(None, max_length=300)
    required_by: Optional[datetime] = None
    notes: Optional[str] = None


class EnterCrossmatchRequest(BaseModel):
    """Technician crossmatch entry for one reserved unit."""

    method: CrossmatchMethod = CrossmatchMethod.immediate_spin
    result: CrossmatchResult
    remarks: Optional[str] = Field(None, max_length=300)


class ReviewActionRequest(BaseModel):
    """HITL accept/reject body (shared by crossmatch review)."""

    action: str = Field(..., pattern="^(accept|reject)$")
    remarks: Optional[str] = Field(None, max_length=300)


class TransfusionActionRequest(BaseModel):
    """Advance a bedside transfusion. ``action`` = start | complete | stop."""

    action: str = Field(..., pattern="^(start|complete|stop)$")


class ReactionReportRequest(BaseModel):
    """Report a transfusion adverse reaction (haemovigilance)."""

    reaction_type: ReactionType
    severity: ReactionSeverity
    symptoms: Optional[str] = None
    action_taken: Optional[str] = None


class RequestListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    request_code: str
    patient_id: UUID
    patient_name: Optional[str] = None
    component_type: ComponentType
    blood_group: BloodGroup
    units_required: int
    priority: RequestPriority
    status: BloodRequestStatus
    indication: Optional[str] = None
    required_by: Optional[datetime] = None
    created_at: Optional[datetime] = None


class CrossmatchOut(BaseModel):
    id: UUID
    unit_id: UUID
    unit_number: str
    unit_group: BloodGroup
    unit_status: BloodUnitStatus
    component_type: ComponentType
    method: CrossmatchMethod
    result: CrossmatchResult
    status: CrossmatchStatus
    remarks: Optional[str] = None


class ReactionOut(BaseModel):
    id: UUID
    reaction_type: ReactionType
    severity: ReactionSeverity
    symptoms: Optional[str] = None
    action_taken: Optional[str] = None
    onset_at: Optional[datetime] = None


class TransfusionOut(BaseModel):
    id: UUID
    transfusion_code: str
    unit_id: UUID
    unit_number: str
    status: TransfusionStatus
    issued_at: Optional[datetime] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    charge_paise: Optional[int] = None
    reactions: list[ReactionOut] = []


class RequestDetail(BaseModel):
    id: UUID
    request_code: str
    patient_id: UUID
    patient_name: Optional[str] = None
    patient_group: Optional[str] = None
    ordered_by: Optional[UUID] = None
    hospital_id: Optional[UUID] = None
    component_type: ComponentType
    blood_group: BloodGroup
    units_required: int
    priority: RequestPriority
    status: BloodRequestStatus
    indication: Optional[str] = None
    required_by: Optional[datetime] = None
    account_id: Optional[UUID] = None
    notes: Optional[str] = None
    created_at: Optional[datetime] = None
    crossmatches: list[CrossmatchOut] = []
    transfusions: list[TransfusionOut] = []


class ReserveResponse(BaseModel):
    reserved: int


# ══════════════════════════════════════════════════════════════════════════════
# Phase 3 — analytics + operational alerts
# ══════════════════════════════════════════════════════════════════════════════


class DailyPoint(BaseModel):
    date: str
    count: int


class AnalyticsResponse(BaseModel):
    """Read-only analytics roll-up for the blood-bank analytics dashboard."""

    window_days: int
    donations_in_window: int
    requests_in_window: int
    units_requested: int
    units_issued: int
    wastage_rate: float
    wasted_units: int
    total_units: int
    avg_tat_hours: float
    retention_rate: float
    repeat_donors: int
    total_donors: int
    component_distribution: dict[str, int] = {}
    group_distribution: dict[str, int] = {}
    daily_collections: list[DailyPoint] = []
    requests_by_status: dict[str, int] = {}
    requests_by_priority: dict[str, int] = {}


class LowStockCell(BaseModel):
    blood_group: str
    available: int


class ExpiringUnit(BaseModel):
    unit_number: str
    component_type: str
    blood_group: str
    expiry_date: str
    days_to_expiry: int


class RecallDonor(BaseModel):
    donor_code: str
    full_name: str
    blood_group: Optional[str] = None
    last_donation_date: Optional[str] = None


class AlertsResponse(BaseModel):
    """Operational alert surface (low stock, expiring units, recall candidates)."""

    low_stock: list[LowStockCell] = []
    expiring: list[ExpiringUnit] = []
    expiring_count: int = 0
    recall_donors: list[RecallDonor] = []
    recall_count: int = 0


# ══════════════════════════════════════════════════════════════════════════════
# Phase 3b — donation camps
# ══════════════════════════════════════════════════════════════════════════════


class CampCreate(BaseModel):
    """Request body for ``POST /api/blood-bank/camps``."""

    name: str = Field(..., min_length=2, max_length=160)
    scheduled_date: date
    hospital_id: Optional[UUID] = None
    location: Optional[str] = Field(None, max_length=255)
    organizer: Optional[str] = Field(None, max_length=160)
    target_units: Optional[int] = Field(None, ge=0, le=10000)
    notes: Optional[str] = None


class CampStatusUpdate(BaseModel):
    """Transition a camp's status."""

    status: str = Field(..., pattern="^(planned|active|completed|cancelled)$")


class PublicAvailabilityCell(BaseModel):
    """One blood group's public-facing availability (no PII)."""

    blood_group: str
    available: int
    status: str  # out | low | available


class PatientDonorCard(BaseModel):
    """Patient-portal donor card for a linked patient."""

    is_donor: bool
    donor_code: Optional[str] = None
    blood_group: Optional[str] = None
    total_donations: Optional[int] = None
    last_donation_date: Optional[date] = None
    status: Optional[str] = None
    eligible: Optional[bool] = None
    next_eligible_date: Optional[date] = None


class PatientBloodRequest(BaseModel):
    """Patient-facing view of a blood request raised for them."""

    request_code: str
    component_type: ComponentType
    blood_group: BloodGroup
    units_required: int
    units_issued: int
    priority: RequestPriority
    status: BloodRequestStatus
    created_at: Optional[datetime] = None


class CampItem(BaseModel):
    """Camp row/detail with aggregated stats."""

    model_config = ConfigDict(from_attributes=True)

    id: UUID
    camp_code: str
    name: str
    hospital_id: Optional[UUID] = None
    location: Optional[str] = None
    organizer: Optional[str] = None
    scheduled_date: date
    target_units: Optional[int] = None
    status: CampStatus
    notes: Optional[str] = None
    created_at: Optional[datetime] = None
    donations: int = 0
    donors: int = 0
    units_collected: int = 0


DonationDetail.model_rebuild()
