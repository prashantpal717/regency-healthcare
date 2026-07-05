"""Tests for record_service — simple read-only health-record/report lookups."""

from __future__ import annotations

import uuid
from datetime import date

import pytest

from app.models.record import HealthRecord, RecordType
from app.models.report import Report, ReportStatus
from app.services import record_service


@pytest.mark.asyncio
async def test_get_record_returns_none_when_missing(db):
    assert await record_service.get_record(uuid.uuid4(), db) is None


@pytest.mark.asyncio
async def test_get_record_includes_doctor_name(db, patient_with_consent, doctor):
    patient, _user = patient_with_consent
    record = HealthRecord(
        patient_id=patient.id, record_type=RecordType.diagnosis, title="Hypertension",
        description="Stage 1", recorded_date=date.today(), recorded_by=doctor.id,
    )
    db.add(record)
    await db.commit()

    result = await record_service.get_record(record.id, db)
    assert result is not None
    assert result["title"] == "Hypertension"
    assert result["recorded_by_name"] == doctor.full_name


@pytest.mark.asyncio
async def test_get_record_without_recording_doctor_has_blank_name(db, patient_with_consent):
    patient, _user = patient_with_consent
    record = HealthRecord(
        patient_id=patient.id, record_type=RecordType.allergy, title="Self-reported symptom",
        recorded_date=date.today(), recorded_by=None,
    )
    db.add(record)
    await db.commit()

    result = await record_service.get_record(record.id, db)
    assert result["recorded_by_name"] == ""


@pytest.mark.asyncio
async def test_get_report_returns_none_when_missing(db):
    assert await record_service.get_report(uuid.uuid4(), db) is None


@pytest.mark.asyncio
async def test_get_report_includes_ordering_doctor(db, patient_with_consent, doctor):
    patient, _user = patient_with_consent
    report = Report(
        patient_id=patient.id, report_type="Lipid Profile", report_date=date.today(),
        status=ReportStatus.ready, ordered_by=doctor.id,
    )
    db.add(report)
    await db.commit()

    result = await record_service.get_report(report.id, db)
    assert result is not None
    assert result["report_type"] == "Lipid Profile"
    assert result["ordered_by_name"] == doctor.full_name
