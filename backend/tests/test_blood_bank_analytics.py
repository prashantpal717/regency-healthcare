"""Blood Bank Phase 3 — analytics, alerts, and CSV export tests."""

from __future__ import annotations

import pytest


async def _release_unit(client, hospital, group: str, component: str = "prbc"):
    donor = await client.post("/api/blood-bank/donors", json={
        "full_name": f"Donor {group}", "blood_group": group, "gender": "male",
        "weight_kg": 70, "consent_data_processing": True,
        "registered_hospital_id": str(hospital.id),
    })
    did = (await client.post("/api/blood-bank/donations", json={
        "donor_id": donor.json()["id"], "hospital_id": str(hospital.id),
    })).json()["id"]
    await client.post(f"/api/blood-bank/donations/{did}/separate",
                      json={"components": [{"component_type": component}]})
    await client.post(f"/api/blood-bank/donations/{did}/screening", json={
        "hiv": "non_reactive", "hbsag": "non_reactive", "hcv": "non_reactive",
        "syphilis": "non_reactive", "malaria": "non_reactive",
    })
    await client.post(f"/api/blood-bank/donations/{did}/screening/review", json={"action": "accept"})


@pytest.mark.asyncio
async def test_analytics_rollup(client, hospital, patient_with_consent):
    patient, _u = patient_with_consent
    await _release_unit(client, hospital, "O+", "prbc")
    # Raise + fully fulfil a request so issue/TAT analytics are non-trivial.
    req = await client.post("/api/blood-bank/requests", json={
        "patient_id": str(patient.id), "component_type": "prbc", "blood_group": "O+",
        "units_required": 1, "hospital_id": str(hospital.id),
    })
    rid = req.json()["id"]
    await client.post(f"/api/blood-bank/requests/{rid}/reserve")
    xm = (await client.get(f"/api/blood-bank/requests/{rid}")).json()["crossmatches"][0]["id"]
    await client.post(f"/api/blood-bank/crossmatch/{xm}/enter", json={"method": "immediate_spin", "result": "compatible"})
    await client.post(f"/api/blood-bank/crossmatch/{xm}/review", json={"action": "accept"})
    await client.post(f"/api/blood-bank/crossmatch/{xm}/issue")

    a = (await client.get("/api/blood-bank/analytics")).json()
    assert a["donations_in_window"] >= 1
    assert a["units_issued"] >= 1
    assert a["units_requested"] >= 1
    assert a["avg_tat_hours"] >= 0
    assert 0.0 <= a["wastage_rate"] <= 1.0
    assert len(a["daily_collections"]) == a["window_days"]
    assert "prbc" in a["component_distribution"] or a["units_issued"] >= 1


@pytest.mark.asyncio
async def test_alerts_surface(client, hospital):
    # Platelets (5-day shelf life) are always "expiring soon".
    await _release_unit(client, hospital, "A+", "platelet")
    alerts = (await client.get("/api/blood-bank/alerts")).json()
    # Groups with zero available stock are flagged low.
    assert any(c["blood_group"] == "O-" for c in alerts["low_stock"])
    # The fresh platelet shows up in the expiring list.
    assert alerts["expiring_count"] >= 1
    assert all("days_to_expiry" in u for u in alerts["expiring"])


@pytest.mark.asyncio
async def test_csv_exports(client, hospital):
    await _release_unit(client, hospital, "B+", "prbc")
    donors = await client.get("/api/blood-bank/export/donors")
    assert donors.status_code == 200
    assert donors.headers["content-type"].startswith("text/csv")
    assert "Donor Code" in donors.text

    stock = await client.get("/api/blood-bank/export/stock")
    assert "Unit Number" in stock.text

    unknown = await client.get("/api/blood-bank/export/nope")
    assert unknown.status_code == 404
