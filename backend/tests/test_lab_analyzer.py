"""Lab L2-A/B — analyzer ingest, simulator, and autoverification tests.

Covers: the offline simulator (normal → autoverify releases; critical →
held for a human), HL7 ingest + barcode matching, the unmatched-barcode
path, and the autoverify rules engine holding abnormal results.
"""
from __future__ import annotations

import uuid

import pytest


async def _make_cbc(db):
    """CBC panel + 2 sex-neutral components (one with a critical low)."""
    from app.models.billing_catalog import Tariff, TariffCategory
    from app.models.test_catalog import TestCatalog, TestDepartment, TestPanelItem

    t = Tariff(
        code=f"INV-CBC-{uuid.uuid4().hex[:6]}", name_en="CBC",
        category=TariffCategory.lab, base_price_paise=35000,
        gst_rate=0.0, is_taxable=False, is_active=True,
    )
    db.add(t)
    await db.flush()

    hb = TestCatalog(
        code=f"HB-{uuid.uuid4().hex[:6]}", loinc_code="718-7", name_en="Haemoglobin",
        department=TestDepartment.haematology, unit="g/dL",
        reference_ranges=[{"sex": "A", "age_min": 0, "age_max": 120, "ref_low": 12.0, "ref_high": 16.0}],
        critical_low=7.0, critical_high=20.0, tat_minutes=60, is_active=True,
    )
    wbc = TestCatalog(
        code=f"WBC-{uuid.uuid4().hex[:6]}", loinc_code="6690-2", name_en="Total WBC Count",
        department=TestDepartment.haematology, unit="10^3/uL",
        reference_ranges=[{"sex": "A", "age_min": 0, "age_max": 120, "ref_low": 4.0, "ref_high": 11.0}],
        tat_minutes=60, is_active=True,
    )
    db.add_all([hb, wbc])
    await db.flush()
    cbc = TestCatalog(
        code=f"CBC-{uuid.uuid4().hex[:6]}", name_en="Complete Blood Count (CBC)",
        department=TestDepartment.haematology, reference_ranges=[], tat_minutes=60,
        tariff_id=t.id, is_panel=True, is_active=True,
    )
    db.add(cbc)
    await db.flush()
    db.add_all([
        TestPanelItem(panel_id=cbc.id, component_id=hb.id, sort_order=0),
        TestPanelItem(panel_id=cbc.id, component_id=wbc.id, sort_order=1),
    ])
    await db.flush()
    return cbc, hb, wbc


async def _order_received(client, patient, hospital, test_id):
    r = await client.post("/api/lab/orders", json={
        "patient_id": str(patient.id),
        "test_ids": [str(test_id)],
        "hospital_id": str(hospital.id),
    })
    order_id = r.json()["id"]
    barcode = f"BC-{uuid.uuid4().hex[:10]}"
    await client.post(f"/api/lab/orders/{order_id}/collect", json={"barcode": barcode})
    await client.post("/api/lab/specimens/accession", json={"barcode": barcode})
    return order_id, barcode


@pytest.mark.asyncio
async def test_simulate_normal_autoverifies(client, db, hospital, patient_with_consent):
    patient, _user = patient_with_consent
    cbc, _hb, _wbc = await _make_cbc(db)
    order_id, _bc = await _order_received(client, patient, hospital, cbc.id)

    resp = await client.post(f"/api/lab/orders/{order_id}/simulate", json={
        "mode": "normal", "autoverify": True,
    })
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "matched"
    assert body["result_count"] == 2  # HB + WBC
    assert len(body["report_ids"]) == 1

    order = (await client.get(f"/api/lab/orders/{order_id}")).json()
    assert order["status"] == "released"


@pytest.mark.asyncio
async def test_simulate_critical_holds_for_human(client, db, hospital, patient_with_consent):
    patient, _user = patient_with_consent
    cbc, _hb, _wbc = await _make_cbc(db)
    order_id, _bc = await _order_received(client, patient, hospital, cbc.id)

    resp = await client.post(f"/api/lab/orders/{order_id}/simulate", json={
        "mode": "critical", "autoverify": True,
    })
    assert resp.status_code == 200, resp.text
    rid = resp.json()["report_ids"][0]

    # Critical → not released; sits in the sign-out queue for a pathologist.
    detail = await client.get(f"/api/lab/reports/{rid}/validation")
    assert detail.status_code == 200
    assert detail.json()["status"] == "results_entered"
    assert detail.json()["has_critical"] is True

    order = (await client.get(f"/api/lab/orders/{order_id}")).json()
    assert order["status"] != "released"


@pytest.mark.asyncio
async def test_hl7_ingest_matches_and_applies(client, db, hospital, patient_with_consent):
    patient, _user = patient_with_consent
    cbc, _hb, _wbc = await _make_cbc(db)
    order_id, barcode = await _order_received(client, patient, hospital, cbc.id)

    hl7 = (
        "MSH|^~\\&|ANALYZER|LAB|||20260604||ORU^R01|1|P|2.3\n"
        "OBX|1|NM|718-7^Hb^LN||14.0|g/dL\n"
        "OBX|2|NM|6690-2^WBC^LN||7.5|10*3/uL"
    )
    resp = await client.post("/api/lab/analyzer/ingest", json={
        "barcode": barcode, "protocol": "hl7", "raw": hl7, "autoverify": True,
    })
    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["status"] == "matched"
    assert body["result_count"] == 2

    order = (await client.get(f"/api/lab/orders/{order_id}")).json()
    assert order["status"] == "released"


@pytest.mark.asyncio
async def test_ingest_unmatched_barcode(client, db, hospital, patient_with_consent):
    resp = await client.post("/api/lab/analyzer/ingest", json={
        "barcode": f"NOPE-{uuid.uuid4().hex[:6]}",
        "protocol": "hl7",
        "raw": "OBX|1|NM|718-7^Hb^LN||14.0|g/dL",
    })
    assert resp.status_code == 200
    assert resp.json()["status"] == "unmatched"
    assert resp.json()["result_count"] == 0


@pytest.mark.asyncio
async def test_autoverify_holds_abnormal(client, db, hospital, patient_with_consent):
    patient, _user = patient_with_consent
    cbc, hb, wbc = await _make_cbc(db)
    order_id, _bc = await _order_received(client, patient, hospital, cbc.id)
    item_id = (await client.get(f"/api/lab/orders/{order_id}")).json()["items"][0]["id"]

    # Enter an abnormally HIGH haemoglobin (above range, not critical).
    await client.post(f"/api/lab/order-items/{item_id}/results", json={
        "results": [{"test_id": str(hb.id), "value": 18.0}, {"test_id": str(wbc.id), "value": 7.0}],
    })
    rid = (await client.get("/api/lab/validations")).json()
    report_id = next(r["report_id"] for r in rid)

    # Autoverify must refuse to release an abnormal result.
    av = await client.post(f"/api/lab/reports/{report_id}/autoverify", json={})
    assert av.status_code == 200
    assert av.json() is None
    still = await client.get(f"/api/lab/reports/{report_id}/validation")
    assert still.json()["status"] == "results_entered"
