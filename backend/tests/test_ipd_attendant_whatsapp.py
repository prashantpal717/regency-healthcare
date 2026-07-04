"""Tests for WhatsApp attendant updates (IPD portal Phase 3, D6).

Covers the two independent gates (hospital-wide IPD_WHATSAPP_UPDATES_ENABLED
flag + per-admission attendant whatsapp_opt_in consent) across the three
trigger points: admit confirmation, transfer notice, and discharge-ready —
and that the discharge-ready notice fires exactly once even if the
clearance gates are re-cleared afterward.
"""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.config import settings
from app.models.ipd import Bed, Ward, WardType
from app.models.whatsapp_message import WhatsAppMessage
from app.services import ipd_discharge_service, ipd_service, whatsapp_service

_ATTENDANT_OPTED_IN = {
    "name": "Kin", "relation": "spouse", "phone": "9876543210", "whatsapp_opt_in": True,
}
_ATTENDANT_NOT_OPTED_IN = {**_ATTENDANT_OPTED_IN, "whatsapp_opt_in": False}


@pytest.fixture(autouse=True)
def _mock_graph_send(monkeypatch: pytest.MonkeyPatch) -> None:
    """Avoid real network calls — mirrors test_whatsapp_aria.py's convention."""

    async def _fake_post_to_graph(payload: dict) -> dict:
        return {"messages": [{"id": f"wamid.mock.{uuid.uuid4().hex}"}]}

    monkeypatch.setattr(whatsapp_service, "_post_to_graph", _fake_post_to_graph)


@pytest.fixture
def _whatsapp_configured(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "WHATSAPP_ACCESS_TOKEN", "test-token", raising=False)
    monkeypatch.setattr(settings, "WHATSAPP_PHONE_NUMBER_ID", "123456", raising=False)


@pytest.fixture
def _flag_enabled(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "IPD_WHATSAPP_UPDATES_ENABLED", True, raising=False)


@pytest.fixture
async def ward_with_beds(db, hospital):
    ward = Ward(
        hospital_id=hospital.id, code="WAB", name_en="WhatsApp Ward", ward_type=WardType.general,
    )
    db.add(ward)
    await db.flush()
    beds = [Bed(ward_id=ward.id, bed_number="W01"), Bed(ward_id=ward.id, bed_number="W02")]
    db.add_all(beds)
    await db.flush()
    return ward, beds


async def _sent_count(db) -> int:
    return len((await db.execute(select(WhatsAppMessage))).scalars().all())


@pytest.mark.asyncio
@pytest.mark.usefixtures("_whatsapp_configured")
async def test_flag_disabled_by_default_sends_nothing(
    db, patient_with_consent, hospital, ward_with_beds,
):
    patient, _user = patient_with_consent
    _ward, beds = ward_with_beds
    await ipd_service.create_admission(
        db, patient_id=patient.id, bed_id=beds[0].id, hospital_id=hospital.id,
        attendant=_ATTENDANT_OPTED_IN,
    )
    assert await _sent_count(db) == 0


@pytest.mark.asyncio
@pytest.mark.usefixtures("_whatsapp_configured", "_flag_enabled")
async def test_admit_sends_when_enabled_and_opted_in(
    db, patient_with_consent, hospital, ward_with_beds,
):
    patient, _user = patient_with_consent
    _ward, beds = ward_with_beds
    await ipd_service.create_admission(
        db, patient_id=patient.id, bed_id=beds[0].id, hospital_id=hospital.id,
        attendant=_ATTENDANT_OPTED_IN,
    )
    assert await _sent_count(db) == 1


@pytest.mark.asyncio
@pytest.mark.usefixtures("_whatsapp_configured", "_flag_enabled")
async def test_admit_skips_when_not_opted_in(
    db, patient_with_consent, hospital, ward_with_beds,
):
    patient, _user = patient_with_consent
    _ward, beds = ward_with_beds
    await ipd_service.create_admission(
        db, patient_id=patient.id, bed_id=beds[0].id, hospital_id=hospital.id,
        attendant=_ATTENDANT_NOT_OPTED_IN,
    )
    assert await _sent_count(db) == 0


@pytest.mark.asyncio
@pytest.mark.usefixtures("_whatsapp_configured", "_flag_enabled")
async def test_transfer_sends_notice(
    db, patient_with_consent, hospital, ward_with_beds,
):
    patient, _user = patient_with_consent
    _ward, beds = ward_with_beds
    adm = await ipd_service.create_admission(
        db, patient_id=patient.id, bed_id=beds[0].id, hospital_id=hospital.id,
        attendant=_ATTENDANT_OPTED_IN,
    )
    assert await _sent_count(db) == 1  # admit notice

    await ipd_service.transfer_admission(db, adm["id"], new_bed_id=beds[1].id)
    assert await _sent_count(db) == 2  # + transfer notice


@pytest.mark.asyncio
@pytest.mark.usefixtures("_whatsapp_configured", "_flag_enabled")
async def test_discharge_ready_fires_once(
    db, patient_with_consent, hospital, ward_with_beds,
):
    patient, _user = patient_with_consent
    _ward, beds = ward_with_beds
    adm = await ipd_service.create_admission(
        db, patient_id=patient.id, bed_id=beds[0].id, hospital_id=hospital.id,
        attendant=_ATTENDANT_OPTED_IN,
    )
    admission_id = adm["id"]
    baseline = await _sent_count(db)  # admit notice already sent

    await ipd_discharge_service.initiate(db, admission_id)
    for clearance_type in ("nursing", "pharmacy", "billing"):
        await ipd_discharge_service.clear(
            db, admission_id, clearance_type=clearance_type, cleared_by=None
        )
    await ipd_discharge_service.sign_summary(
        db, admission_id, final_text="Discharge summary text", signed_by=None
    )
    # Not ready yet (lab still pending) — no discharge-ready send.
    assert await _sent_count(db) == baseline

    await ipd_discharge_service.clear(db, admission_id, clearance_type="lab", cleared_by=None)
    assert await _sent_count(db) == baseline + 1  # discharge-ready fires exactly once

    # Re-signing after ready must not re-notify.
    await ipd_discharge_service.sign_summary(
        db, admission_id, final_text="Amended summary text", signed_by=None
    )
    assert await _sent_count(db) == baseline + 1
