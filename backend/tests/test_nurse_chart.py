"""Integration tests for nurse-portal Phase 4 — care plan, I/O, escalation.

Covers: care-plan add/complete, intake/output running balance, escalation
severity auto-grading from vitals + acknowledge lifecycle, and the HTTP flow.
"""

from __future__ import annotations

import datetime as dt
from uuid import UUID

import pytest

from app.models.ipd import Bed, BedStatus, Ward, WardType
from app.models.patient import RecordedBy, Vital
from app.services import ipd_service, nurse_chart_service


@pytest.fixture
async def admitted(db, patient_with_consent, hospital, doctor):
    ward = Ward(
        hospital_id=hospital.id, code="ICU", name_en="Intensive Care Unit",
        ward_type=WardType.icu,
    )
    db.add(ward)
    await db.flush()
    bed = Bed(ward_id=ward.id, bed_number="ICU-01", status=BedStatus.vacant)
    db.add(bed)
    await db.flush()
    patient, _user = patient_with_consent
    adm = await ipd_service.create_admission(
        db, patient_id=patient.id, bed_id=bed.id,
        attending_doctor_id=doctor.id, hospital_id=hospital.id,
    )
    return adm, hospital, patient


@pytest.mark.asyncio
async def test_care_plan_add_and_complete(db, admitted):
    adm, _hospital, _patient = admitted

    item = await nurse_chart_service.add_care_plan_item(
        db, adm["id"], description="Maintain SpO2 > 94%", category="goal",
    )
    assert item["status"] == "open"
    assert item["category"] == "goal"

    plan = await nurse_chart_service.list_care_plan(db, adm["id"])
    assert len(plan) == 1

    met = await nurse_chart_service.update_care_plan_item(db, UUID(item["id"]), "met")
    assert met["status"] == "met"
    assert met["met_at"] is not None


@pytest.mark.asyncio
async def test_intake_output_running_balance(db, admitted):
    adm, _hospital, _patient = admitted

    io = nurse_chart_service.record_io
    await io(db, adm["id"], kind="intake", event_type="iv", volume_ml=500)
    await io(db, adm["id"], kind="intake", event_type="oral", volume_ml=200)
    await io(db, adm["id"], kind="output", event_type="urine", volume_ml=300)
    summary = await nurse_chart_service.io_summary(db, adm["id"])
    assert summary["intake_ml"] == 700
    assert summary["output_ml"] == 300
    assert summary["balance_ml"] == 400
    assert len(summary["events"]) == 3


@pytest.mark.asyncio
async def test_io_rejects_non_positive_volume(db, admitted):
    adm, _hospital, _patient = admitted
    with pytest.raises(ValueError, match="positive"):
        await nurse_chart_service.record_io(
            db, adm["id"], kind="intake", event_type="iv", volume_ml=0
        )


@pytest.mark.asyncio
async def test_escalation_auto_grades_from_vitals(db, admitted):
    adm, hospital, patient = admitted
    # A breaching set of vitals → high/critical severity.
    db.add(
        Vital(
            patient_id=patient.id, recorded_at=dt.datetime.now(dt.timezone.utc),
            bp_systolic=85, bp_diastolic=55, heart_rate=132, spo2=90,
            recorded_by=RecordedBy.nurse,
        )
    )
    await db.flush()

    esc = await nurse_chart_service.raise_escalation(
        db, adm["id"], reason="Patient deteriorating, please review urgently",
    )
    assert esc["severity"] in ("high", "critical")
    assert esc["status"] == "open"
    assert "HR 132" in esc["vitals_summary"]

    open_list = await nurse_chart_service.list_escalations(
        db, hospital_id=hospital.id, status="open"
    )
    assert len(open_list) == 1

    acked = await nurse_chart_service.acknowledge_escalation(db, UUID(esc["id"]))
    assert acked["status"] == "acknowledged"
    assert acked["acknowledged_at"] is not None

    with pytest.raises(ValueError, match="open escalation"):
        await nurse_chart_service.acknowledge_escalation(db, UUID(esc["id"]))


@pytest.mark.asyncio
async def test_http_chart_flow(client, db, admitted):
    adm, hospital, _patient = admitted

    cp = await client.post(
        f"/api/nurse/admissions/{adm['id']}/care-plan",
        json={"description": "Hourly neuro obs", "category": "observation"},
    )
    assert cp.status_code == 201, cp.text

    io = await client.post(
        f"/api/nurse/admissions/{adm['id']}/io",
        json={"kind": "intake", "event_type": "iv", "volume_ml": 250},
    )
    assert io.status_code == 201
    assert io.json()["balance_ml"] == 250

    esc = await client.post(
        f"/api/nurse/admissions/{adm['id']}/escalate",
        json={"reason": "BP trending down"},
    )
    assert esc.status_code == 201
    esc_id = esc.json()["id"]

    listed = await client.get("/api/nurse/escalations", params={"status": "open"})
    assert listed.status_code == 200
    assert any(e["id"] == esc_id for e in listed.json())

    ack = await client.post(f"/api/nurse/escalations/{esc_id}/acknowledge")
    assert ack.status_code == 200
    assert ack.json()["status"] == "acknowledged"
