"""Tests for the pharmacy prescription validation pipeline (spec F2).

Covers the six-step pipeline's branch outcomes — passed/warned/flagged/
invalid — and that each step's finding drives the overall status per
the module's own severity table.
"""

from __future__ import annotations

from datetime import date

import pytest

from app.models.drug import DrugForm, DrugInteraction, DrugMaster, InteractionSeverity
from app.models.prescription import (
    FulfillmentStatus,
    Prescription,
    PrescriptionFulfillment,
    PrescriptionItem,
    PrescriptionStatus,
)
from app.services import pharmacy_validation


async def _make_rx_and_fulfillment(db, patient, doctor, *, items):
    rx = Prescription(
        patient_id=patient.id, doctor_id=doctor.id,
        status=PrescriptionStatus.active, prescribed_at=date.today(),
    )
    db.add(rx)
    await db.flush()
    for it in items:
        db.add(PrescriptionItem(prescription_id=rx.id, **it))
    fulfillment = PrescriptionFulfillment(
        prescription_id=rx.id, status=FulfillmentStatus.pending,
    )
    db.add(fulfillment)
    await db.commit()
    return rx, fulfillment


async def _make_drug(db, *, name_en="Metformin 500mg", max_qty=90, allow_duplicate=False):
    drug = DrugMaster(
        drug_code=f"RH-{name_en[:4].upper()}-{date.today().isoformat()}",
        name_en=name_en, generic_name="Metformin", strength="500mg",
        form=DrugForm.tablet, mrp_paise=5000, max_single_dispense_qty=max_qty,
        allow_duplicate=allow_duplicate,
    )
    db.add(drug)
    await db.flush()
    return drug


@pytest.mark.asyncio
async def test_clean_prescription_passes(db, patient_with_consent, doctor):
    patient, _user = patient_with_consent
    await _make_drug(db, name_en="Metformin 500mg")
    _rx, fulfillment = await _make_rx_and_fulfillment(
        db, patient, doctor,
        items=[{
            "drug_name": "Metformin 500mg", "dosage": "1 tab", "frequency": "OD",
            "duration_days": 7,
        }],
    )

    result = await pharmacy_validation.validate_fulfillment(db, fulfillment.id)
    assert result["validation_status"] == "passed"
    assert result["senior_review_required"] is False
    # schema, drug_master, safe_quantity, duplicate, interaction, patient
    assert len(result["findings"]) == 6


@pytest.mark.asyncio
async def test_empty_prescription_is_invalid_via_critical_schema_fail(
    db, patient_with_consent, doctor
):
    patient, _user = patient_with_consent
    _rx, fulfillment = await _make_rx_and_fulfillment(db, patient, doctor, items=[])

    result = await pharmacy_validation.validate_fulfillment(db, fulfillment.id)
    assert result["validation_status"] == "invalid"
    assert result["senior_review_required"] is True


@pytest.mark.asyncio
async def test_missing_dosage_fails_schema_but_not_critical(db, patient_with_consent, doctor):
    patient, _user = patient_with_consent
    await _make_drug(db, name_en="Ibuprofen 400mg")
    _rx, fulfillment = await _make_rx_and_fulfillment(
        db, patient, doctor,
        items=[{"drug_name": "Ibuprofen 400mg", "dosage": "", "frequency": "BD"}],
    )

    result = await pharmacy_validation.validate_fulfillment(db, fulfillment.id)
    schema_finding = next(f for f in result["findings"] if f["step"] == "schema")
    assert schema_finding["result"] == "fail"
    assert schema_finding["severity"] is None
    assert result["validation_status"] == "flagged"


@pytest.mark.asyncio
async def test_unresolved_drug_warns_drug_master(db, patient_with_consent, doctor):
    patient, _user = patient_with_consent
    _rx, fulfillment = await _make_rx_and_fulfillment(
        db, patient, doctor,
        items=[{"drug_name": "Not In Catalogue XYZ", "dosage": "1 tab", "frequency": "OD"}],
    )

    result = await pharmacy_validation.validate_fulfillment(db, fulfillment.id)
    dm_finding = next(f for f in result["findings"] if f["step"] == "drug_master")
    assert dm_finding["result"] == "warn"
    assert result["validation_status"] == "warned"


@pytest.mark.asyncio
async def test_quantity_over_safe_limit_flags(db, patient_with_consent, doctor):
    patient, _user = patient_with_consent
    await _make_drug(db, name_en="Codeine 30mg", max_qty=5)
    _rx, fulfillment = await _make_rx_and_fulfillment(
        db, patient, doctor,
        items=[{
            "drug_name": "Codeine 30mg", "dosage": "1 tab", "frequency": "QID",
            "duration_days": 10,  # 4/day * 10 = 40 > max 5
        }],
    )

    result = await pharmacy_validation.validate_fulfillment(db, fulfillment.id)
    qty_finding = next(f for f in result["findings"] if f["step"] == "safe_quantity")
    assert qty_finding["result"] == "fail"
    assert result["validation_status"] == "flagged"


@pytest.mark.asyncio
async def test_duplicate_prescription_within_7_days_warns(db, patient_with_consent, doctor):
    patient, _user = patient_with_consent
    await _make_drug(db, name_en="Atorvastatin 10mg", allow_duplicate=False)

    # An earlier active prescription for the same drug, 2 days ago.
    await _make_rx_and_fulfillment(
        db, patient, doctor,
        items=[{"drug_name": "Atorvastatin 10mg", "dosage": "1 tab", "frequency": "OD"}],
    )
    _rx2, fulfillment2 = await _make_rx_and_fulfillment(
        db, patient, doctor,
        items=[{"drug_name": "Atorvastatin 10mg", "dosage": "1 tab", "frequency": "OD"}],
    )

    result = await pharmacy_validation.validate_fulfillment(db, fulfillment2.id)
    dup_finding = next(f for f in result["findings"] if f["step"] == "duplicate")
    assert dup_finding["result"] == "warn"


@pytest.mark.asyncio
async def test_critical_drug_interaction_makes_it_invalid(db, patient_with_consent, doctor):
    patient, _user = patient_with_consent
    warfarin = await _make_drug(db, name_en="Warfarin 5mg")
    aspirin = await _make_drug(db, name_en="Aspirin 75mg")
    db.add(DrugInteraction(
        drug_a_id=warfarin.id, drug_b_id=aspirin.id, severity=InteractionSeverity.critical,
        message_en="Major bleeding risk",
    ))
    await db.commit()

    _rx, fulfillment = await _make_rx_and_fulfillment(
        db, patient, doctor,
        items=[
            {"drug_name": "Warfarin 5mg", "dosage": "1 tab", "frequency": "OD"},
            {"drug_name": "Aspirin 75mg", "dosage": "1 tab", "frequency": "OD"},
        ],
    )

    result = await pharmacy_validation.validate_fulfillment(db, fulfillment.id)
    inter_finding = next(f for f in result["findings"] if f["step"] == "drug_interaction")
    assert inter_finding["result"] == "fail"
    assert inter_finding["severity"] == "critical"
    assert result["validation_status"] == "invalid"


@pytest.mark.asyncio
async def test_deactivated_patient_user_fails_patient_step(db, patient_with_consent, doctor):
    patient, user = patient_with_consent
    user.is_active = False
    await db.flush()
    await _make_drug(db, name_en="Paracetamol 500mg")
    _rx, fulfillment = await _make_rx_and_fulfillment(
        db, patient, doctor,
        items=[{"drug_name": "Paracetamol 500mg", "dosage": "1 tab", "frequency": "OD"}],
    )

    result = await pharmacy_validation.validate_fulfillment(db, fulfillment.id)
    patient_finding = next(f for f in result["findings"] if f["step"] == "patient")
    assert patient_finding["result"] == "fail"


@pytest.mark.asyncio
async def test_persist_false_does_not_mutate_the_fulfillment(db, patient_with_consent, doctor):
    patient, _user = patient_with_consent
    await _make_drug(db, name_en="Cetirizine 10mg")
    _rx, fulfillment = await _make_rx_and_fulfillment(
        db, patient, doctor,
        items=[{"drug_name": "Cetirizine 10mg", "dosage": "1 tab", "frequency": "OD"}],
    )

    await pharmacy_validation.validate_fulfillment(db, fulfillment.id, persist=False)
    await db.refresh(fulfillment)
    assert fulfillment.validation_status.value == "pending"
