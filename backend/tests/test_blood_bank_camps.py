"""Blood Bank Phase 3b — donation camp tests."""

from __future__ import annotations

from datetime import date

import pytest


@pytest.mark.asyncio
async def test_camp_lifecycle_and_stats(client, hospital):
    # Schedule a camp.
    camp = await client.post("/api/blood-bank/camps", json={
        "name": "Test Blood Drive",
        "scheduled_date": date.today().isoformat(),
        "hospital_id": str(hospital.id),
        "location": "Town Hall",
        "organizer": "Rotary",
        "target_units": 30,
    })
    assert camp.status_code == 201, camp.text
    cid = camp.json()["id"]
    assert camp.json()["camp_code"].startswith("CAMP-")
    assert camp.json()["status"] == "planned"
    assert camp.json()["donations"] == 0

    # It appears in the list.
    listed = await client.get("/api/blood-bank/camps")
    assert any(c["id"] == cid for c in listed.json())

    # A donation attributed to the camp updates its stats.
    donor = await client.post("/api/blood-bank/donors", json={
        "full_name": "Camp Donor", "blood_group": "O+", "gender": "male",
        "weight_kg": 70, "consent_data_processing": True,
        "registered_hospital_id": str(hospital.id),
    })
    don = await client.post("/api/blood-bank/donations", json={
        "donor_id": donor.json()["id"], "hospital_id": str(hospital.id), "camp_id": cid,
    })
    assert don.status_code == 201, don.text
    await client.post(f"/api/blood-bank/donations/{don.json()['id']}/separate",
                      json={"components": [{"component_type": "prbc"}]})

    detail = (await client.get(f"/api/blood-bank/camps/{cid}")).json()
    assert detail["donations"] == 1
    assert detail["donors"] == 1
    assert detail["units_collected"] == 1

    # Transition the camp status.
    active = await client.patch(f"/api/blood-bank/camps/{cid}/status", json={"status": "active"})
    assert active.status_code == 200
    assert active.json()["status"] == "active"


@pytest.mark.asyncio
async def test_camp_not_found(client):
    import uuid
    resp = await client.get(f"/api/blood-bank/camps/{uuid.uuid4()}")
    assert resp.status_code == 404
