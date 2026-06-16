"""Blood Bank Phase 2 — clinical transfusion loop tests.

Covers ABO/Rh compatibility, the full request → reserve → crossmatch (HITL) →
issue → transfusion → reaction pipeline, the incompatible-stock guard, and the
crossmatch safety gate (incompatible can't be accepted; reject releases stock).
"""

from __future__ import annotations

import pytest

from app.models.blood_bank import ComponentType
from app.services.blood_request_service import is_compatible

# ── Compatibility matrix (pure function) ──────────────────────────────────────


def test_rbc_compatibility_rules():
    # O- is the universal red-cell donor; AB+ the universal recipient.
    assert is_compatible("AB+", "O-", ComponentType.prbc)
    assert is_compatible("O-", "O-", ComponentType.prbc)
    # O recipient only takes O.
    assert not is_compatible("O+", "A+", ComponentType.prbc)
    # Rh- recipient cannot take Rh+ red cells.
    assert not is_compatible("A-", "A+", ComponentType.prbc)
    assert is_compatible("A+", "A-", ComponentType.prbc)


def test_plasma_compatibility_is_reversed():
    # AB plasma is the universal donor; O is the universal plasma recipient.
    assert is_compatible("O+", "AB+", ComponentType.ffp)
    assert not is_compatible("AB+", "O+", ComponentType.ffp)
    # Rh is not enforced for plasma.
    assert is_compatible("A-", "A+", ComponentType.ffp)


# ── Helpers ───────────────────────────────────────────────────────────────────


async def _make_available_unit(client, hospital, group: str, component: str = "prbc"):
    """Run the Phase 1 pipeline to leave one screened-available unit in stock."""
    donor = await client.post("/api/blood-bank/donors", json={
        "full_name": f"Donor {group}", "blood_group": group, "gender": "male",
        "weight_kg": 70, "consent_data_processing": True,
        "registered_hospital_id": str(hospital.id),
    })
    donor_id = donor.json()["id"]
    don = await client.post("/api/blood-bank/donations", json={
        "donor_id": donor_id, "hospital_id": str(hospital.id),
    })
    did = don.json()["id"]
    await client.post(f"/api/blood-bank/donations/{did}/separate",
                      json={"components": [{"component_type": component}]})
    await client.post(f"/api/blood-bank/donations/{did}/screening", json={
        "hiv": "non_reactive", "hbsag": "non_reactive", "hcv": "non_reactive",
        "syphilis": "non_reactive", "malaria": "non_reactive",
    })
    await client.post(f"/api/blood-bank/donations/{did}/screening/review", json={"action": "accept"})


# ── Full clinical loop ────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_full_transfusion_loop(client, hospital, patient_with_consent):
    patient, _user = patient_with_consent
    await _make_available_unit(client, hospital, "O+", "prbc")

    # Raise a request for 1 unit of O+ PRBC.
    req = await client.post("/api/blood-bank/requests", json={
        "patient_id": str(patient.id), "component_type": "prbc", "blood_group": "O+",
        "units_required": 1, "priority": "urgent", "hospital_id": str(hospital.id),
        "indication": "Anaemia",
    })
    assert req.status_code == 201, req.text
    request_id = req.json()["id"]
    assert req.json()["status"] == "pending"

    # Reserve compatible stock → one pending crossmatch.
    reserve = await client.post(f"/api/blood-bank/requests/{request_id}/reserve")
    assert reserve.status_code == 200, reserve.text
    assert reserve.json()["reserved"] == 1

    detail = (await client.get(f"/api/blood-bank/requests/{request_id}")).json()
    assert detail["status"] == "reserved"
    assert len(detail["crossmatches"]) == 1
    xm = detail["crossmatches"][0]
    assert xm["unit_status"] == "reserved"
    crossmatch_id = xm["id"]

    # Technician enters a compatible result.
    entered = await client.post(f"/api/blood-bank/crossmatch/{crossmatch_id}/enter",
                                json={"method": "immediate_spin", "result": "compatible"})
    assert entered.status_code == 200, entered.text

    # Officer accepts → unit crossmatched.
    reviewed = await client.post(f"/api/blood-bank/crossmatch/{crossmatch_id}/review",
                                 json={"action": "accept"})
    assert reviewed.status_code == 200
    assert reviewed.json()["status"] == "crossmatched"
    assert reviewed.json()["crossmatches"][0]["unit_status"] == "crossmatched"

    # Issue the unit → transfusion opened, request fulfilled, charge posted.
    issued = await client.post(f"/api/blood-bank/crossmatch/{crossmatch_id}/issue")
    assert issued.status_code == 200, issued.text
    body = issued.json()
    assert body["status"] == "fulfilled"
    assert len(body["transfusions"]) == 1
    txn = body["transfusions"][0]
    assert txn["status"] == "issued"
    assert txn["charge_paise"] is not None
    assert txn["charge_paise"] > 0
    transfusion_id = txn["id"]

    # Bedside: start → complete (unit transfused).
    await client.post(f"/api/blood-bank/transfusions/{transfusion_id}/action", json={"action": "start"})
    completed = await client.post(f"/api/blood-bank/transfusions/{transfusion_id}/action", json={"action": "complete"})
    assert completed.json()["transfusions"][0]["status"] == "completed"

    # Haemovigilance: report a reaction.
    reaction = await client.post(f"/api/blood-bank/transfusions/{transfusion_id}/reaction", json={
        "reaction_type": "febrile", "severity": "mild", "symptoms": "Mild fever",
    })
    assert reaction.status_code == 200, reaction.text
    assert len(reaction.json()["transfusions"][0]["reactions"]) == 1


@pytest.mark.asyncio
async def test_reserve_blocks_when_no_compatible_stock(client, hospital, patient_with_consent):
    patient, _user = patient_with_consent
    # Only O+ stock available; an AB- (Rh-negative) recipient can't take it.
    await _make_available_unit(client, hospital, "O+", "prbc")
    req = await client.post("/api/blood-bank/requests", json={
        "patient_id": str(patient.id), "component_type": "prbc", "blood_group": "AB-",
        "units_required": 1, "hospital_id": str(hospital.id),
    })
    request_id = req.json()["id"]
    reserve = await client.post(f"/api/blood-bank/requests/{request_id}/reserve")
    assert reserve.status_code == 400
    assert "compatible" in reserve.text.lower()


@pytest.mark.asyncio
async def test_incompatible_crossmatch_cannot_be_issued(client, hospital, patient_with_consent):
    patient, _user = patient_with_consent
    await _make_available_unit(client, hospital, "O+", "prbc")
    req = await client.post("/api/blood-bank/requests", json={
        "patient_id": str(patient.id), "component_type": "prbc", "blood_group": "O+",
        "units_required": 1, "hospital_id": str(hospital.id),
    })
    request_id = req.json()["id"]
    await client.post(f"/api/blood-bank/requests/{request_id}/reserve")
    detail = (await client.get(f"/api/blood-bank/requests/{request_id}")).json()
    crossmatch_id = detail["crossmatches"][0]["id"]

    # Technician records an incompatible crossmatch.
    await client.post(f"/api/blood-bank/crossmatch/{crossmatch_id}/enter",
                      json={"method": "coombs", "result": "incompatible"})
    # Officer can't accept it.
    bad = await client.post(f"/api/blood-bank/crossmatch/{crossmatch_id}/review", json={"action": "accept"})
    assert bad.status_code == 400

    # Reject releases the unit back to available stock.
    rej = await client.post(f"/api/blood-bank/crossmatch/{crossmatch_id}/review", json={"action": "reject"})
    assert rej.status_code == 200
    assert rej.json()["crossmatches"][0]["unit_status"] == "available"

    units = (await client.get("/api/blood-bank/units", params={"status": "available"})).json()
    assert len(units) == 1


@pytest.mark.asyncio
async def test_metrics_count_open_requests(client, hospital, patient_with_consent):
    patient, _user = patient_with_consent
    before = (await client.get("/api/blood-bank/metrics")).json()["open_requests"]
    await client.post("/api/blood-bank/requests", json={
        "patient_id": str(patient.id), "component_type": "prbc", "blood_group": "O+",
        "units_required": 1, "hospital_id": str(hospital.id),
    })
    after = (await client.get("/api/blood-bank/metrics")).json()["open_requests"]
    assert after == before + 1
