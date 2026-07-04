"""Tests for the pharmacy/lab "pending discharge clearances" worklist hooks
(IPD portal Phase 3) — GET /api/pharmacy/discharge-clearances and
GET /api/lab/discharge-clearances surface admissions still waiting on that
team's gate, and drop off once the gate clears.
"""

from __future__ import annotations

import pytest

from app.models.ipd import Bed, Ward, WardType
from app.services import ipd_discharge_service, ipd_service


@pytest.fixture
async def admitted(db, patient_with_consent, hospital):
    patient, _user = patient_with_consent
    ward = Ward(
        hospital_id=hospital.id, code="DCQ", name_en="Clearance Queue Ward",
        ward_type=WardType.general,
    )
    db.add(ward)
    await db.flush()
    bed = Bed(ward_id=ward.id, bed_number="Q01")
    db.add(bed)
    await db.flush()
    return await ipd_service.create_admission(
        db, patient_id=patient.id, bed_id=bed.id, hospital_id=hospital.id,
    )


@pytest.mark.asyncio
async def test_pharmacy_queue_lists_pending_and_drops_after_clear(client, db, admitted):
    admission_id = admitted["id"]
    await ipd_discharge_service.initiate(db, admission_id)
    await db.commit()

    resp = await client.get("/api/pharmacy/discharge-clearances")
    assert resp.status_code == 200, resp.text
    ids = [row["admission_id"] for row in resp.json()]
    assert str(admission_id) in ids

    await ipd_discharge_service.clear(
        db, admission_id, clearance_type="pharmacy", cleared_by=None
    )
    await db.commit()

    resp2 = await client.get("/api/pharmacy/discharge-clearances")
    ids2 = [row["admission_id"] for row in resp2.json()]
    assert str(admission_id) not in ids2


@pytest.mark.asyncio
async def test_lab_queue_lists_pending_and_drops_after_clear(client, db, admitted):
    admission_id = admitted["id"]
    await ipd_discharge_service.initiate(db, admission_id)
    await db.commit()

    resp = await client.get("/api/lab/discharge-clearances")
    assert resp.status_code == 200, resp.text
    ids = [row["admission_id"] for row in resp.json()]
    assert str(admission_id) in ids

    await ipd_discharge_service.clear(db, admission_id, clearance_type="lab", cleared_by=None)
    await db.commit()

    resp2 = await client.get("/api/lab/discharge-clearances")
    ids2 = [row["admission_id"] for row in resp2.json()]
    assert str(admission_id) not in ids2


@pytest.mark.asyncio
async def test_completed_discharge_drops_off_both_queues(client, db, admitted):
    admission_id = admitted["id"]
    await ipd_discharge_service.initiate(db, admission_id)
    for clearance_type in ("nursing", "pharmacy", "lab", "billing"):
        await ipd_discharge_service.clear(
            db, admission_id, clearance_type=clearance_type, cleared_by=None
        )
    await ipd_discharge_service.sign_summary(
        db, admission_id, final_text="Discharge summary text", signed_by=None
    )
    await ipd_discharge_service.finalize(db, admission_id)
    await db.commit()

    pharmacy = await client.get("/api/pharmacy/discharge-clearances")
    lab = await client.get("/api/lab/discharge-clearances")
    assert str(admission_id) not in [row["admission_id"] for row in pharmacy.json()]
    assert str(admission_id) not in [row["admission_id"] for row in lab.json()]
