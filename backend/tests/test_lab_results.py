"""Lab portal — L1-C result entry → HITL validation → release tests.

Covers the full clinical loop through HTTP: result-entry form (panel
expansion + range resolution), result capture with reference-range
flagging, the pathologist sign-out queue, accept (release + charge +
notification) and reject (discard + revert), plus the guard that results
can only be entered for an accessioned item.
"""
from __future__ import annotations

import uuid

import pytest


async def _make_cbc_panel(db, *, with_tariff=True):
    """Seed a CBC panel + two flagged components; return (cbc, hb, wbc)."""
    from app.models.billing_catalog import Tariff, TariffCategory
    from app.models.test_catalog import TestCatalog, TestDepartment, TestPanelItem

    tariff_id = None
    if with_tariff:
        t = Tariff(
            code=f"INV-CBC-{uuid.uuid4().hex[:6]}",
            name_en="CBC",
            category=TariffCategory.lab,
            base_price_paise=35000,
            gst_rate=0.0,
            is_taxable=False,
            is_active=True,
        )
        db.add(t)
        await db.flush()
        tariff_id = t.id

    hb = TestCatalog(
        code=f"HB-{uuid.uuid4().hex[:6]}", name_en="Haemoglobin",
        department=TestDepartment.haematology, unit="g/dL",
        reference_ranges=[{"sex": "A", "age_min": 0, "age_max": 120, "ref_low": 12.0, "ref_high": 17.0}],
        critical_low=7.0, critical_high=20.0, tat_minutes=60, is_active=True,
    )
    wbc = TestCatalog(
        code=f"WBC-{uuid.uuid4().hex[:6]}", name_en="Total WBC Count",
        department=TestDepartment.haematology, unit="10^3/uL",
        reference_ranges=[{"sex": "A", "age_min": 0, "age_max": 120, "ref_low": 4.0, "ref_high": 11.0}],
        tat_minutes=60, is_active=True,
    )
    db.add_all([hb, wbc])
    await db.flush()

    cbc = TestCatalog(
        code=f"CBC-{uuid.uuid4().hex[:6]}", name_en="Complete Blood Count (CBC)",
        name_hi="पूर्ण रक्त गणना", department=TestDepartment.haematology,
        reference_ranges=[], tat_minutes=60, tariff_id=tariff_id,
        is_panel=True, is_active=True,
    )
    db.add(cbc)
    await db.flush()
    db.add_all([
        TestPanelItem(panel_id=cbc.id, component_id=hb.id, sort_order=0),
        TestPanelItem(panel_id=cbc.id, component_id=wbc.id, sort_order=1),
    ])
    await db.flush()
    return cbc, hb, wbc


async def _order_to_received(client, patient, hospital, test_id):
    """Drive a single-test order through to the accessioned state."""
    r = await client.post("/api/lab/orders", json={
        "patient_id": str(patient.id),
        "test_ids": [str(test_id)],
        "hospital_id": str(hospital.id),
    })
    order_id = r.json()["id"]
    barcode = f"BC-{uuid.uuid4().hex[:10]}"
    await client.post(f"/api/lab/orders/{order_id}/collect", json={"barcode": barcode})
    acc = await client.post("/api/lab/specimens/accession", json={"barcode": barcode})
    order = acc.json()
    item = order["items"][0]
    return order_id, item


@pytest.mark.asyncio
async def test_result_entry_release_and_charge(client, db, hospital, patient_with_consent, doctor):
    patient, _user = patient_with_consent
    cbc, hb, wbc = await _make_cbc_panel(db)
    order_id, cbc_item = await _order_to_received(client, patient, hospital, cbc.id)

    # ── result-entry form expands the panel into components ───────────────
    form = await client.get(f"/api/lab/order-items/{cbc_item['id']}/result-form")
    assert form.status_code == 200, form.text
    fb = form.json()
    assert fb["is_panel"] is True
    codes = {a["code"] for a in fb["analytes"]}
    assert {hb.code, wbc.code} <= codes

    # ── enter results: HB critically low, WBC normal ──────────────────────
    resp = await client.post(f"/api/lab/order-items/{cbc_item['id']}/results", json={
        "results": [
            {"test_id": str(hb.id), "value": 6.5},   # ≤ critical_low 7.0
            {"test_id": str(wbc.id), "value": 7.0},   # normal
        ],
    })
    assert resp.status_code == 200, resp.text
    report = resp.json()
    report_id = report["id"]
    assert report["status"] == "results_entered"
    assert report["has_critical"] is True
    status_by_name = {i["test_name_en"]: i["status"] for i in report["items"]}
    assert status_by_name["Haemoglobin"] == "critical"
    assert status_by_name["Total WBC Count"] == "normal"
    assert report["summary_en"] and report["summary_hi"]

    # ── pathologist sign-out queue lists it ───────────────────────────────
    pending = await client.get("/api/lab/validations")
    assert any(p["report_id"] == report_id for p in pending.json())

    # ── accept (release) with a HITL summary edit ─────────────────────────
    val = await client.post(f"/api/lab/reports/{report_id}/validate", json={
        "action": "accept",
        "validated_by": str(doctor.id),
        "summary_en": "Reviewed: anaemia; advise iron studies.",
    })
    assert val.status_code == 200, val.text
    released = val.json()
    assert released["status"] == "released"
    assert released["validated_by_name"] == doctor.full_name
    assert released["tat_seconds"] is not None
    assert released["summary_en"].startswith("Reviewed")

    # single-test order fully released
    order = (await client.get(f"/api/lab/orders/{order_id}")).json()
    assert order["status"] == "released"
    assert order["account_id"] is not None

    # one lab charge posted for the CBC tariff
    from sqlalchemy import select
    from app.models.billing_account import Charge
    charges = (await db.execute(select(Charge).where(Charge.account_id == uuid.UUID(order["account_id"])))).scalars().all()
    assert len(charges) == 1
    assert charges[0].source.value == "lab"
    assert charges[0].total_paise == 35000


@pytest.mark.asyncio
async def test_validate_reject_reverts_item(client, db, hospital, patient_with_consent):
    patient, _user = patient_with_consent
    cbc, hb, wbc = await _make_cbc_panel(db, with_tariff=False)
    order_id, cbc_item = await _order_to_received(client, patient, hospital, cbc.id)

    resp = await client.post(f"/api/lab/order-items/{cbc_item['id']}/results", json={
        "results": [{"test_id": str(hb.id), "value": 14.0}, {"test_id": str(wbc.id), "value": 7.0}],
    })
    report_id = resp.json()["id"]

    rej = await client.post(f"/api/lab/reports/{report_id}/validate", json={
        "action": "reject", "reason": "Re-run, suspected interference",
    })
    assert rej.status_code == 200
    assert rej.json() is None

    # report is gone; the order item is back to 'received' for re-entry
    gone = await client.get(f"/api/lab/reports/{report_id}/validation")
    assert gone.status_code == 404
    order = (await client.get(f"/api/lab/orders/{order_id}")).json()
    assert order["items"][0]["status"] == "received"


@pytest.mark.asyncio
async def test_results_only_for_accessioned_item(client, db, hospital, patient_with_consent):
    patient, _user = patient_with_consent
    cbc, hb, _wbc = await _make_cbc_panel(db, with_tariff=False)

    # order but DON'T collect/accession
    r = await client.post("/api/lab/orders", json={
        "patient_id": str(patient.id),
        "test_ids": [str(cbc.id)],
    })
    item_id = r.json()["items"][0]["id"]

    resp = await client.post(f"/api/lab/order-items/{item_id}/results", json={
        "results": [{"test_id": str(hb.id), "value": 14.0}],
    })
    assert resp.status_code == 400
    assert "received" in resp.json()["detail"].lower()
