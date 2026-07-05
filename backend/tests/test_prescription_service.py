"""Tests for prescription_service — the digital prescription + pharmacy
fulfillment/refill lifecycle (patient-facing lists/detail, pharmacy queue,
fulfillment status transitions)."""

from __future__ import annotations

import uuid
from datetime import date

import pytest

from app.models.prescription import (
    FulfillmentStatus,
    Prescription,
    PrescriptionFulfillment,
    PrescriptionItem,
    PrescriptionStatus,
)
from app.services import prescription_service


async def _make_prescription(db, patient, doctor, *, refills=1):
    rx = Prescription(
        patient_id=patient.id, doctor_id=doctor.id, status=PrescriptionStatus.active,
        prescribed_at=date.today(), refills_remaining=refills,
    )
    db.add(rx)
    await db.flush()
    db.add(PrescriptionItem(
        prescription_id=rx.id, drug_name="Metformin", dosage="500mg", frequency="OD",
    ))
    fulfillment = PrescriptionFulfillment(prescription_id=rx.id, status=FulfillmentStatus.pending)
    db.add(fulfillment)
    await db.commit()
    return rx, fulfillment


@pytest.mark.asyncio
async def test_get_prescriptions_lists_with_fulfillment_status(db, patient_with_consent, doctor):
    patient, _user = patient_with_consent
    await _make_prescription(db, patient, doctor)

    rows = await prescription_service.get_prescriptions(patient.id, db)
    assert len(rows) == 1
    assert rows[0]["item_count"] == 1
    assert rows[0]["fulfillment_status"] == "pending"
    assert rows[0]["doctor_name"] == doctor.full_name


@pytest.mark.asyncio
async def test_get_prescriptions_filters_by_status(db, patient_with_consent, doctor):
    patient, _user = patient_with_consent
    await _make_prescription(db, patient, doctor)

    rows = await prescription_service.get_prescriptions(patient.id, db, status="expired")
    assert rows == []


@pytest.mark.asyncio
async def test_get_prescription_detail_returns_none_when_missing(db):
    assert await prescription_service.get_prescription_detail(uuid.uuid4(), db) is None


@pytest.mark.asyncio
async def test_get_prescription_detail_includes_items_and_fulfillments(
    db, patient_with_consent, doctor
):
    patient, _user = patient_with_consent
    rx, _fulfillment = await _make_prescription(db, patient, doctor)

    detail = await prescription_service.get_prescription_detail(rx.id, db)
    assert detail is not None
    assert len(detail["items"]) == 1
    assert detail["items"][0]["drug_name"] == "Metformin"
    assert len(detail["fulfillments"]) == 1
    assert detail["refill_requests"] == []


@pytest.mark.asyncio
async def test_request_refill_succeeds_when_refills_remain(db, patient_with_consent, doctor):
    patient, _user = patient_with_consent
    rx, _fulfillment = await _make_prescription(db, patient, doctor, refills=2)

    refill = await prescription_service.request_refill(rx.id, patient.id, db)
    assert refill is not None
    assert refill.status.value == "pending"


@pytest.mark.asyncio
async def test_request_refill_rejects_wrong_patient(db, patient_with_consent, doctor):
    patient, _user = patient_with_consent
    rx, _fulfillment = await _make_prescription(db, patient, doctor, refills=2)

    assert await prescription_service.request_refill(rx.id, uuid.uuid4(), db) is None


@pytest.mark.asyncio
async def test_request_refill_rejects_when_none_remaining(db, patient_with_consent, doctor):
    patient, _user = patient_with_consent
    rx, _fulfillment = await _make_prescription(db, patient, doctor, refills=0)

    assert await prescription_service.request_refill(rx.id, patient.id, db) is None


@pytest.mark.asyncio
async def test_get_pharmacy_queue_filters_by_status(db, patient_with_consent, doctor):
    patient, _user = patient_with_consent
    _rx, fulfillment = await _make_prescription(db, patient, doctor)

    pending_rows = await prescription_service.get_pharmacy_queue(db, status="pending")
    assert any(r["id"] == fulfillment.id for r in pending_rows)

    ready_rows = await prescription_service.get_pharmacy_queue(db, status="ready")
    assert not any(r["id"] == fulfillment.id for r in ready_rows)


@pytest.mark.asyncio
async def test_update_fulfillment_status_sets_dispensed_and_collected_timestamps(
    db, patient_with_consent, doctor
):
    patient, _user = patient_with_consent
    _rx, fulfillment = await _make_prescription(db, patient, doctor)

    ok = await prescription_service.update_fulfillment_status(fulfillment.id, "dispensing", db)
    assert ok is True
    await db.refresh(fulfillment)
    assert fulfillment.status == FulfillmentStatus.dispensing
    assert fulfillment.dispensed_at is not None

    ok2 = await prescription_service.update_fulfillment_status(fulfillment.id, "collected", db)
    assert ok2 is True
    await db.refresh(fulfillment)
    assert fulfillment.collected_at is not None


@pytest.mark.asyncio
async def test_update_fulfillment_status_returns_false_when_missing(db):
    assert await prescription_service.update_fulfillment_status(uuid.uuid4(), "ready", db) is False
