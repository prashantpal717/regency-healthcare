from __future__ import annotations

import datetime as dt
import pytest
import httpx
from sqlalchemy.ext.asyncio import AsyncSession


async def test_get_available_slots(
    client: httpx.AsyncClient, doctor, slot
) -> None:
    tomorrow = (dt.date.today() + dt.timedelta(days=1)).isoformat()
    r = await client.get(f"/api/appointments/slots?doctor_id={doctor.id}&date={tomorrow}")
    assert r.status_code == 200
    body = r.json()
    assert isinstance(body, list)
    assert len(body) >= 1
    assert body[0]["is_booked"] is False


async def test_book_appointment(
    client: httpx.AsyncClient,
    auth_token: str,
    patient_with_consent,
    doctor,
    slot,
) -> None:
    patient, _ = patient_with_consent
    r = await client.post(
        "/api/appointments",
        json={
            "patient_id": str(patient.id),
            "doctor_id": str(doctor.id),
            "slot_id": str(slot.id),
            "chief_complaint": "Chest pain",
            "type": "opd",
        },
        headers={"Authorization": f"Bearer {auth_token}"},
    )
    assert r.status_code == 201
    body = r.json()
    assert body["status"] == "confirmed"
    assert body["patient_id"] == str(patient.id)
    assert body["doctor_id"] == str(doctor.id)
    assert body["slot"]["is_booked"] is True


async def test_book_already_booked_slot_returns_409(
    client: httpx.AsyncClient,
    auth_token: str,
    patient_with_consent,
    doctor,
    slot,
    db: AsyncSession,
) -> None:
    patient, _ = patient_with_consent

    # Book once
    await client.post(
        "/api/appointments",
        json={
            "patient_id": str(patient.id),
            "doctor_id": str(doctor.id),
            "slot_id": str(slot.id),
            "type": "opd",
        },
        headers={"Authorization": f"Bearer {auth_token}"},
    )

    # Try again with same slot
    r = await client.post(
        "/api/appointments",
        json={
            "patient_id": str(patient.id),
            "doctor_id": str(doctor.id),
            "slot_id": str(slot.id),
            "type": "opd",
        },
        headers={"Authorization": f"Bearer {auth_token}"},
    )
    assert r.status_code == 409


async def test_get_appointment_by_id(
    client: httpx.AsyncClient,
    auth_token: str,
    patient_with_consent,
    doctor,
    slot,
) -> None:
    patient, _ = patient_with_consent

    create = await client.post(
        "/api/appointments",
        json={
            "patient_id": str(patient.id),
            "doctor_id": str(doctor.id),
            "slot_id": str(slot.id),
            "type": "opd",
        },
        headers={"Authorization": f"Bearer {auth_token}"},
    )
    appt_id = create.json()["id"]

    r = await client.get(
        f"/api/appointments/{appt_id}",
        headers={"Authorization": f"Bearer {auth_token}"},
    )
    assert r.status_code == 200
    assert r.json()["id"] == appt_id


async def test_cancel_appointment(
    client: httpx.AsyncClient,
    auth_token: str,
    patient_with_consent,
    doctor,
    slot,
) -> None:
    patient, _ = patient_with_consent

    create = await client.post(
        "/api/appointments",
        json={
            "patient_id": str(patient.id),
            "doctor_id": str(doctor.id),
            "slot_id": str(slot.id),
            "type": "opd",
        },
        headers={"Authorization": f"Bearer {auth_token}"},
    )
    appt_id = create.json()["id"]

    r = await client.patch(
        f"/api/appointments/{appt_id}/cancel",
        json={"reason": "Schedule conflict"},
        headers={"Authorization": f"Bearer {auth_token}"},
    )
    assert r.status_code == 204

    # Slot should be free again
    tomorrow = (dt.date.today() + dt.timedelta(days=1)).isoformat()
    slots_r = await client.get(
        f"/api/appointments/slots?doctor_id={doctor.id}&date={tomorrow}"
    )
    booked = [s for s in slots_r.json() if s["is_booked"]]
    assert len(booked) == 0
