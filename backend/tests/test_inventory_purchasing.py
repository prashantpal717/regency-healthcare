"""Inventory portal Phase 4 tests — requisitions, POs, receiving, returns.

Covers reorder suggestions (+ open-PO suppression), the PO lifecycle
(create → approve w/ SoD → send → cancel guard), requisition approve +
convert → PO, receiving against a PO (GRN with po_id bumps received qty +
status), and vendor returns (FEFO decrement + insufficient-stock guard).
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


async def _mkuser(db: AsyncSession, role: str) -> uuid.UUID:
    from app.models.user import User, UserRole
    u = User(mobile=None, email=f"{role}-{uuid.uuid4().hex[:6]}@e.com", role=UserRole(role), is_active=True)
    db.add(u); await db.flush()
    return u.id


@pytest.fixture
async def raiser(db): return await _mkuser(db, "store_keeper")


@pytest.fixture
async def approver(db): return await _mkuser(db, "procurement_officer")


@pytest.fixture
async def store(db, hospital):
    from app.models.inventory_portal import Store, StoreType
    s = Store(hospital_id=hospital.id, code="CENTRAL", name_en="Central Store", store_type=StoreType.central)
    db.add(s); await db.flush()
    return s


@pytest.fixture
async def vendor(db):
    from app.models.inventory_portal import Vendor
    v = Vendor(code=f"V-{uuid.uuid4().hex[:5]}", name_en="Acme Supplies")
    db.add(v); await db.flush()
    return v


async def _item(client, uid, **over) -> dict:
    body = {"item_code": f"RH-{uuid.uuid4().hex[:6].upper()}", "name_en": "Item", "category": "consumable",
            "uom": "box", "reorder_point": 10, "default_cost_paise": 10000}
    body.update(over)
    r = await client.post("/api/inventory/items", json=body, headers=_auth("inventory_manager", uid))
    assert r.status_code == 201, r.text
    return r.json()


# ── Reorder suggestions ───────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_reorder_suggestions_and_open_po_flag(client, db: AsyncSession, raiser, approver, store, vendor):
    item = await _item(client, approver, reorder_point=10, max_stock=50)  # 0 on hand → below reorder
    sugg = (await client.get("/api/inventory/reorder-suggestions", params={"hospital_id": str(store.hospital_id)})).json()
    mine = next(s for s in sugg if s["item_id"] == item["id"])
    assert mine["suggested_qty"] == 50  # top up to max_stock from 0
    assert mine["has_open_po"] is False

    # Raise a PO for the item → suggestion now flags has_open_po.
    po_body = {"hospital_id": str(store.hospital_id), "store_id": str(store.id), "vendor_id": vendor.id if isinstance(vendor.id, str) else str(vendor.id),
               "lines": [{"item_id": item["id"], "quantity_ordered": 50}]}
    assert (await client.post("/api/inventory/purchase-orders", json=po_body, headers=_auth("procurement_officer", approver))).status_code == 201
    sugg2 = (await client.get("/api/inventory/reorder-suggestions", params={"hospital_id": str(store.hospital_id)})).json()
    assert next(s for s in sugg2 if s["item_id"] == item["id"])["has_open_po"] is True


# ── Purchase orders ───────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_po_lifecycle_and_sod(client, db: AsyncSession, raiser, approver, store, vendor):
    item = await _item(client, approver)
    body = {"hospital_id": str(store.hospital_id), "store_id": str(store.id), "vendor_id": str(vendor.id),
            "lines": [{"item_id": item["id"], "quantity_ordered": 20, "unit_cost_paise": 10000}]}
    po = (await client.post("/api/inventory/purchase-orders", json=body, headers=_auth("store_keeper", raiser))).json()
    assert po["status"] == "draft"
    assert po["po_number"].startswith("PO-")
    assert po["total_value_paise"] == 200000

    # SoD: raiser cannot approve their own PO.
    assert (await client.post(f"/api/inventory/purchase-orders/{po['id']}/approve", headers=_auth("store_keeper", raiser))).status_code == 403
    # Approve with a different user → sent.
    assert (await client.post(f"/api/inventory/purchase-orders/{po['id']}/approve", headers=_auth("procurement_officer", approver))).json()["status"] == "approved"
    assert (await client.post(f"/api/inventory/purchase-orders/{po['id']}/send", headers=_auth("procurement_officer", approver))).json()["status"] == "sent"
    # Cannot cancel a received PO — but sent can still cancel.
    assert (await client.post(f"/api/inventory/purchase-orders/{po['id']}/cancel", headers=_auth("procurement_officer", approver))).json()["status"] == "cancelled"


@pytest.mark.asyncio
async def test_po_requires_role(client, store, vendor):
    body = {"hospital_id": str(store.hospital_id), "store_id": str(store.id), "vendor_id": str(vendor.id),
            "lines": [{"item_id": str(uuid.uuid4()), "quantity_ordered": 1}]}
    assert (await client.post("/api/inventory/purchase-orders", json=body)).status_code == 401
    assert (await client.post("/api/inventory/purchase-orders", json=body, headers=_auth("nurse"))).status_code == 403


# ── Receiving against a PO ────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_receive_against_po_updates_status(client, db: AsyncSession, raiser, approver, store, vendor):
    item = await _item(client, approver)
    body = {"hospital_id": str(store.hospital_id), "store_id": str(store.id), "vendor_id": str(vendor.id),
            "lines": [{"item_id": item["id"], "quantity_ordered": 30, "unit_cost_paise": 10000}]}
    po = (await client.post("/api/inventory/purchase-orders", json=body, headers=_auth("store_keeper", raiser))).json()
    await client.post(f"/api/inventory/purchase-orders/{po['id']}/approve", headers=_auth("procurement_officer", approver))
    await client.post(f"/api/inventory/purchase-orders/{po['id']}/send", headers=_auth("procurement_officer", approver))

    # Partial receipt (10 of 30) against the PO.
    grn = {"hospital_id": str(store.hospital_id), "store_id": str(store.id), "vendor_id": str(vendor.id),
           "po_id": po["id"], "lines": [{"item_id": item["id"], "batch_number": "B1", "quantity": 10, "expiry_date": "2027-06-30"}]}
    assert (await client.post("/api/inventory/goods-receipts", json=grn, headers=_auth("store_keeper", raiser))).status_code == 201
    after = (await client.get(f"/api/inventory/purchase-orders/{po['id']}")).json()
    assert after["status"] == "partially_received"
    assert after["lines"][0]["quantity_received"] == 10

    # Receive the rest → fully received.
    grn["lines"][0]["quantity"] = 20
    grn["lines"][0]["batch_number"] = "B2"
    await client.post("/api/inventory/goods-receipts", json=grn, headers=_auth("store_keeper", raiser))
    assert (await client.get(f"/api/inventory/purchase-orders/{po['id']}")).json()["status"] == "received"


# ── Requisitions ──────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_requisition_approve_and_convert_to_po(client, db: AsyncSession, raiser, approver, store, vendor):
    item = await _item(client, approver)
    body = {"hospital_id": str(store.hospital_id), "store_id": str(store.id),
            "lines": [{"item_id": item["id"], "quantity": 15}]}
    req = (await client.post("/api/inventory/requisitions", json=body, headers=_auth("store_keeper", raiser))).json()
    assert req["status"] == "pending"
    assert req["requisition_number"].startswith("REQ-")

    # SoD on requisition approval.
    assert (await client.post(f"/api/inventory/requisitions/{req['id']}/approve", headers=_auth("store_keeper", raiser))).status_code == 403
    assert (await client.post(f"/api/inventory/requisitions/{req['id']}/approve", headers=_auth("procurement_officer", approver))).json()["status"] == "approved"

    # Convert → creates a draft PO carrying the requisition's lines.
    conv = await client.post(f"/api/inventory/requisitions/{req['id']}/convert", json={"vendor_id": str(vendor.id)}, headers=_auth("procurement_officer", approver))
    assert conv.status_code == 201, conv.text
    po = conv.json()
    assert po["status"] == "draft"
    assert po["lines"][0]["quantity_ordered"] == 15

    assert (await client.get(f"/api/inventory/requisitions/{req['id']}")).json()["status"] == "converted"


# ── Vendor returns ────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_vendor_return_decrements_stock(client, db: AsyncSession, approver, store, vendor):
    from app.models.inventory_portal import SupplyBatch
    item = await _item(client, approver)
    db.add(SupplyBatch(item_id=uuid.UUID(item["id"]), store_id=store.id, batch_number="B1",
                       expiry_date=date.today() + timedelta(days=100), quantity_available=40, cost_price_paise=10000))
    await db.flush()

    body = {"hospital_id": str(store.hospital_id), "store_id": str(store.id), "vendor_id": str(vendor.id),
            "reason": "damaged", "lines": [{"item_id": item["id"], "quantity": 15}]}
    ret = await client.post("/api/inventory/returns", json=body, headers=_auth("store_keeper", approver))
    assert ret.status_code == 201, ret.text
    assert ret.json()["return_number"].startswith("RET-")
    assert ret.json()["total_value_paise"] == 150000

    # Stock dropped 40 → 25.
    batches = (await client.get("/api/inventory/batches", params={"item_id": item["id"]})).json()
    assert batches[0]["quantity_available"] == 25


@pytest.mark.asyncio
async def test_vendor_return_insufficient_stock(client, db: AsyncSession, approver, store, vendor):
    item = await _item(client, approver)  # no stock
    body = {"hospital_id": str(store.hospital_id), "store_id": str(store.id), "vendor_id": str(vendor.id),
            "reason": "excess", "lines": [{"item_id": item["id"], "quantity": 5}]}
    assert (await client.post("/api/inventory/returns", json=body, headers=_auth("store_keeper", approver))).status_code == 400
