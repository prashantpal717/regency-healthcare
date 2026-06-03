"""Lab & Pathology portal — L1-B order → collect → accession tests.

Exercises the staff-operations surface end-to-end through the HTTP layer:
catalogue browse, order creation, specimen collection, accessioning, and
rejection — plus the error paths (unknown test, duplicate barcode, bad
priority, accession-after-reject).
"""
from __future__ import annotations

import uuid

import pytest


async def _make_tests(db, hospital):
    """Seed a couple of catalogue rows (one priced, one not) + return ids."""
    from app.models.billing_catalog import Tariff, TariffCategory
    from app.models.test_catalog import TestCatalog, TestDepartment

    tariff = Tariff(
        code=f"INV-CBC-{uuid.uuid4().hex[:6]}",
        name_en="Complete Blood Count",
        category=TariffCategory.lab,
        base_price_paise=35000,
        gst_rate=0.0,
        is_taxable=False,
        is_active=True,
    )
    db.add(tariff)
    await db.flush()

    cbc = TestCatalog(
        code=f"CBC-{uuid.uuid4().hex[:6]}",
        loinc_code="58410-2",
        name_en="Complete Blood Count (CBC)",
        name_hi="पूर्ण रक्त गणना",
        department=TestDepartment.haematology,
        specimen_type="Whole blood",
        container_type="EDTA (purple)",
        reference_ranges=[],
        tat_minutes=60,
        tariff_id=tariff.id,
        is_panel=True,
        is_active=True,
    )
    tsh = TestCatalog(
        code=f"TSH-{uuid.uuid4().hex[:6]}",
        loinc_code="11580-8",
        name_en="TSH",
        department=TestDepartment.serology,
        specimen_type="Serum",
        reference_ranges=[{"sex": "A", "age_min": 0, "age_max": 120, "ref_low": 0.4, "ref_high": 4.0}],
        tat_minutes=360,
        is_active=True,
    )
    db.add_all([cbc, tsh])
    await db.flush()
    return cbc, tsh


@pytest.mark.asyncio
async def test_catalog_lists_tests_with_price(client, db, hospital):
    cbc, tsh = await _make_tests(db, hospital)

    resp = await client.get("/api/lab/catalog")
    assert resp.status_code == 200
    by_id = {r["id"]: r for r in resp.json()}

    assert str(cbc.id) in by_id
    assert by_id[str(cbc.id)]["price_paise"] == 35000
    assert by_id[str(cbc.id)]["is_panel"] is True
    # Unpriced test resolves to null, not an error.
    assert by_id[str(tsh.id)]["price_paise"] is None


@pytest.mark.asyncio
async def test_order_collect_accession_pipeline(client, db, hospital, patient_with_consent):
    patient, _user = patient_with_consent
    cbc, tsh = await _make_tests(db, hospital)

    # ── create order ──────────────────────────────────────────────────────
    resp = await client.post("/api/lab/orders", json={
        "patient_id": str(patient.id),
        "test_ids": [str(cbc.id), str(tsh.id)],
        "priority": "stat",
        "hospital_id": str(hospital.id),
        "clinical_notes": "Fatigue, r/o anaemia",
    })
    assert resp.status_code == 201, resp.text
    order = resp.json()
    order_id = order["id"]
    assert order["status"] == "ordered"
    assert order["priority"] == "stat"
    assert len(order["items"]) == 2
    # STAT compresses the SLA: CBC tat 60 min × 0.25 = 900 s.
    cbc_item = next(i for i in order["items"] if i["test_id"] == str(cbc.id))
    assert cbc_item["sla_target_seconds"] == 900
    assert all(i["status"] == "ordered" for i in order["items"])

    # ── collect specimen ──────────────────────────────────────────────────
    barcode = f"BC-{uuid.uuid4().hex[:10]}"
    resp = await client.post(f"/api/lab/orders/{order_id}/collect", json={
        "barcode": barcode,
        "container_type": "EDTA (purple)",
        "collection_site": "Left antecubital",
        "fasting_confirmed": True,
    })
    assert resp.status_code == 200, resp.text
    order = resp.json()
    assert order["status"] == "collected"
    assert order["fasting_confirmed"] is True
    assert len(order["specimens"]) == 1
    assert order["specimens"][0]["status"] == "collected"
    assert order["specimens"][0]["accession_number"] is None
    assert all(i["status"] == "collected" for i in order["items"])

    # ── accession ─────────────────────────────────────────────────────────
    resp = await client.post("/api/lab/specimens/accession", json={"barcode": barcode})
    assert resp.status_code == 200, resp.text
    order = resp.json()
    assert order["status"] == "received"
    spec = order["specimens"][0]
    assert spec["status"] == "received"
    assert spec["accession_number"].startswith("LAB-")
    assert all(i["status"] == "received" for i in order["items"])


@pytest.mark.asyncio
async def test_create_order_unknown_test_rejected(client, db, hospital, patient_with_consent):
    patient, _user = patient_with_consent
    resp = await client.post("/api/lab/orders", json={
        "patient_id": str(patient.id),
        "test_ids": [str(uuid.uuid4())],
    })
    assert resp.status_code == 400
    assert "Unknown test" in resp.json()["detail"]


@pytest.mark.asyncio
async def test_create_order_bad_priority_rejected(client, db, hospital, patient_with_consent):
    patient, _user = patient_with_consent
    cbc, _tsh = await _make_tests(db, hospital)
    resp = await client.post("/api/lab/orders", json={
        "patient_id": str(patient.id),
        "test_ids": [str(cbc.id)],
        "priority": "yesterday",
    })
    assert resp.status_code == 400
    assert "priority" in resp.json()["detail"].lower()


@pytest.mark.asyncio
async def test_duplicate_barcode_rejected(client, db, hospital, patient_with_consent):
    patient, _user = patient_with_consent
    cbc, _tsh = await _make_tests(db, hospital)
    barcode = f"DUP-{uuid.uuid4().hex[:8]}"

    for _ in range(2):
        r = await client.post("/api/lab/orders", json={
            "patient_id": str(patient.id),
            "test_ids": [str(cbc.id)],
        })
        order_id = r.json()["id"]
        collect = await client.post(f"/api/lab/orders/{order_id}/collect", json={"barcode": barcode})
        last_status = collect.status_code

    # First collect succeeds; the second reuses the barcode and is rejected.
    assert last_status == 400


@pytest.mark.asyncio
async def test_reject_blocks_accession(client, db, hospital, patient_with_consent):
    patient, _user = patient_with_consent
    cbc, _tsh = await _make_tests(db, hospital)

    r = await client.post("/api/lab/orders", json={
        "patient_id": str(patient.id),
        "test_ids": [str(cbc.id)],
    })
    order_id = r.json()["id"]
    barcode = f"REJ-{uuid.uuid4().hex[:8]}"
    collect = await client.post(f"/api/lab/orders/{order_id}/collect", json={"barcode": barcode})
    specimen_id = collect.json()["specimens"][0]["id"]

    rej = await client.post(f"/api/lab/specimens/{specimen_id}/reject", json={"reason": "haemolysed"})
    assert rej.status_code == 200, rej.text
    order = rej.json()
    assert order["specimens"][0]["status"] == "rejected"
    assert order["specimens"][0]["rejection_reason"] == "haemolysed"
    assert all(i["status"] == "rejected" for i in order["items"])

    # Accessioning a rejected specimen is refused.
    acc = await client.post("/api/lab/specimens/accession", json={"barcode": barcode})
    assert acc.status_code == 400
