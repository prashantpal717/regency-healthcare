"""Pydantic schemas for the Lab & Pathology portal (staff operations).

Covers the L1-B surface: browse the orderable test catalogue, create an
order, collect a barcoded specimen, and accession it into the lab. Result
entry, validation, and release land in L1-C.

Conventions: Pydantic v2, ``from_attributes`` on read models, money as
integer paise (mirrors the billing programme), enums serialised as their
string value.
"""

from __future__ import annotations

from datetime import datetime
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
