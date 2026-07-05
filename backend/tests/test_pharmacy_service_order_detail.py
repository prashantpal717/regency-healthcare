"""Tests for pharmacy_service.get_order_detail — the dispensing-screen payload.

Covers the missing-fulfillment None branch, and the happy path where an
item's drug resolves to a catalogue row with a pickable FEFO batch vs. one
that doesn't resolve at all (falls back to the raw prescription-item text).
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta

import pytest

from app.models.drug import DrugForm, DrugMaster
from app.models.inventory import BatchStatus, InventoryBatch
from app.models.prescription import (
    Prescription,
    PrescriptionFulfillment,
    PrescriptionItem,
    PrescriptionStatus,
    ValidationStatus,
)
from app.services import pharmacy_service


@pytest.mark.asyncio
async def test_get_order_detail_returns_none_when_missing(db):
    assert await pharmacy_service.get_order_detail(db, uuid.uuid4()) is None


@pytest.mark.asyncio
async def test_get_order_detail_resolves_drug_and_batch(db, patient_with_consent, doctor, hospital):
    patient, _user = patient_with_consent
    drug = DrugMaster(
        drug_code="RH-ORDDET-01", name_en="Amlodipine 5mg", generic_name="Amlodipine",
        strength="5mg", form=DrugForm.tablet, mrp_paise=2000,
    )
    db.add(drug)
    await db.flush()
    db.add(InventoryBatch(
        drug_id=drug.id, hospital_id=hospital.id, batch_number="B-ORDDET-1",
        expiry_date=date.today() + timedelta(days=60),
        quantity_available=50, quantity_reserved=0, status=BatchStatus.active,
    ))

    rx = Prescription(
        patient_id=patient.id, doctor_id=doctor.id, status=PrescriptionStatus.active,
        prescribed_at=date.today(),
    )
    db.add(rx)
    await db.flush()
    db.add(PrescriptionItem(
        prescription_id=rx.id, drug_name="Amlodipine 5mg", dosage="1 tab",
        frequency="OD", duration_days=10,
    ))
    fulfillment = PrescriptionFulfillment(
        prescription_id=rx.id, status=pharmacy_service.FulfillmentStatus.queued,
        validation_status=ValidationStatus.passed, hospital_id=hospital.id, lane="p2",
    )
    db.add(fulfillment)
    await db.commit()

    detail = await pharmacy_service.get_order_detail(db, fulfillment.id)
    assert detail is not None
    assert detail["patient_id"] == patient.id
    assert detail["lane"] == "p2"
    assert len(detail["items"]) == 1
    item = detail["items"][0]
    assert item["drug_name"] == "Amlodipine 5mg"
    assert item["quantity"] == 10
    assert item["batch_number"] == "B-ORDDET-1"
    assert item["near_expiry"] is False


@pytest.mark.asyncio
async def test_get_order_detail_falls_back_to_raw_text_when_drug_unresolved(
    db, patient_with_consent, doctor
):
    patient, _user = patient_with_consent
    rx = Prescription(
        patient_id=patient.id, doctor_id=doctor.id, status=PrescriptionStatus.active,
        prescribed_at=date.today(),
    )
    db.add(rx)
    await db.flush()
    db.add(PrescriptionItem(
        prescription_id=rx.id, drug_name="Not In Catalogue Drug", dosage="1 tab", frequency="OD",
    ))
    fulfillment = PrescriptionFulfillment(
        prescription_id=rx.id, status=pharmacy_service.FulfillmentStatus.queued,
        validation_status=ValidationStatus.passed, lane="p3",
    )
    db.add(fulfillment)
    await db.commit()

    detail = await pharmacy_service.get_order_detail(db, fulfillment.id)
    item = detail["items"][0]
    assert item["drug_id"] is None
    assert item["drug_name"] == "Not In Catalogue Drug"
    assert item["batch_id"] is None
    assert item["mrp_paise"] == 0
