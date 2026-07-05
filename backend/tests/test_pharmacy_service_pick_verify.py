"""Tests for pharmacy_service.pick_order + verify_item_scan — the
pharmacist pick + barcode-verify steps of the dispensing screen.

pick_order: idempotent re-pick, invalid-status guard, FEFO reservation on
a successful pick. verify_item_scan: wrong-status guard, unresolved-drug
mismatch, unknown-code mismatch, wrong-drug mismatch, and a matching scan
by both drug_code and barcode.
"""

from __future__ import annotations

import uuid
from datetime import date, timedelta

import pytest
from sqlalchemy import select

from app.models.drug import DrugForm, DrugMaster
from app.models.inventory import BatchStatus, InventoryBatch
from app.models.prescription import (
    FulfillmentStatus,
    Prescription,
    PrescriptionFulfillment,
    PrescriptionItem,
    PrescriptionStatus,
    ValidationStatus,
)
from app.services import pharmacy_service


async def _make_fulfillment_with_item(db, patient, doctor, hospital, *, status, drug=None):
    rx = Prescription(
        patient_id=patient.id, doctor_id=doctor.id, status=PrescriptionStatus.active,
        prescribed_at=date.today(),
    )
    db.add(rx)
    await db.flush()
    item = PrescriptionItem(
        prescription_id=rx.id,
        drug_name=drug.name_en if drug else "Not In Catalogue Drug",
        dosage="1 tab", frequency="OD", duration_days=5,
    )
    db.add(item)
    fulfillment = PrescriptionFulfillment(
        prescription_id=rx.id, status=status,
        validation_status=ValidationStatus.passed, hospital_id=hospital.id,
    )
    db.add(fulfillment)
    await db.commit()
    await db.refresh(item)
    return fulfillment, item


async def _make_drug_with_batch(db, hospital, *, name_en, drug_code, barcode=None, qty=50):
    drug = DrugMaster(
        drug_code=drug_code, name_en=name_en, generic_name=name_en.split()[0],
        strength="5mg", form=DrugForm.tablet, mrp_paise=1500, barcode=barcode,
    )
    db.add(drug)
    await db.flush()
    db.add(InventoryBatch(
        drug_id=drug.id, hospital_id=hospital.id, batch_number=f"B-{drug_code}",
        expiry_date=date.today() + timedelta(days=60),
        quantity_available=qty, quantity_reserved=0, status=BatchStatus.active,
    ))
    await db.commit()
    return drug


@pytest.mark.asyncio
async def test_pick_order_reserves_fefo_stock_and_advances_status(
    db, patient_with_consent, doctor, hospital
):
    patient, user = patient_with_consent
    drug = await _make_drug_with_batch(
        db, hospital, name_en="Losartan 50mg", drug_code="RH-PICK-01"
    )
    fulfillment, _item = await _make_fulfillment_with_item(
        db, patient, doctor, hospital, status=FulfillmentStatus.queued, drug=drug,
    )

    detail = await pharmacy_service.pick_order(db, fulfillment.id, user.id)
    assert detail["items"][0]["batch_number"] == "B-RH-PICK-01"

    await db.refresh(fulfillment)
    assert fulfillment.status == FulfillmentStatus.in_preparation
    assert fulfillment.picked_at is not None

    batch = (await db.get(InventoryBatch, detail["items"][0]["batch_id"]))
    assert batch.quantity_reserved == 5  # OD x 5 days


@pytest.mark.asyncio
async def test_pick_order_is_idempotent_when_already_in_preparation(
    db, patient_with_consent, doctor, hospital
):
    patient, user = patient_with_consent
    fulfillment, _item = await _make_fulfillment_with_item(
        db, patient, doctor, hospital, status=FulfillmentStatus.in_preparation,
    )
    detail = await pharmacy_service.pick_order(db, fulfillment.id, user.id)
    assert detail["fulfillment_id"] == fulfillment.id


@pytest.mark.asyncio
async def test_pick_order_rejects_invalid_status(db, patient_with_consent, doctor, hospital):
    patient, user = patient_with_consent
    fulfillment, _item = await _make_fulfillment_with_item(
        db, patient, doctor, hospital, status=FulfillmentStatus.collected,
    )
    with pytest.raises(pharmacy_service.PharmacyError):
        await pharmacy_service.pick_order(db, fulfillment.id, user.id)


@pytest.mark.asyncio
async def test_verify_item_scan_rejects_when_not_in_preparation(
    db, patient_with_consent, doctor, hospital
):
    patient, _user = patient_with_consent
    fulfillment, item = await _make_fulfillment_with_item(
        db, patient, doctor, hospital, status=FulfillmentStatus.queued,
    )
    with pytest.raises(pharmacy_service.PharmacyError):
        await pharmacy_service.verify_item_scan(
            db, fulfillment.id, item_id=item.id, barcode=None, drug_code="X",
        )


@pytest.mark.asyncio
async def test_verify_item_scan_flags_unresolved_drug(db, patient_with_consent, doctor, hospital):
    patient, _user = patient_with_consent
    fulfillment, item = await _make_fulfillment_with_item(
        db, patient, doctor, hospital, status=FulfillmentStatus.in_preparation,
    )
    result = await pharmacy_service.verify_item_scan(
        db, fulfillment.id, item_id=item.id, barcode=None, drug_code="ANY",
    )
    assert result["matched"] is False
    assert result["item"] is None


@pytest.mark.asyncio
async def test_verify_item_scan_matches_by_drug_code(db, patient_with_consent, doctor, hospital):
    patient, _user = patient_with_consent
    drug = await _make_drug_with_batch(
        db, hospital, name_en="Losartan 50mg", drug_code="RH-SCAN-01"
    )
    fulfillment, item = await _make_fulfillment_with_item(
        db, patient, doctor, hospital, status=FulfillmentStatus.in_preparation, drug=drug,
    )
    result = await pharmacy_service.verify_item_scan(
        db, fulfillment.id, item_id=item.id, barcode=None, drug_code="RH-SCAN-01",
    )
    assert result["matched"] is True
    assert result["item"]["drug_id"] == drug.id


@pytest.mark.asyncio
async def test_verify_item_scan_matches_by_barcode(db, patient_with_consent, doctor, hospital):
    patient, _user = patient_with_consent
    drug = await _make_drug_with_batch(
        db, hospital, name_en="Losartan 50mg", drug_code="RH-SCAN-02", barcode="8901234567890",
    )
    fulfillment, item = await _make_fulfillment_with_item(
        db, patient, doctor, hospital, status=FulfillmentStatus.in_preparation, drug=drug,
    )
    result = await pharmacy_service.verify_item_scan(
        db, fulfillment.id, item_id=item.id, barcode="8901234567890", drug_code=None,
    )
    assert result["matched"] is True


@pytest.mark.asyncio
async def test_verify_item_scan_rejects_unknown_code(db, patient_with_consent, doctor, hospital):
    patient, _user = patient_with_consent
    drug = await _make_drug_with_batch(
        db, hospital, name_en="Losartan 50mg", drug_code="RH-SCAN-03"
    )
    fulfillment, item = await _make_fulfillment_with_item(
        db, patient, doctor, hospital, status=FulfillmentStatus.in_preparation, drug=drug,
    )
    result = await pharmacy_service.verify_item_scan(
        db, fulfillment.id, item_id=item.id, barcode="0000000000000", drug_code=None,
    )
    assert result["matched"] is False


@pytest.mark.asyncio
async def test_verify_item_scan_rejects_wrong_drug(db, patient_with_consent, doctor, hospital):
    patient, _user = patient_with_consent
    expected_drug = await _make_drug_with_batch(
        db, hospital, name_en="Losartan 50mg", drug_code="RH-SCAN-04",
    )
    await _make_drug_with_batch(
        db, hospital, name_en="Metoprolol 25mg", drug_code="RH-SCAN-05",
    )
    fulfillment, item = await _make_fulfillment_with_item(
        db, patient, doctor, hospital, status=FulfillmentStatus.in_preparation, drug=expected_drug,
    )
    result = await pharmacy_service.verify_item_scan(
        db, fulfillment.id, item_id=item.id, barcode=None, drug_code="RH-SCAN-05",
    )
    assert result["matched"] is False


@pytest.mark.asyncio
async def test_verify_item_scan_rejects_item_not_on_this_order(
    db, patient_with_consent, doctor, hospital
):
    patient, _user = patient_with_consent
    fulfillment, _item = await _make_fulfillment_with_item(
        db, patient, doctor, hospital, status=FulfillmentStatus.in_preparation,
    )
    with pytest.raises(pharmacy_service.PharmacyError):
        await pharmacy_service.verify_item_scan(
            db, fulfillment.id, item_id=uuid.uuid4(), barcode=None, drug_code="X",
        )


@pytest.mark.asyncio
async def test_cancel_order_rolls_back_reservation_from_in_preparation(
    db, patient_with_consent, doctor, hospital
):
    patient, user = patient_with_consent
    drug = await _make_drug_with_batch(
        db, hospital, name_en="Losartan 50mg", drug_code="RH-CANCEL-01"
    )
    fulfillment, _item = await _make_fulfillment_with_item(
        db, patient, doctor, hospital, status=FulfillmentStatus.queued, drug=drug,
    )
    await pharmacy_service.pick_order(db, fulfillment.id, user.id)

    batch = (
        await db.execute(select(InventoryBatch).where(InventoryBatch.drug_id == drug.id))
    ).scalar_one()
    assert batch.quantity_reserved > 0

    await pharmacy_service.cancel_order(
        db, fulfillment.id, reason="Patient declined", user_id=user.id,
    )

    await db.refresh(fulfillment)
    assert fulfillment.status == FulfillmentStatus.cancelled
    assert fulfillment.cancellation_reason == "Patient declined"
    assert fulfillment.cancelled_at is not None

    await db.refresh(batch)
    assert batch.quantity_reserved == 0


@pytest.mark.asyncio
async def test_cancel_order_from_queued_status_needs_no_rollback(
    db, patient_with_consent, doctor, hospital
):
    patient, user = patient_with_consent
    fulfillment, _item = await _make_fulfillment_with_item(
        db, patient, doctor, hospital, status=FulfillmentStatus.queued,
    )
    await pharmacy_service.cancel_order(
        db, fulfillment.id, reason="Doctor cancelled", user_id=user.id,
    )
    await db.refresh(fulfillment)
    assert fulfillment.status == FulfillmentStatus.cancelled


@pytest.mark.asyncio
async def test_cancel_order_rejects_already_collected(db, patient_with_consent, doctor, hospital):
    patient, user = patient_with_consent
    fulfillment, _item = await _make_fulfillment_with_item(
        db, patient, doctor, hospital, status=FulfillmentStatus.collected,
    )
    with pytest.raises(pharmacy_service.PharmacyError):
        await pharmacy_service.cancel_order(
            db, fulfillment.id, reason="too late", user_id=user.id,
        )


@pytest.mark.asyncio
async def test_cancel_order_rejects_already_cancelled(db, patient_with_consent, doctor, hospital):
    patient, user = patient_with_consent
    fulfillment, _item = await _make_fulfillment_with_item(
        db, patient, doctor, hospital, status=FulfillmentStatus.cancelled,
    )
    with pytest.raises(pharmacy_service.PharmacyError):
        await pharmacy_service.cancel_order(
            db, fulfillment.id, reason="dup", user_id=user.id,
        )
