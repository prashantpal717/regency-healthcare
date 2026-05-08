from __future__ import annotations

import pytest
import httpx
from sqlalchemy.ext.asyncio import AsyncSession


async def test_patient_dashboard(
    client: httpx.AsyncClient,
    auth_token: str,
    patient_with_consent,
) -> None:
    patient, _ = patient_with_consent
    r = await client.get(
        f"/api/patients/{patient.id}/dashboard",
        headers={"Authorization": f"Bearer {auth_token}"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["patient"]["id"] == str(patient.id)
    assert body["patient"]["full_name"] == "Test Patient"
    assert "latest_vitals" in body
    assert "upcoming_appointments" in body
    assert "active_medications" in body
    assert "risk_scores" in body


async def test_patient_dashboard_not_found(
    client: httpx.AsyncClient,
    auth_token: str,
) -> None:
    fake_id = "00000000-0000-0000-0000-000000000000"
    r = await client.get(
        f"/api/patients/{fake_id}/dashboard",
        headers={"Authorization": f"Bearer {auth_token}"},
    )
    assert r.status_code == 404


async def test_patient_vitals_history(
    client: httpx.AsyncClient,
    auth_token: str,
    patient_with_consent,
    db: AsyncSession,
) -> None:
    from app.models.patient import Vital
    from datetime import datetime, timezone

    patient, _ = patient_with_consent

    vital = Vital(
        patient_id=patient.id,
        recorded_at=datetime.now(timezone.utc),
        bp_systolic=120,
        bp_diastolic=80,
        heart_rate=72,
        spo2=99,
    )
    db.add(vital)
    await db.flush()

    r = await client.get(
        f"/api/patients/{patient.id}/vitals",
        headers={"Authorization": f"Bearer {auth_token}"},
    )
    assert r.status_code == 200
    body = r.json()
    assert "latest" in body
    assert "history" in body
    assert body["latest"]["bp_systolic"] == 120
    assert len(body["history"]) >= 1


async def test_patient_medications_empty(
    client: httpx.AsyncClient,
    auth_token: str,
    patient_with_consent,
) -> None:
    patient, _ = patient_with_consent
    r = await client.get(
        f"/api/patients/{patient.id}/medications",
        headers={"Authorization": f"Bearer {auth_token}"},
    )
    assert r.status_code == 200
    assert isinstance(r.json(), list)


async def test_patient_records_empty(
    client: httpx.AsyncClient,
    auth_token: str,
    patient_with_consent,
) -> None:
    patient, _ = patient_with_consent
    r = await client.get(
        f"/api/patients/{patient.id}/records",
        headers={"Authorization": f"Bearer {auth_token}"},
    )
    assert r.status_code == 200
    assert isinstance(r.json(), list)


async def test_patient_profile_update(
    client: httpx.AsyncClient,
    auth_token: str,
    patient_with_consent,
) -> None:
    patient, _ = patient_with_consent
    r = await client.patch(
        f"/api/patients/{patient.id}/profile",
        json={"blood_group": "AB+"},
        headers={"Authorization": f"Bearer {auth_token}"},
    )
    assert r.status_code == 200
    assert r.json()["blood_group"] == "AB+"
