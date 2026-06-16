"""Integration tests for nurse-portal Phase 3 — Medication Administration Record.

Covers: frequency parsing → slot generation, idempotent schedule, ward-wide
'meds due' list, the administer/held/missed state machine (and the held/missed
reason requirement), and the full HTTP flow.
"""

from __future__ import annotations

import datetime as dt

import pytest

from app.models.ipd import Bed, BedStatus, Ward, WardType
from app.models.medication import Medication, MedicationStatus
from app.services import ipd_service, nurse_mar_service
from app.services.nurse_mar_service import _slots_for_frequency


@pytest.fixture
async def admitted_with_med(db, patient_with_consent, hospital, doctor):
    ward = Ward(
        hospital_id=hospital.id, code="GW1", name_en="General Ward 1",
        ward_type=WardType.general,
    )
    db.add(ward)
    await db.flush()
    bed = Bed(ward_id=ward.id, bed_number="GW1-01", status=BedStatus.vacant)
    db.add(bed)
    await db.flush()
    patient, _user = patient_with_consent
    adm = await ipd_service.create_admission(
        db, patient_id=patient.id, bed_id=bed.id,
        attending_doctor_id=doctor.id, hospital_id=hospital.id,
    )
    db.add(
        Medication(
            patient_id=patient.id, name="Ceftriaxone 1g", dose="1 g",
            frequency="Twice daily", status=MedicationStatus.active,
            prescribed_at=dt.date.today() - dt.timedelta(days=1),
        )
    )
    await db.flush()
    return adm, hospital, patient


def test_frequency_parser():
    assert len(_slots_for_frequency("Twice daily")) == 2
    assert len(_slots_for_frequency("BD")) == 2
    assert len(_slots_for_frequency("Three times daily")) == 3
    assert len(_slots_for_frequency("QID")) == 4
    assert len(_slots_for_frequency("Once daily")) == 1
    assert _slots_for_frequency("PRN") == []  # PRN is not auto-scheduled


@pytest.mark.asyncio
async def test_schedule_is_generated_and_idempotent(db, admitted_with_med):
    adm, _hospital, _patient = admitted_with_med
    from uuid import UUID

    mar1 = await nurse_mar_service.get_admission_mar(db, UUID(str(adm["id"])))
    assert len(mar1["administrations"]) == 2  # BD → 2 doses
    assert all(a["status"] == "due" for a in mar1["administrations"])

    # Re-fetching the same day must not duplicate doses.
    mar2 = await nurse_mar_service.get_admission_mar(db, UUID(str(adm["id"])))
    assert len(mar2["administrations"]) == 2


@pytest.mark.asyncio
async def test_list_due_ward_wide(db, admitted_with_med):
    _adm, hospital, _patient = admitted_with_med
    due = await nurse_mar_service.list_due(db, hospital_id=hospital.id)
    assert len(due) == 2
    assert due[0]["drug_name"] == "Ceftriaxone 1g"
    assert due[0]["patient_name"] == "Test Patient"
    assert due[0]["bed"] == "GW1-01"


@pytest.mark.asyncio
async def test_administer_dose(db, admitted_with_med):
    adm, hospital, _patient = admitted_with_med
    from uuid import UUID

    mar = await nurse_mar_service.get_admission_mar(db, UUID(str(adm["id"])))
    dose_id = mar["administrations"][0]["id"]

    given = await nurse_mar_service.record_administration(
        db, UUID(dose_id), action="given", route="oral"
    )
    assert given["status"] == "given"
    assert given["administered_at"] is not None

    # Re-recording the same dose is rejected.
    with pytest.raises(ValueError, match="already been recorded"):
        await nurse_mar_service.record_administration(db, UUID(dose_id), action="given")

    # One dose left due.
    due = await nurse_mar_service.list_due(db, hospital_id=hospital.id)
    assert len(due) == 1


@pytest.mark.asyncio
async def test_hold_requires_reason(db, admitted_with_med):
    adm, _hospital, _patient = admitted_with_med
    from uuid import UUID

    mar = await nurse_mar_service.get_admission_mar(db, UUID(str(adm["id"])))
    dose_id = mar["administrations"][0]["id"]

    with pytest.raises(ValueError, match="reason is required"):
        await nurse_mar_service.record_administration(db, UUID(dose_id), action="held")

    held = await nurse_mar_service.record_administration(
        db, UUID(dose_id), action="held", reason="Patient NPO for surgery",
    )
    assert held["status"] == "held"
    assert held["reason"] == "Patient NPO for surgery"


@pytest.mark.asyncio
async def test_http_mar_flow(client, db, admitted_with_med):
    adm, hospital, _patient = admitted_with_med

    due = await client.get("/api/nurse/mar", params={"hospital_id": str(hospital.id)})
    assert due.status_code == 200
    rows = due.json()
    assert len(rows) == 2

    rec = await client.post(
        f"/api/nurse/mar/{rows[0]['id']}", json={"action": "given", "route": "oral"}
    )
    assert rec.status_code == 200, rec.text
    assert rec.json()["status"] == "given"

    # held without a reason → 400
    bad = await client.post(f"/api/nurse/mar/{rows[1]['id']}", json={"action": "held"})
    assert bad.status_code == 400

    detail = await client.get(f"/api/nurse/admissions/{adm['id']}/mar")
    assert detail.status_code == 200
    statuses = {a["status"] for a in detail.json()["administrations"]}
    assert "given" in statuses
