from __future__ import annotations

import datetime as dt
import json
import pytest
import httpx
from sqlalchemy.ext.asyncio import AsyncSession


@pytest.fixture
async def booked_appointment(db: AsyncSession, patient_with_consent, doctor, slot):
    from app.models.appointment import Appointment, AppointmentStatus, AppointmentType

    patient, _ = patient_with_consent
    appt = Appointment(
        patient_id=patient.id,
        doctor_id=doctor.id,
        slot_id=slot.id,
        hospital_id=doctor.hospital_id,
        type=AppointmentType.opd,
        status=AppointmentStatus.confirmed,
        chief_complaint="Test complaint",
        appointment_date=slot.date,
        appointment_time=slot.start_time,
    )
    db.add(appt)
    slot.is_booked = True
    await db.flush()
    return appt, patient


async def test_copilot_brief_streams_sse(
    client: httpx.AsyncClient,
    auth_token: str,
    patient_with_consent,
) -> None:
    patient, _ = patient_with_consent
    r = await client.post(
        "/api/copilot/brief",
        json={"patient_id": str(patient.id), "chief_complaint": "Chest pain"},
        headers={"Authorization": f"Bearer {auth_token}"},
    )
    assert r.status_code == 200
    assert "text/event-stream" in r.headers.get("content-type", "")

    # Parse SSE events
    events = []
    for line in r.text.split("\n"):
        line = line.strip()
        if line.startswith("data: "):
            try:
                events.append(json.loads(line[6:]))
            except json.JSONDecodeError:
                pass

    types = [e.get("type") for e in events]
    assert "brief" in types
    assert "done" in types

    brief_event = next(e for e in events if e.get("type") == "brief")
    assert "data" in brief_event
    assert brief_event["data"]["full_name"] == "Test Patient"


async def test_copilot_brief_patient_not_found(
    client: httpx.AsyncClient,
    auth_token: str,
) -> None:
    fake_id = "00000000-0000-0000-0000-000000000000"
    r = await client.post(
        "/api/copilot/brief",
        json={"patient_id": fake_id, "chief_complaint": "Pain"},
        headers={"Authorization": f"Bearer {auth_token}"},
    )
    assert r.status_code == 404


async def test_copilot_soap_streams_sections(
    client: httpx.AsyncClient,
    auth_token: str,
    booked_appointment,
) -> None:
    appt, _ = booked_appointment
    r = await client.post(
        "/api/copilot/soap",
        json={
            "appointment_id": str(appt.id),
            "consultation_notes": "Patient c/o chest pain. BP 140/90. Advised ECG and echo.",
        },
        headers={"Authorization": f"Bearer {auth_token}"},
    )
    assert r.status_code == 200
    assert "text/event-stream" in r.headers.get("content-type", "")

    events = []
    for line in r.text.split("\n"):
        line = line.strip()
        if line.startswith("data: "):
            try:
                events.append(json.loads(line[6:]))
            except json.JSONDecodeError:
                pass

    types = [e.get("type") for e in events]
    assert "section" in types
    assert "done" in types

    section_keys = [e["key"] for e in events if e.get("type") == "section"]
    for key in ("subjective", "objective", "assessment", "plan"):
        assert key in section_keys

    done_event = next(e for e in events if e.get("type") == "done")
    assert "note_id" in done_event


async def test_copilot_approve_soap(
    client: httpx.AsyncClient,
    auth_token: str,
    booked_appointment,
    db: AsyncSession,
) -> None:
    appt, _ = booked_appointment

    # Generate a SOAP note first
    await client.post(
        "/api/copilot/soap",
        json={"appointment_id": str(appt.id), "consultation_notes": "Patient notes"},
        headers={"Authorization": f"Bearer {auth_token}"},
    )

    # Find the note
    from sqlalchemy import select
    from app.models.soap_note import SOAPNote

    note = (
        await db.execute(
            select(SOAPNote).where(SOAPNote.appointment_id == appt.id).limit(1)
        )
    ).scalar_one_or_none()
    assert note is not None

    r = await client.patch(
        f"/api/copilot/soap/{note.id}/approve",
        json={"doctor_notes": "Reviewed and approved"},
        headers={"Authorization": f"Bearer {auth_token}"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "approved"
    assert body["doctor_notes"] == "Reviewed and approved"
    assert body["approved_at"] is not None


async def test_copilot_reject_soap(
    client: httpx.AsyncClient,
    auth_token: str,
    booked_appointment,
    db: AsyncSession,
) -> None:
    appt, _ = booked_appointment

    await client.post(
        "/api/copilot/soap",
        json={"appointment_id": str(appt.id), "consultation_notes": "Notes here"},
        headers={"Authorization": f"Bearer {auth_token}"},
    )

    from sqlalchemy import select
    from app.models.soap_note import SOAPNote

    note = (
        await db.execute(
            select(SOAPNote).where(SOAPNote.appointment_id == appt.id).limit(1)
        )
    ).scalar_one_or_none()
    assert note is not None

    r = await client.patch(
        f"/api/copilot/soap/{note.id}/reject",
        json={"reason": "Incomplete assessment section"},
        headers={"Authorization": f"Bearer {auth_token}"},
    )
    assert r.status_code == 200
    assert r.json()["status"] == "rejected"


async def test_grievance_submit(client: httpx.AsyncClient) -> None:
    r = await client.post(
        "/api/grievance",
        json={
            "submitter_name": "Raj Kumar",
            "submitter_email": "raj@example.com",
            "subject": "Long waiting time",
            "description": "Had to wait 2 hours for OPD",
        },
    )
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "open"
    assert body["submitter_name"] == "Raj Kumar"
    assert "id" in body
