"""Pydantic schemas for the Lab & Pathology portal (staff operations).

Covers the L1-B surface: browse the orderable test catalogue, create an
order, collect a barcoded specimen, and accession it into the lab. Result
entry, validation, and release land in L1-C.

Conventions: Pydantic v2, ``from_attributes`` on read models, money as
integer paise (mirrors the billing programme), enums serialised as their
string value.
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


# ── Catalogue ─────────────────────────────────────────────────────────────


class TestCatalogItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    code: str
    loinc_code: str | None = None
    name_en: str
    name_hi: str | None = None
    department: str
    specimen_type: str | None = None
    container_type: str | None = None
    unit: str | None = None
    tat_minutes: int
    is_panel: bool
    requires_fasting: bool
    # Resolved from the linked tariff (integer paise). None = not separately billed.
    price_paise: int | None = None


# ── Order creation ──────────────────────────────────────────────────────────


class CreateOrderRequest(BaseModel):
    patient_id: UUID
    test_ids: list[UUID] = Field(..., min_length=1)
    priority: str = "routine"  # routine | urgent | stat
    ordered_by: UUID | None = None       # doctor id
    encounter_id: UUID | None = None
    hospital_id: UUID | None = None
    account_id: UUID | None = None       # billing account, if already open
    clinical_notes: str | None = None


# ── Read models ─────────────────────────────────────────────────────────────


class LabOrderItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    test_id: UUID
    test_code: str
    test_name_en: str
    test_name_hi: str | None = None
    department: str
    status: str
    sla_target_seconds: int
    queued_at: datetime | None = None
    collected_at: datetime | None = None
    received_at: datetime | None = None
    result_at: datetime | None = None
    validated_at: datetime | None = None
    released_at: datetime | None = None
    tat_seconds: int | None = None
    referred_to: str | None = None
    report_id: UUID | None = None


class SpecimenOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    barcode: str
    accession_number: str | None = None
    container_type: str | None = None
    collection_site: str | None = None
    status: str
    rejection_reason: str | None = None
    collected_at: datetime | None = None
    received_at: datetime | None = None


class LabOrderDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    patient_id: UUID
    patient_name: str | None = None
    priority: str
    status: str
    clinical_notes: str | None = None
    fasting_confirmed: bool = False
    collection_type: str = "lab"
    home_address: str | None = None
    scheduled_at: datetime | None = None
    ordered_by_name: str | None = None
    hospital_name: str | None = None
    account_id: UUID | None = None
    created_at: datetime | None = None
    items: list[LabOrderItemOut] = []
    specimens: list[SpecimenOut] = []


class LabOrderListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    patient_name: str | None = None
    priority: str
    status: str
    test_count: int
    created_at: datetime | None = None


# ── Mutations on a specimen ───────────────────────────────────────────────


class CollectSpecimenRequest(BaseModel):
    barcode: str = Field(..., min_length=1)
    container_type: str | None = None
    collection_site: str | None = None
    fasting_confirmed: bool | None = None


class AccessionRequest(BaseModel):
    # Either scan the barcode or pass the specimen id directly.
    barcode: str | None = None
    specimen_id: UUID | None = None


class RejectSpecimenRequest(BaseModel):
    reason: str = Field(..., min_length=1)


# ── Result entry (L1-C) ───────────────────────────────────────────────────


class AnalyteField(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    test_id: UUID
    code: str
    name_en: str
    name_hi: str | None = None
    loinc_code: str | None = None
    unit: str | None = None
    ref_low: float | None = None
    ref_high: float | None = None
    critical_low: float | None = None
    critical_high: float | None = None
    method: str | None = None


class ResultEntryForm(BaseModel):
    order_item_id: UUID
    test_name_en: str
    test_name_hi: str | None = None
    is_panel: bool
    status: str
    patient_name: str | None = None
    patient_age: int | None = None
    patient_sex: str
    analytes: list[AnalyteField] = []


class ResultValueIn(BaseModel):
    test_id: UUID
    value: float
    method: str | None = None


class EnterResultsRequest(BaseModel):
    results: list[ResultValueIn] = Field(..., min_length=1)
    report_date: date | None = None


# ── Validation + report detail (L1-C) ─────────────────────────────────────


class ResultItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    loinc_code: str | None = None
    test_name_en: str
    test_name_hi: str | None = None
    value: float
    unit: str
    reference_min: float | None = None
    reference_max: float | None = None
    status: str
    method: str | None = None


class LabReportStaffDetail(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    order_id: UUID | None = None
    order_item_id: UUID | None = None
    patient_id: UUID
    patient_name: str | None = None
    panel_name: str
    panel_name_hi: str | None = None
    status: str
    report_date: date
    has_critical: bool = False
    accession_number: str | None = None
    hospital_name: str | None = None
    validated_by_name: str | None = None
    validated_at: datetime | None = None
    released_at: datetime | None = None
    tat_seconds: int | None = None
    autoverified: bool = False
    ai_enriched: bool = False
    summary_en: str | None = None
    summary_hi: str | None = None
    items: list[ResultItemOut] = []


class PendingValidationItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    report_id: UUID
    panel_name: str
    patient_name: str | None = None
    has_critical: bool = False
    report_date: date
    accession_number: str | None = None


class ValidateReportRequest(BaseModel):
    action: str  # "accept" | "reject"
    validated_by: UUID | None = None      # pathologist (doctor) id
    summary_en: str | None = None         # optional HITL edit before sign-out
    summary_hi: str | None = None
    reason: str | None = None             # rejection reason


# ── Patient live tracker (L1-E) ───────────────────────────────────────────


class PatientTrackerItem(BaseModel):
    test_name_en: str
    test_name_hi: str | None = None
    status: str


class PatientTrackerOrder(BaseModel):
    id: UUID
    priority: str
    status: str
    step: int
    total_steps: int = 5
    created_at: datetime | None = None
    hospital_name: str | None = None
    tests: list[PatientTrackerItem] = []


# ── Audit feed (L1-E) ─────────────────────────────────────────────────────


class LabAuditEntry(BaseModel):
    id: str
    timestamp: datetime
    user_id: str | None = None
    user_email: str | None = None
    action: str
    resource_type: str
    resource_id: str | None = None
    metadata: dict[str, Any] = Field(default_factory=dict)


class LabAuditPage(BaseModel):
    rows: list[LabAuditEntry]
    total: int
    page: int
    size: int


# ── Analyzer ingest + simulation (L2-A/B) ──────────────────────────────────


class AnalyzerReading(BaseModel):
    code: str          # LOINC or catalogue test code
    value: float


class AnalyzerIngestRequest(BaseModel):
    barcode: str
    protocol: str = "hl7"          # hl7 | astm | manual | simulator
    raw: str | None = None         # raw HL7/ASTM message text
    readings: list[AnalyzerReading] | None = None  # pre-parsed (optional)
    analyzer_name: str | None = None
    autoverify: bool = False


class SimulateRunRequest(BaseModel):
    mode: str = "normal"           # normal | abnormal | critical
    autoverify: bool = True


class AnalyzerIngestResponse(BaseModel):
    analyzer_result_id: UUID
    status: str
    result_count: int
    matched_order_id: UUID | None = None
    report_ids: list[str] = []
    message: str | None = None


class InterpretationDraft(BaseModel):
    summary_en: str
    summary_hi: str
    ai_enriched: bool


# ── Dashboard metrics + display board (L2-D) ───────────────────────────────


class LabMetrics(BaseModel):
    pending_collection: int
    in_lab: int
    awaiting_signout: int
    released_today: int
    avg_tat_minutes: float
    sla_breaches: int


class DisplayReadyItem(BaseModel):
    accession_number: str
    panel_name: str
    released_at: datetime | None = None


class LabDisplayBoard(BaseModel):
    ready: list[DisplayReadyItem] = []
    in_lab: int
    awaiting_signout: int
    released_today: int


# ── Quality control (L3-A) ─────────────────────────────────────────────────


class QcMaterialItem(BaseModel):
    id: UUID
    name: str
    level: str
    test_id: UUID
    test_name: str | None = None
    lot_number: str | None = None
    target_mean: float
    target_sd: float
    unit: str | None = None
    latest_status: str | None = None
    latest_run_at: datetime | None = None


class RecordQcRunRequest(BaseModel):
    material_id: UUID
    measured_value: float
    comment: str | None = None


class QcRunResult(BaseModel):
    id: UUID
    material_id: UUID
    measured_value: float
    z_score: float
    status: str
    westgard_flags: list[str] = []
    run_at: datetime | None = None


class LjPoint(BaseModel):
    run_at: datetime | None = None
    value: float
    z_score: float
    status: str
    westgard_flags: list[str] = []


class LeveyJennings(BaseModel):
    material_id: UUID
    name: str
    level: str
    unit: str | None = None
    target_mean: float
    target_sd: float
    points: list[LjPoint] = []


# ── Reagent lots (L3-B) ────────────────────────────────────────────────────


class ReagentLotItem(BaseModel):
    id: UUID
    name: str
    lot_number: str
    vendor: str | None = None
    test_id: UUID | None = None
    test_name: str | None = None
    unit: str | None = None
    quantity_on_hand: int
    reorder_level: int
    received_date: date | None = None
    expiry_date: date | None = None
    status: str


class CreateReagentLotRequest(BaseModel):
    name: str
    lot_number: str
    test_id: UUID | None = None
    vendor: str | None = None
    unit: str | None = None
    quantity_on_hand: int = 0
    reorder_level: int = 5
    received_date: date | None = None
    expiry_date: date | None = None


class AdjustReagentRequest(BaseModel):
    delta: int


# ── Home collection + referral (L3-C) ──────────────────────────────────────


class HomeCollectionRequest(BaseModel):
    home_address: str
    scheduled_at: datetime | None = None


class HomeCollectionItem(BaseModel):
    id: UUID
    patient_name: str | None = None
    priority: str
    status: str
    home_address: str | None = None
    scheduled_at: datetime | None = None
    created_at: datetime | None = None


class ReferItemRequest(BaseModel):
    external_lab: str


# ── Histopathology / cytology (L3-E) ───────────────────────────────────────


class HistopathCaseItem(BaseModel):
    id: UUID
    patient_id: UUID
    patient_name: str | None = None
    accession_number: str | None = None
    specimen_type: str
    clinical_history: str | None = None
    gross_description: str | None = None
    microscopic_description: str | None = None
    diagnosis: str | None = None
    status: str
    pathologist_name: str | None = None
    reported_at: datetime | None = None
    created_at: datetime | None = None


class CreateHistopathRequest(BaseModel):
    patient_id: UUID
    specimen_type: str
    clinical_history: str | None = None
    order_id: UUID | None = None
    hospital_id: UUID | None = None


class UpdateHistopathRequest(BaseModel):
    gross_description: str | None = None
    microscopic_description: str | None = None
    diagnosis: str | None = None
    status: str | None = None


class ReportHistopathRequest(BaseModel):
    pathologist_id: UUID | None = None
