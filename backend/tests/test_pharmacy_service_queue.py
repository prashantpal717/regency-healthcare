"""Tests for pharmacy_service.get_lane_grouped_queue — the 3-lane (P1/P2/P3)
pharmacy dashboard payload.

Covers legacy-row backfill (missing lane/priority_score computed and
persisted on the fly), emergency lane pinning, SLA-breach flagging, and
the hospital_id filter. Fulfillments are seeded with
validation_status=passed so the lazy-auto-validate branch (already
covered by test_pharmacy_validation.py) is skipped here.
"""

from __future__ import annotations

from datetime import date, timedelta

import pytest

from app.models.prescription import (
    FulfillmentStatus,
    Prescription,
    PrescriptionFulfillment,
    PrescriptionItem,
    PrescriptionStatus,
    ValidationStatus,
)
from app.services import pharmacy_service


async def _make_fulfillment(
    db, patient, doctor, *, lane=None, is_emergency=False, queued_seconds_ago=0,
    sla_target_seconds=None, hospital_id=None,
):
    rx = Prescription(
        patient_id=patient.id, doctor_id=doctor.id, status=PrescriptionStatus.active,
        prescribed_at=date.today(),
    )
    db.add(rx)
    await db.flush()
    db.add(PrescriptionItem(
        prescription_id=rx.id, drug_name="Metformin", dosage="500mg", frequency="OD",
    ))
    queued_at = pharmacy_service._utcnow() - timedelta(seconds=queued_seconds_ago)
    fulfillment = PrescriptionFulfillment(
        prescription_id=rx.id, status=FulfillmentStatus.queued,
        validation_status=ValidationStatus.passed,
        hospital_id=hospital_id, lane=lane, is_emergency=is_emergency,
        queued_at=queued_at,
        sla_target_seconds=sla_target_seconds or 2700,
    )
    db.add(fulfillment)
    await db.commit()
    return fulfillment


@pytest.mark.asyncio
async def test_backfills_missing_lane_and_priority_score(db, patient_with_consent, doctor):
    patient, _user = patient_with_consent
    fulfillment = await _make_fulfillment(db, patient, doctor, lane=None)

    result = await pharmacy_service.get_lane_grouped_queue(db)
    p3_orders = result["p3"]["orders"]
    assert any(o["fulfillment_id"] == fulfillment.id for o in p3_orders)

    await db.refresh(fulfillment)
    assert fulfillment.lane == "p3"
    assert fulfillment.priority_score >= 0


@pytest.mark.asyncio
async def test_emergency_order_lands_in_p1_with_max_score(db, patient_with_consent, doctor):
    patient, _user = patient_with_consent
    fulfillment = await _make_fulfillment(db, patient, doctor, lane="p1", is_emergency=True)

    result = await pharmacy_service.get_lane_grouped_queue(db)
    p1_orders = result["p1"]["orders"]
    match = next(o for o in p1_orders if o["fulfillment_id"] == fulfillment.id)
    assert match["priority_score"] == 99_999
    assert match["is_emergency"] is True


@pytest.mark.asyncio
async def test_sla_breach_flagged_when_elapsed_exceeds_target(db, patient_with_consent, doctor):
    patient, _user = patient_with_consent
    fulfillment = await _make_fulfillment(
        db, patient, doctor, lane="p2", queued_seconds_ago=3600, sla_target_seconds=60,
    )

    result = await pharmacy_service.get_lane_grouped_queue(db)
    match = next(o for o in result["p2"]["orders"] if o["fulfillment_id"] == fulfillment.id)
    assert match["sla_breached"] is True


@pytest.mark.asyncio
async def test_hospital_id_filters_the_queue(db, patient_with_consent, doctor, hospital):
    patient, _user = patient_with_consent
    in_hospital = await _make_fulfillment(
        db, patient, doctor, lane="p3", hospital_id=hospital.id,
    )
    other = await _make_fulfillment(db, patient, doctor, lane="p3", hospital_id=None)

    result = await pharmacy_service.get_lane_grouped_queue(db, hospital_id=hospital.id)
    ids = {o["fulfillment_id"] for o in result["p3"]["orders"]}
    assert in_hospital.id in ids
    assert other.id not in ids


@pytest.mark.asyncio
async def test_lanes_sorted_by_priority_score_descending(db, patient_with_consent, doctor):
    patient, _user = patient_with_consent
    low = await _make_fulfillment(db, patient, doctor, lane="p3", queued_seconds_ago=5)
    high = await _make_fulfillment(db, patient, doctor, lane="p3", queued_seconds_ago=500)

    result = await pharmacy_service.get_lane_grouped_queue(db)
    ids_in_order = [o["fulfillment_id"] for o in result["p3"]["orders"]]
    assert ids_in_order.index(high.id) < ids_in_order.index(low.id)
