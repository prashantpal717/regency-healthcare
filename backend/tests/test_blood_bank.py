"""Blood Bank portal (Phase 1) — end-to-end API tests.

Covers the full supply pipeline (register donor → record donation → separate
components → enter screening → HITL review) plus eligibility, the reactive-TTI
safety gate, deferral, inventory FEFO/discard, and the dashboard metrics.

Auth follows the lab/pharmacy convention (``get_optional_user``) so the tests
call the endpoints anonymously; the frontend ``<AdminGuard>`` owns RBAC.
"""

from __future__ import annotations

from datetime import date

import pytest


async def _register_donor(client, hospital, **overrides):
    body = {
        "full_name": "Asha Verma",
        "blood_group": "O+",
        "gender": "female",
        "mobile": "9000000001",
        "weight_kg": 60,
        "registered_hospital_id": str(hospital.id),
        "consent_data_processing": True,
    }
    body.update(overrides)
    resp = await client.post("/api/blood-bank/donors", json=body)
    assert resp.status_code == 201, resp.text
    return resp.json()


@pytest.mark.asyncio
async def test_register_donor_and_eligibility(client, hospital):
    donor = await _register_donor(client, hospital)
    assert donor["donor_code"].startswith("DNR-")
    assert donor["status"] == "active"
    assert donor["consent_policy_version"]  # consent captured
    assert donor["eligibility"]["eligible"] is True

    # Registry search finds the new donor.
    listed = await client.get("/api/blood-bank/donors", params={"q": "Asha"})
    assert listed.status_code == 200
    assert any(d["id"] == donor["id"] for d in listed.json())


@pytest.mark.asyncio
async def test_recent_donation_blocks_eligibility(client, hospital):
    donor = await _register_donor(
        client, hospital, last_donation_date=date.today().isoformat()
    )
    detail = await client.get(f"/api/blood-bank/donors/{donor['id']}")
    elig = detail.json()["eligibility"]
    assert elig["eligible"] is False
    assert elig["next_eligible_date"] is not None


@pytest.mark.asyncio
async def test_full_pipeline_releases_units(client, hospital):
    donor = await _register_donor(client, hospital)

    # Record the collection.
    don = await client.post(
        "/api/blood-bank/donations",
        json={"donor_id": donor["id"], "hospital_id": str(hospital.id), "hemoglobin": 13.5},
    )
    assert don.status_code == 201, don.text
    donation = don.json()
    assert donation["status"] == "collected"
    assert donation["blood_group"] == "O+"

    # Separate into two components → quarantined units.
    sep = await client.post(
        f"/api/blood-bank/donations/{donation['id']}/separate",
        json={"components": [{"component_type": "prbc"}, {"component_type": "ffp"}]},
    )
    assert sep.status_code == 200, sep.text
    units = sep.json()["units"]
    assert len(units) == 2
    assert all(u["status"] == "quarantine" for u in units)
    # PRBC expiry (42d) is sooner than FFP (365d) → FEFO order puts PRBC first.
    assert units[0]["component_type"] == "prbc"

    # Quarantined units are not yet in available stock.
    metrics = (await client.get("/api/blood-bank/metrics")).json()
    assert metrics["available_units"] == 0
    assert metrics["quarantine_units"] == 2
    assert metrics["pending_screening"] >= 1

    # Enter screening (all non-reactive) — awaits officer review.
    scr = await client.post(
        f"/api/blood-bank/donations/{donation['id']}/screening",
        json={
            "abo_group": "O+",
            "hiv": "non_reactive",
            "hbsag": "non_reactive",
            "hcv": "non_reactive",
            "syphilis": "non_reactive",
            "malaria": "non_reactive",
        },
    )
    assert scr.status_code == 200, scr.text
    assert scr.json()["status"] == "entered"

    # HITL accept → units released to inventory.
    review = await client.post(
        f"/api/blood-bank/donations/{donation['id']}/screening/review",
        json={"action": "accept"},
    )
    assert review.status_code == 200, review.text
    assert review.json()["status"] == "passed"

    metrics = (await client.get("/api/blood-bank/metrics")).json()
    assert metrics["available_units"] == 2
    assert metrics["quarantine_units"] == 0
    assert metrics["by_group"]["O+"] == 2

    # Inventory lists the available units, FEFO-ordered.
    inv = await client.get("/api/blood-bank/units", params={"status": "available"})
    assert inv.status_code == 200
    assert len(inv.json()) == 2


@pytest.mark.asyncio
async def test_reactive_marker_cannot_be_released(client, hospital):
    donor = await _register_donor(client, hospital)
    donation = (
        await client.post(
            "/api/blood-bank/donations",
            json={"donor_id": donor["id"], "hospital_id": str(hospital.id)},
        )
    ).json()
    await client.post(
        f"/api/blood-bank/donations/{donation['id']}/separate",
        json={"components": [{"component_type": "prbc"}]},
    )
    await client.post(
        f"/api/blood-bank/donations/{donation['id']}/screening",
        json={"hiv": "reactive", "hbsag": "non_reactive", "hcv": "non_reactive",
              "syphilis": "non_reactive", "malaria": "non_reactive"},
    )
    # Accepting a reactive donation is forbidden (safety gate).
    bad = await client.post(
        f"/api/blood-bank/donations/{donation['id']}/screening/review",
        json={"action": "accept"},
    )
    assert bad.status_code == 400

    # Rejecting discards the unit and the donation.
    rej = await client.post(
        f"/api/blood-bank/donations/{donation['id']}/screening/review",
        json={"action": "reject", "remarks": "HIV reactive"},
    )
    assert rej.status_code == 200
    assert rej.json()["status"] == "failed"

    metrics = (await client.get("/api/blood-bank/metrics")).json()
    assert metrics["available_units"] == 0


@pytest.mark.asyncio
async def test_donation_blocked_for_ineligible_donor(client, hospital):
    donor = await _register_donor(
        client, hospital, last_donation_date=date.today().isoformat()
    )
    resp = await client.post(
        "/api/blood-bank/donations",
        json={"donor_id": donor["id"], "hospital_id": str(hospital.id)},
    )
    assert resp.status_code == 400
    assert "not eligible" in resp.text.lower()


@pytest.mark.asyncio
async def test_defer_and_reinstate_donor(client, hospital):
    donor = await _register_donor(client, hospital)
    deferred = await client.post(
        f"/api/blood-bank/donors/{donor['id']}/defer",
        json={
            "action": "defer",
            "deferral_type": "temporary",
            "reason": "Low haemoglobin",
            "deferred_until": (date.today().replace(year=date.today().year + 1)).isoformat(),
        },
    )
    assert deferred.status_code == 200, deferred.text
    assert deferred.json()["status"] == "deferred"
    assert deferred.json()["eligibility"]["eligible"] is False

    reinstated = await client.post(
        f"/api/blood-bank/donors/{donor['id']}/defer", json={"action": "reinstate"}
    )
    assert reinstated.status_code == 200
    assert reinstated.json()["status"] == "active"


@pytest.mark.asyncio
async def test_discard_available_unit(client, hospital):
    donor = await _register_donor(client, hospital)
    donation = (
        await client.post(
            "/api/blood-bank/donations",
            json={"donor_id": donor["id"], "hospital_id": str(hospital.id)},
        )
    ).json()
    await client.post(
        f"/api/blood-bank/donations/{donation['id']}/separate",
        json={"components": [{"component_type": "platelet"}]},
    )
    await client.post(
        f"/api/blood-bank/donations/{donation['id']}/screening",
        json={"hiv": "non_reactive", "hbsag": "non_reactive", "hcv": "non_reactive",
              "syphilis": "non_reactive", "malaria": "non_reactive"},
    )
    await client.post(
        f"/api/blood-bank/donations/{donation['id']}/screening/review",
        json={"action": "accept"},
    )
    unit = (await client.get("/api/blood-bank/units", params={"status": "available"})).json()[0]

    discarded = await client.post(
        f"/api/blood-bank/units/{unit['id']}/discard", json={"reason": "Bag damaged"}
    )
    assert discarded.status_code == 200
    assert discarded.json()["status"] == "discarded"

    metrics = (await client.get("/api/blood-bank/metrics")).json()
    assert metrics["available_units"] == 0
