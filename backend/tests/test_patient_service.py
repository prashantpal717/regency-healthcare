"""Tests for patient_service — the patient portal's core data-access layer.

Covers get_patient_by_user_id, the composite dashboard (vitals, upcoming
appointments, active medications, heuristic risk scores), vitals history,
filtered appointments/medications lists, reports, and update_profile's
gender coercion / blank-string-nulling / consent-timestamp / full_name
guard rules.
"""

from __future__ import annotations

import uuid
from datetime import date, time, timedelta, timezone
from datetime import datetime as dt

import pytest

from app.models.appointment import Appointment, AppointmentStatus, AppointmentType
from app.models.medication import Medication, MedicationStatus
from app.models.patient import Gender, Vital
from app.models.report import Report, ReportStatus
from app.services import patient_service


@pytest.mark.asyncio
async def test_get_patient_by_user_id(db, patient_with_consent):
    patient, user = patient_with_consent
    found = await patient_service.get_patient_by_user_id(user.id, db)
    assert found is not None
    assert found.id == patient.id


@pytest.mark.asyncio
async def test_get_patient_by_user_id_returns_none_when_missing(db):
    assert await patient_service.get_patient_by_user_id(uuid.uuid4(), db) is None


@pytest.mark.asyncio
async def test_get_dashboard_returns_none_when_patient_missing(db):
    assert await patient_service.get_dashboard(uuid.uuid4(), db) is None


@pytest.mark.asyncio
async def test_get_dashboard_composes_vitals_appointments_medications_and_risk(
    db, patient_with_consent, doctor, hospital
):
    patient, _user = patient_with_consent
    patient.conditions = ["diabetes", "hypertension"]

    db.add(Vital(
        patient_id=patient.id, recorded_at=dt.now(timezone.utc),
        bp_systolic=150, bp_diastolic=95, heart_rate=80, spo2=98, blood_sugar=180,
    ))
    db.add(Appointment(
        patient_id=patient.id, doctor_id=doctor.id, hospital_id=hospital.id,
        type=AppointmentType.opd, status=AppointmentStatus.confirmed,
        appointment_date=date.today() + timedelta(days=1), appointment_time=time(10, 0),
    ))
    db.add(Medication(
        patient_id=patient.id, prescribed_by=doctor.id, name="Metformin", dose="500mg",
        frequency="BD", status=MedicationStatus.active, prescribed_at=date.today(),
    ))
    await db.commit()

    dash = await patient_service.get_dashboard(patient.id, db)
    assert dash is not None
    assert dash["latest_vitals"].bp_systolic == 150
    assert len(dash["upcoming_appointments"]) == 1
    assert len(dash["active_medications"]) == 1

    risk_by_label = {r["label"]: r for r in dash["risk_scores"]}
    assert risk_by_label["Diabetes Risk"]["value"] == 90  # 60 base + 30 (sugar > 126), capped 100
    assert risk_by_label["Diabetes Risk"]["level"] == "high"
    assert risk_by_label["Cardiac Risk"]["value"] == 75  # 50 base + 25 (systolic > 140)


@pytest.mark.asyncio
async def test_get_vitals_history_empty_and_populated(db, patient_with_consent):
    patient, _user = patient_with_consent
    empty = await patient_service.get_vitals_history(patient.id, db)
    assert empty == {"latest": None, "history": []}

    db.add(Vital(patient_id=patient.id, recorded_at=dt.now(timezone.utc), bp_systolic=120))
    await db.commit()

    result = await patient_service.get_vitals_history(patient.id, db)
    assert result["latest"] is not None
    assert len(result["history"]) == 1


@pytest.mark.asyncio
async def test_get_appointments_filters_by_status(db, patient_with_consent, doctor, hospital):
    patient, _user = patient_with_consent
    db.add(Appointment(
        patient_id=patient.id, doctor_id=doctor.id, hospital_id=hospital.id,
        type=AppointmentType.opd, status=AppointmentStatus.completed,
        appointment_date=date.today(), appointment_time=time(9, 0),
    ))
    await db.commit()

    completed = await patient_service.get_appointments(patient.id, db, status="completed")
    assert len(completed) == 1
    cancelled = await patient_service.get_appointments(patient.id, db, status="cancelled")
    assert cancelled == []


@pytest.mark.asyncio
async def test_get_medications_filters_by_status(db, patient_with_consent, doctor):
    patient, _user = patient_with_consent
    db.add(Medication(
        patient_id=patient.id, prescribed_by=doctor.id, name="Atorvastatin", dose="10mg",
        frequency="OD", status=MedicationStatus.stopped, prescribed_at=date.today(),
    ))
    await db.commit()

    stopped = await patient_service.get_medications(patient.id, db, status="stopped")
    assert len(stopped) == 1
    active = await patient_service.get_medications(patient.id, db, status="active")
    assert active == []


@pytest.mark.asyncio
async def test_get_reports_returns_patient_reports(db, patient_with_consent, doctor):
    patient, _user = patient_with_consent
    db.add(Report(
        patient_id=patient.id, report_type="CBC", report_date=date.today(),
        status=ReportStatus.ready, ordered_by=doctor.id,
    ))
    await db.commit()

    reports = await patient_service.get_reports(patient.id, db)
    assert len(reports) == 1
    assert reports[0].report_type == "CBC"


@pytest.mark.asyncio
async def test_update_profile_coerces_gender_and_drops_invalid(db, patient_with_consent):
    patient, _user = patient_with_consent

    updated = await patient_service.update_profile(patient.id, {"gender": "Female"}, db)
    assert updated.gender == Gender.female

    updated2 = await patient_service.update_profile(patient.id, {"gender": "not-a-gender"}, db)
    assert updated2.gender == Gender.female  # unchanged — invalid value dropped


@pytest.mark.asyncio
async def test_update_profile_strips_blank_strings_but_protects_full_name(db, patient_with_consent):
    patient, _user = patient_with_consent
    original_name = patient.full_name

    updated = await patient_service.update_profile(
        patient.id, {"full_name": "   ", "city": "  ", "blood_group": "O+"}, db
    )
    assert updated.full_name == original_name  # blank rejected, NOT NULL guard
    assert updated.city is None
    assert updated.blood_group == "O+"


@pytest.mark.asyncio
async def test_update_profile_stamps_consent_timestamps(db, patient_with_consent):
    patient, _user = patient_with_consent

    updated = await patient_service.update_profile(patient.id, {"consent_marketing": True}, db)
    assert updated.consent_marketing_at is not None

    updated2 = await patient_service.update_profile(patient.id, {"consent_marketing": False}, db)
    assert updated2.consent_marketing_at is None


@pytest.mark.asyncio
async def test_update_profile_returns_none_when_missing(db):
    assert await patient_service.update_profile(uuid.uuid4(), {"city": "Kanpur"}, db) is None
