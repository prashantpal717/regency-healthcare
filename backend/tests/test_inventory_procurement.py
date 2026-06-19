"""Inventory portal Phase 2 tests — vendors, goods receipt (GRN), GS1 parse.

Covers vendor create/duplicate/list, GRN receiving (batch create + top-up,
stock + dashboard reflection, GRN-number format), receiving validations
(missing expiry, wrong hospital/store), RBAC on receiving, and GS1 payload
parsing (parenthesised + raw, item match by barcode). A real
``inventory_manager`` user backs writes (GRN.received_by FKs users.id).
"""
from __future__ import annotations

import uuid
from datetime import date

import httpx
import pytest
from jose import jwt
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings


def _auth(role: str, user_id: uuid.UUID | None = None) -> dict[str, str]:
    token = jwt.encode(
        {"sub": str(user_id or uuid.uuid4()), "role": role},
        settings.JWT_SECRET,
        algorithm=settings.JWT_ALGORITHM,
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
async def inv_user(db: AsyncSession):
    from app.models.user import User, UserRole

    u = User(mobile=None, email=f"inv-{uuid.uuid4().hex[:6]}@e.com",
             role=UserRole.inventory_manager, is_active=True)
    db.add(u)
    await db.flush()
    return u.id


@pytest.fixture
async def store(db: AsyncSession, hospital):
    from app.models.inventory_portal import Store, StoreType

    s = Store(hospital_id=hospital.id, code="CENTRAL", name_en="Central Store",
              store_type=StoreType.central)
    db.add(s)
    await db.flush()
    return s


async def _make_item(client: httpx.AsyncClient, inv_user, **over) -> dict:
    body = {
        "item_code": f"RH-{uuid.uuid4().hex[:6].upper()}",
        "name_en": "Test Item",
        "category": "consumable",
        "uom": "box",
        "reorder_point": 10,
        "default_cost_paise": 10000,
    }
    body.update(over)
    resp = await client.post("/api/inventory/items", json=body, headers=_auth("inventory_manager", inv_user))
    assert resp.status_code == 201, resp.text
    return resp.json()


# ── Vendors ───────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_vendor_create_duplicate_list(client: httpx.AsyncClient, inv_user):
    body = {"code": "VEND-1", "name_en": "MedSupply Co", "gstin": "09ABCDE1234F1Z5"}
    resp = await client.post("/api/inventory/vendors", json=body, headers=_auth("procurement_officer", inv_user))
    assert resp.status_code == 201, resp.text

    dup = await client.post("/api/inventory/vendors", json=body, headers=_auth("procurement_officer", inv_user))
    assert dup.status_code == 400

    listed = (await client.get("/api/inventory/vendors")).json()
    assert any(v["code"] == "VEND-1" for v in listed)


@pytest.mark.asyncio
async def test_vendor_create_requires_role(client: httpx.AsyncClient):
    anon = await client.post("/api/inventory/vendors", json={"code": "X", "name_en": "Y"})
    assert anon.status_code == 401
    forbidden = await client.post("/api/inventory/vendors", json={"code": "X", "name_en": "Y"}, headers=_auth("nurse"))
    assert forbidden.status_code == 403


# ── Goods receipt ─────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_grn_receives_and_increments_stock(client: httpx.AsyncClient, db: AsyncSession, inv_user, hospital, store):
    item = await _make_item(client, inv_user, reorder_point=5)
    vendor = (await client.post("/api/inventory/vendors", json={"code": "V1", "name_en": "Acme"},
                                headers=_auth("inventory_manager", inv_user))).json()

    grn_body = {
        "hospital_id": str(hospital.id),
        "store_id": str(store.id),
        "vendor_id": vendor["id"],
        "invoice_number": "INV-99",
        "lines": [
            {"item_id": item["id"], "batch_number": "B1", "quantity": 40,
             "expiry_date": "2027-01-31", "cost_price_paise": 10000},
        ],
    }
    resp = await client.post("/api/inventory/goods-receipts", json=grn_body, headers=_auth("store_keeper", inv_user))
    assert resp.status_code == 201, resp.text
    grn = resp.json()
    assert grn["grn_number"].startswith("GRN-")
    assert grn["total_value_paise"] == 40 * 10000
    assert grn["line_count"] == 1
    assert grn["vendor_name_en"] == "Acme"

    # Stock now visible on the item roll-up.
    got = (await client.get(f"/api/inventory/items/{item['id']}")).json()
    assert got["total_on_hand"] == 40
    assert got["stock_status"] == "ok"

    # A second receipt of the SAME batch tops up (not duplicates).
    grn_body["lines"][0]["quantity"] = 10
    resp2 = await client.post("/api/inventory/goods-receipts", json=grn_body, headers=_auth("store_keeper", inv_user))
    assert resp2.status_code == 201
    got2 = (await client.get(f"/api/inventory/items/{item['id']}")).json()
    assert got2["total_on_hand"] == 50

    batches = (await client.get("/api/inventory/batches", params={"item_id": item["id"]})).json()
    assert len(batches) == 1  # topped up, single batch row

    history = (await client.get("/api/inventory/goods-receipts", params={"hospital_id": str(hospital.id)})).json()
    assert len(history) == 2


@pytest.mark.asyncio
async def test_grn_requires_expiry_for_tracked_item(client: httpx.AsyncClient, inv_user, hospital, store):
    item = await _make_item(client, inv_user, track_expiry=True)
    body = {
        "hospital_id": str(hospital.id), "store_id": str(store.id),
        "lines": [{"item_id": item["id"], "batch_number": "B1", "quantity": 5}],
    }
    resp = await client.post("/api/inventory/goods-receipts", json=body, headers=_auth("store_keeper", inv_user))
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_grn_non_expiry_item_ok_without_expiry(client: httpx.AsyncClient, inv_user, hospital, store):
    item = await _make_item(client, inv_user, category="equipment", track_expiry=False)
    body = {
        "hospital_id": str(hospital.id), "store_id": str(store.id),
        "lines": [{"item_id": item["id"], "batch_number": "NA", "quantity": 3}],
    }
    resp = await client.post("/api/inventory/goods-receipts", json=body, headers=_auth("store_keeper", inv_user))
    assert resp.status_code == 201, resp.text


@pytest.mark.asyncio
async def test_grn_wrong_hospital_for_store(client: httpx.AsyncClient, inv_user, store):
    item = await _make_item(client, inv_user, track_expiry=False)
    body = {
        "hospital_id": str(uuid.uuid4()),  # not the store's hospital
        "store_id": str(store.id),
        "lines": [{"item_id": item["id"], "batch_number": "NA", "quantity": 3}],
    }
    resp = await client.post("/api/inventory/goods-receipts", json=body, headers=_auth("store_keeper", inv_user))
    assert resp.status_code == 400


@pytest.mark.asyncio
async def test_grn_requires_role(client: httpx.AsyncClient, hospital, store):
    body = {"hospital_id": str(hospital.id), "store_id": str(store.id),
            "lines": [{"item_id": str(uuid.uuid4()), "batch_number": "B", "quantity": 1}]}
    anon = await client.post("/api/inventory/goods-receipts", json=body)
    assert anon.status_code == 401
    forbidden = await client.post("/api/inventory/goods-receipts", json=body, headers=_auth("nurse"))
    assert forbidden.status_code == 403


# ── GS1 parsing ───────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_parse_gs1_parenthesised_and_match(client: httpx.AsyncClient, inv_user):
    item = await _make_item(client, inv_user, barcode="08901234567890")
    resp = await client.post(
        "/api/inventory/parse-gs1",
        json={"barcode": "(01)08901234567890(17)261231(10)LOT9"},
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["gtin"] == "08901234567890"
    assert data["batch_number"] == "LOT9"
    assert data["expiry_date"] == "2026-12-31"
    assert data["item_id"] == item["id"]
    assert data["item_code"] == item["item_code"]


@pytest.mark.asyncio
async def test_parse_gs1_raw_and_eom_expiry(client: httpx.AsyncClient):
    # Raw GS1: (01)GTIN (17)2612(00→EOM) (10)AB12 with no separator (10 is last).
    raw = "01" + "08901234567891" + "17" + "261200" + "10" + "AB12"
    resp = await client.post("/api/inventory/parse-gs1", json={"barcode": raw})
    assert resp.status_code == 200
    data = resp.json()
    assert data["gtin"] == "08901234567891"
    assert data["batch_number"] == "AB12"
    assert data["expiry_date"] == "2026-12-31"  # DD=00 → end of month
    assert data["item_id"] is None  # no matching item seeded
