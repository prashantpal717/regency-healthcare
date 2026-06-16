"""Integration tests for the Nurse portal (Phase 1) — ward board + vitals.

Covers: dashboard aggregation from admitted in-patients, the vitals-overdue
metric, recording a reading (°F → Celsius storage, BP parsing), the empty-body
guard, and that a nurse-recorded reading surfaces in the doctor's IPD canvas.
"""

from __future__ import annotations

import pytest

from app.models.ipd import Bed, BedStatus, Ward, WardType
from app.models.patient import RecordedBy, Vital
from app.services import ipd_service, nurse_service


@pytest.fixture
async def ward_with_beds(db, hospital):
    ward = Ward(
        hospital_id=hospital.id, code="ICU", name_en="Intensive Care Unit",
        ward_type=WardType.icu,
    )
    db.add(ward)
    await db.flush()
    beds = [
        Bed(ward_id=ward.id, bed_number="ICU-01", status=BedStatus.vacant),
        Bed(ward_id=ward.id, bed_number="ICU-02", status=BedStatus.vacant),
    ]
    db.add_all(beds)
    await db.flush()
    return ward, beds


@pytest.mark.asyncio
async def test_dashboard_lists_admitted_patients_with_overdue(
    db, patient_with_consent, hospital, doctor, ward_with_beds
):
    patient, _user = patient_with_consent
    _ward, beds = ward_with_beds
    await ipd_service.create_admission(
        db, patient_id=patient.id, bed_id=beds[0].id,
        attending_doctor_id=doctor.id, hospital_id=hospital.id,
        admission_diagnosis="Acute MI",
    )

    dash = await nurse_service.get_dashboard(db, hospital_id=hospital.id)
    assert dash["patients_assigned"] == 1
    # No vitals recorded yet → overdue.
    assert dash["vitals_overdue"] == 1
    row = dash["ward_patients"][0]
    assert row["patient_name"] == "Test Patient"
    assert row["bed"] == "ICU-01"
    assert row["ward"] == "Intensive Care Unit"
    assert row["doctor_name"] == "Dr. Test Doctor"
    assert row["last_vitals"] is None
    assert row["vitals_overdue"] is True


@pytest.mark.asyncio
async def test_record_vitals_stores_celsius_and_clears_overdue(
    db, patient_with_consent, hospital, ward_with_beds
):
    patient, _user = patient_with_consent
    _ward, beds = ward_with_beds
    adm = await ipd_service.create_admission(
        db, patient_id=patient.id, bed_id=beds[0].id, hospital_id=hospital.id,
    )

    reading = await nurse_service.record_vitals(
        db, adm["id"], bp="120/80", hr=82, spo2=98, temp=100.4, sugar=110, notes="Stable",
    )
    assert reading["bp"] == "120/80"
    assert reading["temp"] == 100.4  # round-trips back to °F
    assert reading["recorded_by"] == "nurse"

    # Stored as Celsius on the shared vitals table.
    stored = await db.get(Vital, __import__("uuid").UUID(reading["id"]))
    assert float(stored.temperature_c) == 38.0  # 100.4°F → 38.0°C
    assert stored.bp_systolic == 120
    assert stored.bp_diastolic == 80
    assert stored.recorded_by == RecordedBy.nurse

    # Fresh reading clears the overdue flag.
    dash = await nurse_service.get_dashboard(db, hospital_id=hospital.id)
    assert dash["vitals_overdue"] == 0
    assert dash["ward_patients"][0]["last_vitals"]["bp"] == "120/80"


@pytest.mark.asyncio
async def test_record_vitals_requires_a_measurement(db, patient_with_consent, ward_with_beds):
    patient, _user = patient_with_consent
    _ward, beds = ward_with_beds
    adm = await ipd_service.create_admission(db, patient_id=patient.id, bed_id=beds[0].id)

    with pytest.raises(ValueError, match="at least one|measurement"):
        await nurse_service.record_vitals(db, adm["id"], notes="just a note")


@pytest.mark.asyncio
async def test_http_dashboard_and_record_vitals(
    client, db, patient_with_consent, hospital, ward_with_beds
):
    patient, _user = patient_with_consent
    _ward, beds = ward_with_beds
    adm = await ipd_service.create_admission(
        db, patient_id=patient.id, bed_id=beds[0].id, hospital_id=hospital.id,
    )

    rec = await client.post(
        f"/api/nurse/admissions/{adm['id']}/vitals",
        json={"bp": "118/76", "hr": 74, "spo2": 99, "temp": 98.6},
    )
    assert rec.status_code == 201, rec.text

    dash = await client.get("/api/nurse/dashboard")
    assert dash.status_code == 200
    body = dash.json()
    assert body["patients_assigned"] == 1
    assert body["ward_patients"][0]["last_vitals"]["hr"] == 74

    detail = await client.get(f"/api/nurse/admissions/{adm['id']}")
    assert detail.status_code == 200
    assert len(detail.json()["vitals_history"]) == 1


@pytest.mark.asyncio
async def test_http_record_vitals_unknown_admission_404(client):
    import uuid

    resp = await client.post(
        f"/api/nurse/admissions/{uuid.uuid4()}/vitals",
        json={"hr": 80},
    )
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_nurse_vitals_surface_in_doctor_ipd_canvas(
    client, db, patient_with_consent, hospital, doctor, ward_with_beds
):
    """A vital recorded by the nurse must appear in the doctor's IPD detail."""
    patient, _user = patient_with_consent
    _ward, beds = ward_with_beds
    adm = await ipd_service.create_admission(
        db, patient_id=patient.id, bed_id=beds[0].id,
        attending_doctor_id=doctor.id, hospital_id=hospital.id,
    )

    await client.post(
        f"/api/nurse/admissions/{adm['id']}/vitals",
        json={"bp": "130/85", "hr": 88, "spo2": 95, "temp": 99.5},
    )

    detail = await client.get(f"/api/doctor/ipd/{adm['id']}")
    assert detail.status_code == 200
    vitals = detail.json()["vitals"]
    assert len(vitals) == 1
    assert vitals[0]["bp_systolic"] == 130
    assert vitals[0]["temp_c"] == 37.5  # 99.5°F → 37.5°C
