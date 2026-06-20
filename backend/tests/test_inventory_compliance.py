"""Inventory portal Phase 5 tests — expiry tiers, recall, cold-chain, register.

Covers the multi-tier expiry report buckets; recall raise (quarantines
matching batches across stores) + trace (locations + GRN provenance) +
close; cold-chain excursion (auto-quarantine) + resolve release/discard;
and the controlled-substance register movements.
"""
from __future__ import annotations

import uuid
from datetime import date, timedelta

import httpx
import pytest
from jose import jwt
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings


def _auth(role: str, uid: uuid.UUID | None = None) -> dict[str, str]:
    return {"Authorization": "Bearer " + jwt.encode(
        {"sub": str(uid or uuid.uuid4()), "role": role}, settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)}


@pytest.fixture
async def inv_user(db: AsyncSession):
    from app.models.user import User, UserRole
    u = User(mobile=None, email=f"inv-{uuid.uuid4().hex[:6]}@e.com", role=UserRole.inventory_manager, is_active=True)
    db.add(u); await db.flush()
    return u.id


@pytest.fixture
async def stores(db: AsyncSession, hospital):
    from app.models.inventory_portal import Store, StoreType
    central = Store(hospital_id=hospital.id, code="CENTRAL", name_en="Central Store", store_type=StoreType.central)
    ward = Store(hospital_id=hospital.id, code="WARD-1", name_en="Ward 1", store_type=StoreType.ward)
    db.add_all([central, ward]); await db.flush()
    return central, ward


async def _item(client, uid, **over) -> dict:
    body = {"item_code": f"RH-{uuid.uuid4().hex[:6].upper()}", "name_en": "Item", "category": "consumable",
            "uom": "box", "reorder_point": 5, "default_cost_paise": 10000}
    body.update(over)
    r = await client.post("/api/inventory/items", json=body, headers=_auth("inventory_manager", uid))
    assert r.status_code == 201, r.text
    return r.json()


async def _stock(db, item_id, store_id, batch, qty, days):
    from app.models.inventory_portal import SupplyBatch
    b = SupplyBatch(item_id=uuid.UUID(item_id), store_id=store_id, batch_number=batch,
                    expiry_date=date.today() + timedelta(days=days), quantity_available=qty, cost_price_paise=10000)
    db.add(b); await db.flush()
    return b


# ── Expiry tiers ──────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_expiry_report_buckets(client, db: AsyncSession, inv_user, stores):
    central, _ = stores
    item = await _item(client, inv_user)
    await _stock(db, item["id"], central.id, "EXP", 4, -5)    # expired
    await _stock(db, item["id"], central.id, "D7", 5, 5)      # within 7
    await _stock(db, item["id"], central.id, "D30", 6, 20)    # within 30
    await _stock(db, item["id"], central.id, "D90", 7, 60)    # within 90
    await _stock(db, item["id"], central.id, "FAR", 8, 300)   # outside horizon

    rep = (await client.get("/api/inventory/expiry-report", params={"hospital_id": str(central.hospital_id)})).json()
    assert rep["expired_count"] == 1
    assert rep["within_7_count"] == 1
    assert rep["within_30_count"] == 1
    assert rep["within_90_count"] == 1
    assert {b["batch_number"] for b in rep["within_7"]} == {"D7"}


# ── Recall ────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_recall_quarantines_and_traces(client, db: AsyncSession, inv_user, hospital, stores):
    central, ward = stores
    item = await _item(client, inv_user)
    # Receive the same batch into two stores via GRN (gives trace provenance).
    for st, qty in [(central, 20), (ward, 10)]:
        grn = {"hospital_id": str(hospital.id), "store_id": str(st.id),
               "lines": [{"item_id": item["id"], "batch_number": "RC1", "quantity": qty, "expiry_date": "2027-01-31"}]}
        assert (await client.post("/api/inventory/goods-receipts", json=grn, headers=_auth("store_keeper", inv_user))).status_code == 201

    rec = await client.post("/api/inventory/recalls",
                            json={"batch_number": "RC1", "item_id": item["id"], "hospital_id": str(hospital.id),
                                  "recall_class": "class_i", "reason": "vendor recall"},
                            headers=_auth("inventory_manager", inv_user))
    assert rec.status_code == 201, rec.text
    body = rec.json()
    assert body["recall_number"].startswith("RCL-")
    assert body["affected_batch_count"] == 2
    assert body["affected_quantity"] == 30

    # Both batches now recalled (excluded from active stock list).
    active = (await client.get("/api/inventory/batches", params={"item_id": item["id"], "status": "active"})).json()
    assert active == []

    trace = (await client.get("/api/inventory/recall-trace", params={"batch_number": "RC1", "item_id": item["id"]})).json()
    assert len(trace["locations"]) == 2
    assert len(trace["receipts"]) == 2
    assert {loc["status"] for loc in trace["locations"]} == {"recalled"}
    assert len(trace["recalls"]) == 1

    closed = await client.post(f"/api/inventory/recalls/{body['id']}/close", headers=_auth("inventory_manager", inv_user))
    assert closed.json()["status"] == "closed"


# ── Cold-chain ────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_cold_chain_excursion_quarantine_and_release(client, db: AsyncSession, inv_user, hospital, stores):
    central, _ = stores
    item = await _item(client, inv_user, is_cold_chain=True)
    batch = await _stock(db, item["id"], central.id, "CC1", 30, 200)

    exc = await client.post("/api/inventory/cold-chain",
                            json={"hospital_id": str(hospital.id), "store_id": str(central.id), "batch_id": str(batch.id),
                                  "item_id": item["id"], "temperature_c": 14.5, "breach_type": "high", "duration_minutes": 90},
                            headers=_auth("store_keeper", inv_user))
    assert exc.status_code == 201, exc.text
    assert exc.json()["status"] == "open"
    # Batch quarantined → no longer in active list.
    assert (await client.get("/api/inventory/batches", params={"item_id": item["id"], "status": "active"})).json() == []
    quar = (await client.get("/api/inventory/batches", params={"item_id": item["id"], "status": "quarantined"})).json()
    assert len(quar) == 1

    # Release → batch active again.
    rel = await client.post(f"/api/inventory/cold-chain/{exc.json()['id']}/resolve",
                            json={"action": "release"}, headers=_auth("inventory_manager", inv_user))
    assert rel.json()["status"] == "released"
    assert len((await client.get("/api/inventory/batches", params={"item_id": item["id"], "status": "active"})).json()) == 1


@pytest.mark.asyncio
async def test_cold_chain_discard(client, db: AsyncSession, inv_user, hospital, stores):
    central, _ = stores
    item = await _item(client, inv_user, is_cold_chain=True)
    batch = await _stock(db, item["id"], central.id, "CC2", 30, 200)
    exc = (await client.post("/api/inventory/cold-chain",
                             json={"hospital_id": str(hospital.id), "store_id": str(central.id), "batch_id": str(batch.id),
                                   "temperature_c": -2.0, "breach_type": "low"},
                             headers=_auth("store_keeper", inv_user))).json()
    disc = await client.post(f"/api/inventory/cold-chain/{exc['id']}/resolve",
                             json={"action": "discard"}, headers=_auth("inventory_manager", inv_user))
    assert disc.json()["status"] == "discarded"
    # Nothing active or quarantined left.
    assert (await client.get("/api/inventory/batches", params={"item_id": item["id"], "status": "active"})).json() == []


# ── Controlled register ───────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_controlled_register(client, db: AsyncSession, inv_user, hospital, stores):
    central, _ = stores
    item = await _item(client, inv_user, is_controlled=True)
    grn = {"hospital_id": str(hospital.id), "store_id": str(central.id),
           "lines": [{"item_id": item["id"], "batch_number": "CS1", "quantity": 20, "expiry_date": "2027-01-31"}]}
    await client.post("/api/inventory/goods-receipts", json=grn, headers=_auth("store_keeper", inv_user))

    reg = (await client.get("/api/inventory/controlled-register", params={"hospital_id": str(hospital.id)})).json()
    mine = next(r for r in reg if r["item_id"] == item["id"])
    assert mine["on_hand"] == 20
    assert any(m["kind"] == "receipt" and m["quantity"] == 20 for m in mine["movements"])
