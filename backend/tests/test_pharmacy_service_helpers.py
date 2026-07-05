"""Tests for pharmacy_service's pure helpers + simple lookup/list endpoints.

Deliberately scoped to the self-contained pieces (priority scoring, lane
normalisation, expected-quantity heuristic, near-expiry check, status-step
mapping, invoice numbering, patient/drug typeahead, counter listing) rather
than the full pick→dispense→invoice state machine, which has its own
dedicated integration coverage elsewhere.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

import pytest

from app.models.drug import DrugForm, DrugMaster
from app.models.inventory import InventoryBatch
from app.models.pharmacy import PharmacyCounter, PharmacyLane
from app.models.prescription import FulfillmentStatus, PrescriptionItem
from app.services import pharmacy_service


def test_utcnow_is_tz_aware():
    now = pharmacy_service._utcnow()
    assert now.tzinfo is not None


def test_seconds_since_none_is_zero():
    assert pharmacy_service._seconds_since(None) == 0


def test_seconds_since_handles_naive_datetime_as_utc():
    naive = datetime.now(timezone.utc).replace(tzinfo=None) - timedelta(seconds=30)
    elapsed = pharmacy_service._seconds_since(naive)
    assert elapsed >= 30


@pytest.mark.parametrize(
    ("value", "expected"),
    [("p1", "p1"), ("p2", "p2"), ("p3", "p3"), (None, "p3"), ("bogus", "p3")],
)
def test_normalise_lane(value, expected):
    assert pharmacy_service._normalise_lane(value) == expected


def test_compute_priority_score_emergency_always_wins():
    assert pharmacy_service._compute_priority_score(
        "p3", 0, [], is_emergency=True
    ) == 99_999


def test_compute_priority_score_lane_base_and_elapsed_and_flags():
    score = pharmacy_service._compute_priority_score(
        "p2", 50, ["senior_citizen", "pediatric"], is_emergency=False
    )
    # p2 base 10_000 + 50//5=10 + senior_citizen(50) + pediatric(75)
    assert score == 10_000 + 10 + 50 + 75


def test_normalise_name_lowercases_and_collapses_whitespace():
    assert pharmacy_service._normalise_name("  Metformin   500mg ") == "metformin 500mg"
    assert pharmacy_service._normalise_name(None) == ""


def test_expected_quantity_frequency_heuristics():
    once = PrescriptionItem(drug_name="A", dosage="1", frequency="OD", duration_days=5)
    assert pharmacy_service._expected_quantity(once) == 5

    twice = PrescriptionItem(drug_name="A", dosage="1", frequency="BD", duration_days=5)
    assert pharmacy_service._expected_quantity(twice) == 10

    unrecognised = PrescriptionItem(drug_name="A", dosage="1", frequency="???", duration_days=None)
    assert pharmacy_service._expected_quantity(unrecognised) == 7  # default per_day=1, days=7


def test_is_near_expiry():
    assert pharmacy_service._is_near_expiry(None) is False

    # Pure function only reads .expiry_date — never persisted, so no need
    # to satisfy the model's NOT NULL FKs.
    far = InventoryBatch(expiry_date=date.today() + timedelta(days=90))
    assert pharmacy_service._is_near_expiry(far) is False

    near = InventoryBatch(expiry_date=date.today() + timedelta(days=10))
    assert pharmacy_service._is_near_expiry(near) is True


@pytest.mark.parametrize(("status", "expected_step"), [
    (FulfillmentStatus.pending.value, 0),
    (FulfillmentStatus.queued.value, 1),
    (FulfillmentStatus.in_preparation.value, 2),
    (FulfillmentStatus.ready.value, 3),
    (FulfillmentStatus.collected.value, 4),
    (FulfillmentStatus.cancelled.value, -1),
    ("unknown-status", 0),
])
def test_status_step_index(status, expected_step):
    assert pharmacy_service._status_step_index(status) == expected_step


def test_next_invoice_number_increments_within_the_same_day():
    first = pharmacy_service._next_invoice_number()
    second = pharmacy_service._next_invoice_number()
    assert first != second
    assert first.startswith(f"PH-{date.today().year}-")


@pytest.mark.asyncio
async def test_lookup_patients_filters_by_name(db, patient_with_consent):
    patient, _user = patient_with_consent
    all_rows = await pharmacy_service.lookup_patients(db)
    assert any(r["id"] == patient.id for r in all_rows)

    filtered = await pharmacy_service.lookup_patients(db, q=patient.full_name[:4])
    assert any(r["id"] == patient.id for r in filtered)

    none_found = await pharmacy_service.lookup_patients(db, q="zzz-no-such-patient-zzz")
    assert none_found == []


@pytest.mark.asyncio
async def test_lookup_drugs_filters_by_name_and_code(db):
    drug = DrugMaster(
        drug_code="RH-TESTDRUG-01", name_en="Testolol 50mg", generic_name="Testolol",
        strength="50mg", form=DrugForm.tablet, mrp_paise=1000,
    )
    db.add(drug)
    await db.commit()

    by_name = await pharmacy_service.lookup_drugs(db, q="testolol")
    assert any(d["id"] == drug.id for d in by_name)

    by_code = await pharmacy_service.lookup_drugs(db, q="RH-TESTDRUG")
    assert any(d["id"] == drug.id for d in by_code)

    none_found = await pharmacy_service.lookup_drugs(db, q="zzz-no-such-drug-zzz")
    assert none_found == []


@pytest.mark.asyncio
async def test_list_counters_filters_by_hospital_and_active(db, hospital):
    active = PharmacyCounter(
        hospital_id=hospital.id, lane=PharmacyLane.p1, counter_number=1,
        label_en="Counter 1", is_active=True,
    )
    inactive = PharmacyCounter(
        hospital_id=hospital.id, lane=PharmacyLane.p1, counter_number=2,
        label_en="Counter 2", is_active=False,
    )
    db.add_all([active, inactive])
    await db.commit()

    rows = await pharmacy_service.list_counters(db, hospital_id=hospital.id)
    ids = {r["id"] for r in rows}
    assert active.id in ids
    assert inactive.id not in ids


async def _make_drug(db, *, name_en, generic_name, code_suffix):
    drug = DrugMaster(
        drug_code=f"RH-{code_suffix}", name_en=name_en, generic_name=generic_name,
        strength="500mg", form=DrugForm.tablet, mrp_paise=1000,
    )
    db.add(drug)
    await db.flush()
    return drug


@pytest.mark.asyncio
async def test_resolve_drug_for_item_matches_exact_name_en(db):
    drug = await _make_drug(
        db, name_en="Metformin 500mg", generic_name="Metformin", code_suffix="M1"
    )
    await db.commit()

    item = PrescriptionItem(drug_name="Metformin 500mg", dosage="1", frequency="OD")
    resolved = await pharmacy_service._resolve_drug_for_item(db, item)
    assert resolved is not None
    assert resolved.id == drug.id


@pytest.mark.asyncio
async def test_resolve_drug_for_item_falls_back_to_startswith(db):
    drug = await _make_drug(
        db, name_en="Amoxicillin 250mg Cap", generic_name="Amoxicillin", code_suffix="A1"
    )
    await db.commit()

    item = PrescriptionItem(drug_name="Amoxicillin 250mg", dosage="1", frequency="OD")
    resolved = await pharmacy_service._resolve_drug_for_item(db, item)
    assert resolved is not None
    assert resolved.id == drug.id


@pytest.mark.asyncio
async def test_resolve_drug_for_item_falls_back_to_generic_name(db):
    drug = await _make_drug(
        db, name_en="Glycomet 500mg", generic_name="Metformin", code_suffix="G1"
    )
    await db.commit()

    item = PrescriptionItem(
        drug_name="Some Unknown Brand", generic_name="Metformin", dosage="1", frequency="OD",
    )
    resolved = await pharmacy_service._resolve_drug_for_item(db, item)
    assert resolved is not None
    assert resolved.id == drug.id


@pytest.mark.asyncio
async def test_resolve_drug_for_item_returns_none_when_nothing_matches(db):
    item = PrescriptionItem(drug_name="Zzz Nonexistent Drug", dosage="1", frequency="OD")
    assert await pharmacy_service._resolve_drug_for_item(db, item) is None


async def _make_batch(
    db, *, hospital, drug, expiry_offset_days, available, reserved=0, status=None
):
    from app.models.inventory import BatchStatus

    batch = InventoryBatch(
        drug_id=drug.id, hospital_id=hospital.id,
        batch_number=f"B-{expiry_offset_days}-{available}",
        expiry_date=date.today() + timedelta(days=expiry_offset_days),
        quantity_available=available, quantity_reserved=reserved,
        status=status or BatchStatus.active,
    )
    db.add(batch)
    await db.flush()
    return batch


@pytest.mark.asyncio
async def test_pick_fefo_batch_prefers_earliest_expiry_that_covers_the_need(db, hospital):
    drug = await _make_drug(
        db, name_en="Paracetamol 500mg", generic_name="Paracetamol", code_suffix="P1"
    )
    later = await _make_batch(
        db, hospital=hospital, drug=drug, expiry_offset_days=60, available=100
    )
    earlier = await _make_batch(
        db, hospital=hospital, drug=drug, expiry_offset_days=30, available=100
    )
    await db.commit()

    picked = await pharmacy_service._pick_fefo_batch(
        db, drug_id=drug.id, hospital_id=hospital.id, required_qty=10
    )
    assert picked is not None
    assert picked.id == earlier.id
    assert picked.id != later.id


@pytest.mark.asyncio
async def test_pick_fefo_batch_falls_back_to_any_batch_with_free_qty(db, hospital):
    drug = await _make_drug(
        db, name_en="Ibuprofen 400mg", generic_name="Ibuprofen", code_suffix="I1"
    )
    partial = await _make_batch(
        db, hospital=hospital, drug=drug, expiry_offset_days=30, available=5
    )
    await db.commit()

    picked = await pharmacy_service._pick_fefo_batch(
        db, drug_id=drug.id, hospital_id=hospital.id, required_qty=50
    )
    assert picked is not None
    assert picked.id == partial.id


@pytest.mark.asyncio
async def test_pick_fefo_batch_returns_none_when_no_stock(db, hospital):
    drug = await _make_drug(
        db, name_en="Cetirizine 10mg", generic_name="Cetirizine", code_suffix="C1"
    )
    await db.commit()

    picked = await pharmacy_service._pick_fefo_batch(
        db, drug_id=drug.id, hospital_id=hospital.id, required_qty=1
    )
    assert picked is None
