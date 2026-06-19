"""Inventory portal Phase 3 tests — indents, FEFO transfers, cycle counts.

Covers the indent lifecycle (raise → approve → issue with FEFO transfer
central→ward), separation of duties on approval, partial issue when the
source is short, cancel/reject, and the cycle-count flow (open snapshot →
enter count → complete adjustment), plus RBAC. Real users back writes
because indents/counts carry FKs to users.id.
"""
from __future__ import annotations

import uuid
from datetime import date, timedelta

import httpx
import pytest
from jose import jwt
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings


def _auth(role: str, user_id: uuid.UUID | None = None) -> dict[str, str]:
    token = jwt.encode({"sub": str(user_id or uuid.uuid4()), "role": role},
                       settings.JWT_SECRET, algorithm=settings.JWT_ALGORITHM)
    return {"Authorization": f"Bearer {token}"}


async def _user(db: AsyncSession, role: str) -> uuid.UUID:
    from app.models.user import User, UserRole
    u = User(mobile=None, email=f"{role}-{uuid.uuid4().hex[:6]}@e.com", role=UserRole(role), is_active=True)
    db.add(u)
    await db.flush()
    return u.id


@pytest.fixture
async def raiser(db: AsyncSession):
    return await _user(db, "store_keeper")


@pytest.fixture
async def approver(db: AsyncSession):
    return await _user(db, "inventory_manager")


@pytest.fixture
async def stores(db: AsyncSession, hospital):
    """(central, ward) store pair in the same hospital."""
    from app.models.inventory_portal import Store, StoreType
    central = Store(hospital_id=hospital.id, code="CENTRAL", name_en="Central Store", store_type=StoreType.central)
    ward = Store(hospital_id=hospital.id, code="WARD-1", name_en="Ward 1", store_type=StoreType.ward)
    db.add_all([central, ward])
    await db.flush()
    return central, ward


async def _item(client: httpx.AsyncClient, uid) -> dict:
    body = {"item_code": f"RH-{uuid.uuid4().hex[:6].upper()}", "name_en": "Item",
            "category": "consumable", "uom": "box", "reorder_point": 5, "default_cost_paise": 10000}
    r = await client.post("/api/inventory/items", json=body, headers=_auth("inventory_manager", uid))
    assert r.status_code == 201, r.text
    return r.json()


async def _stock(db: AsyncSession, item_id, store_id, batch, qty, days):
    from app.models.inventory_portal import SupplyBatch
    b = SupplyBatch(item_id=uuid.UUID(item_id), store_id=store_id, batch_number=batch,
                    expiry_date=date.today() + timedelta(days=days), quantity_available=qty,
                    cost_price_paise=10000)
    db.add(b)
    await db.flush()
    return b


# ── Indents ───────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_indent_full_flow_fefo_transfer(client, db: AsyncSession, raiser, approver, stores):
    central, ward = stores
    item = await _item(client, approver)
    # Two batches in central: earlier-expiry should be drained first (FEFO).
    await _stock(db, item["id"], central.id, "EARLY", 30, 30)
    await _stock(db, item["id"], central.id, "LATE", 30, 300)

    # Raise.
    body = {
        "hospital_id": str(central.hospital_id),
        "requesting_store_id": str(ward.id),
        "source_store_id": str(central.id),
        "lines": [{"item_id": item["id"], "quantity_requested": 40}],
    }
    raised = await client.post("/api/inventory/indents", json=body, headers=_auth("store_keeper", raiser))
    assert raised.status_code == 201, raised.text
    ind = raised.json()
    assert ind["status"] == "pending"
    assert ind["indent_number"].startswith("INV-IND-")

    # Approve with a DIFFERENT user (SoD ok).
    appr = await client.post(f"/api/inventory/indents/{ind['id']}/approve", json={"lines": []},
                             headers=_auth("inventory_manager", approver))
    assert appr.status_code == 200, appr.text
    assert appr.json()["status"] == "approved"
    assert appr.json()["lines"][0]["quantity_approved"] == 40

    # Issue → FEFO transfer central → ward.
    issued = await client.post(f"/api/inventory/indents/{ind['id']}/issue", headers=_auth("inventory_manager", approver))
    assert issued.status_code == 200, issued.text
    assert issued.json()["status"] == "issued"
    assert issued.json()["lines"][0]["quantity_issued"] == 40

    # Ward now holds 40; central drained EARLY (30) fully + 10 from LATE.
    ward_batches = (await client.get("/api/inventory/batches", params={"store_id": str(ward.id), "item_id": item["id"]})).json()
    assert sum(b["quantity_available"] for b in ward_batches) == 40
    central_batches = (await client.get("/api/inventory/batches", params={"store_id": str(central.id), "item_id": item["id"]})).json()
    by_batch = {b["batch_number"]: b["quantity_available"] for b in central_batches}
    assert by_batch.get("EARLY", 0) == 0  # FEFO drained the earliest expiry first
    assert by_batch.get("LATE", 0) == 20


@pytest.mark.asyncio
async def test_indent_separation_of_duties(client, db: AsyncSession, raiser, stores):
    central, ward = stores
    item = await _item(client, raiser)
    body = {"hospital_id": str(central.hospital_id), "requesting_store_id": str(ward.id),
            "source_store_id": str(central.id), "lines": [{"item_id": item["id"], "quantity_requested": 5}]}
    ind = (await client.post("/api/inventory/indents", json=body, headers=_auth("store_keeper", raiser))).json()
    # Same user approving their own indent → 403.
    resp = await client.post(f"/api/inventory/indents/{ind['id']}/approve", json={"lines": []},
                             headers=_auth("store_keeper", raiser))
    assert resp.status_code == 403


@pytest.mark.asyncio
async def test_indent_partial_issue_when_short(client, db: AsyncSession, raiser, approver, stores):
    central, ward = stores
    item = await _item(client, approver)
    await _stock(db, item["id"], central.id, "ONLY", 10, 100)  # only 10 available
    body = {"hospital_id": str(central.hospital_id), "requesting_store_id": str(ward.id),
            "source_store_id": str(central.id), "lines": [{"item_id": item["id"], "quantity_requested": 25}]}
    ind = (await client.post("/api/inventory/indents", json=body, headers=_auth("store_keeper", raiser))).json()
    await client.post(f"/api/inventory/indents/{ind['id']}/approve", json={"lines": []}, headers=_auth("inventory_manager", approver))
    issued = (await client.post(f"/api/inventory/indents/{ind['id']}/issue", headers=_auth("inventory_manager", approver))).json()
    assert issued["lines"][0]["quantity_issued"] == 10  # partial


@pytest.mark.asyncio
async def test_indent_reject_and_same_store_rejected(client, db: AsyncSession, raiser, stores):
    central, ward = stores
    item = await _item(client, raiser)
    # Same source + requesting store → 400.
    bad = {"hospital_id": str(central.hospital_id), "requesting_store_id": str(central.id),
           "source_store_id": str(central.id), "lines": [{"item_id": item["id"], "quantity_requested": 1}]}
    assert (await client.post("/api/inventory/indents", json=bad, headers=_auth("store_keeper", raiser))).status_code == 400

    body = {"hospital_id": str(central.hospital_id), "requesting_store_id": str(ward.id),
            "source_store_id": str(central.id), "lines": [{"item_id": item["id"], "quantity_requested": 5}]}
    ind = (await client.post("/api/inventory/indents", json=body, headers=_auth("store_keeper", raiser))).json()
    rej = await client.post(f"/api/inventory/indents/{ind['id']}/reject", headers=_auth("inventory_manager", raiser))
    assert rej.status_code == 200
    assert rej.json()["status"] == "rejected"


@pytest.mark.asyncio
async def test_indent_requires_role(client, hospital, stores):
    central, ward = stores
    body = {"hospital_id": str(hospital.id), "requesting_store_id": str(ward.id),
            "source_store_id": str(central.id), "lines": [{"item_id": str(uuid.uuid4()), "quantity_requested": 1}]}
    assert (await client.post("/api/inventory/indents", json=body)).status_code == 401
    assert (await client.post("/api/inventory/indents", json=body, headers=_auth("nurse"))).status_code == 403


# ── Cycle counts ──────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_cycle_count_flow_adjusts_stock(client, db: AsyncSession, approver, stores):
    central, _ = stores
    item = await _item(client, approver)
    await _stock(db, item["id"], central.id, "B1", 50, 200)

    opened = await client.post("/api/inventory/stock-counts",
                               json={"hospital_id": str(central.hospital_id), "store_id": str(central.id)},
                               headers=_auth("store_keeper", approver))
    assert opened.status_code == 201, opened.text
    count = opened.json()
    assert count["count_number"].startswith("INV-CNT-")
    assert len(count["lines"]) == 1
    line = count["lines"][0]
    assert line["system_qty"] == 50

    # Physical count finds 47 (3 short).
    upd = await client.patch(f"/api/inventory/stock-counts/{count['id']}/lines/{line['id']}",
                             json={"counted_qty": 47, "reason_code": "damage"},
                             headers=_auth("store_keeper", approver))
    assert upd.status_code == 200
    assert upd.json()["lines"][0]["variance"] == -3

    # Complete → batch quantity is adjusted to the counted figure.
    done = await client.post(f"/api/inventory/stock-counts/{count['id']}/complete",
                             headers=_auth("inventory_manager", approver))
    assert done.status_code == 200
    assert done.json()["status"] == "completed"
    assert done.json()["lines"][0]["applied"] is True

    batches = (await client.get("/api/inventory/batches", params={"store_id": str(central.id), "item_id": item["id"]})).json()
    assert batches[0]["quantity_available"] == 47


@pytest.mark.asyncio
async def test_cycle_count_complete_twice_rejected(client, db: AsyncSession, approver, stores):
    central, _ = stores
    item = await _item(client, approver)
    await _stock(db, item["id"], central.id, "B1", 10, 200)
    count = (await client.post("/api/inventory/stock-counts",
                               json={"hospital_id": str(central.hospital_id), "store_id": str(central.id)},
                               headers=_auth("store_keeper", approver))).json()
    await client.post(f"/api/inventory/stock-counts/{count['id']}/complete", headers=_auth("inventory_manager", approver))
    again = await client.post(f"/api/inventory/stock-counts/{count['id']}/complete", headers=_auth("inventory_manager", approver))
    assert again.status_code == 400
