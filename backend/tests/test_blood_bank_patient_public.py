"""Blood Bank Phase 3b — public availability + patient-facing reads."""

from __future__ import annotations

import pytest


@pytest.mark.asyncio
async def test_public_availability_no_auth(client, hospital):
    # No token required; returns all eight groups with a status flag.
    resp = await client.get("/api/blood-bank/public/availability")
    assert resp.status_code == 200
    data = resp.json()
    assert len(data) == 8
    groups = {c["blood_group"] for c in data}
    assert "O+" in groups
    assert "AB-" in groups
    assert all(c["status"] in ("out", "low", "available") for c in data)


@pytest.mark.asyncio
async def test_patient_donor_card_and_requests(client, hospital, patient_with_consent, auth_token):
    patient, _user = patient_with_consent
    headers = {"Authorization": f"Bearer {auth_token}"}

    # Not a donor yet.
    card = await client.get("/api/blood-bank/me/card", headers=headers)
    assert card.status_code == 200
    assert card.json()["is_donor"] is False

    # Link a donor row to this patient → card reflects it.
    await client.post("/api/blood-bank/donors", json={
        "full_name": patient.full_name, "blood_group": "O+", "gender": "male",
        "weight_kg": 70, "consent_data_processing": True,
        "patient_id": str(patient.id),
    })
    card2 = await client.get("/api/blood-bank/me/card", headers=headers)
    assert card2.json()["is_donor"] is True
    assert card2.json()["donor_code"].startswith("DNR-")
    assert card2.json()["blood_group"] == "O+"

    # A request raised for the patient shows in their list.
    await client.post("/api/blood-bank/requests", json={
        "patient_id": str(patient.id), "component_type": "prbc", "blood_group": "O+",
        "units_required": 2, "hospital_id": str(hospital.id),
    })
    reqs = await client.get("/api/blood-bank/me/requests", headers=headers)
    assert reqs.status_code == 200
    assert len(reqs.json()) == 1
    assert reqs.json()[0]["units_required"] == 2
    assert reqs.json()[0]["units_issued"] == 0


@pytest.mark.asyncio
async def test_patient_card_requires_auth(client):
    resp = await client.get("/api/blood-bank/me/card")
    assert resp.status_code == 401
