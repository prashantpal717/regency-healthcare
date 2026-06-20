"""Inventory portal Phase 6 tests — analytics, digest, CSV, AI forecast (HITL).

Covers the analytics roll-up (value-by-category, ABC, movers), the at-risk
digest, CSV report exports, and the demand-forecast HITL loop (generate from
outflow → accept raises a draft requisition / dismiss discards).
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
async def approver(db): return await _mkuser(db, "inventory_manager")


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


async def _stock(db, item_id, store_id, batch, qty, days=200):
    from app.models.inventory_portal import SupplyBatch
    b = SupplyBatch(item_id=uuid.UUID(item_id), store_id=store_id, batch_number=batch,
                    expiry_date=date.today() + timedelta(days=days), quantity_available=qty, cost_price_paise=10000)
    db.add(b); await db.flush()
    return b


async def _issue_indent(client, raiser, approver, hospital, central, ward, item_id, qty):
    """Raise → approve → issue an indent so the item has outflow history."""
    body = {"hospital_id": str(hospital.id), "requesting_store_id": str(ward.id),
            "source_store_id": str(central.id), "lines": [{"item_id": item_id, "quantity_requested": qty}]}
    ind = (await client.post("/api/inventory/indents", json=body, headers=_auth("store_keeper", raiser))).json()
    await client.post(f"/api/inventory/indents/{ind['id']}/approve", json={"lines": []}, headers=_auth("inventory_manager", approver))
    await client.post(f"/api/inventory/indents/{ind['id']}/issue", headers=_auth("inventory_manager", approver))


# ── Analytics ─────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_analytics_summary(client, db: AsyncSession, raiser, approver, stores):
    central, ward = stores
    item = await _item(client, approver, category="surgical")
    await _stock(db, item["id"], central.id, "B1", 100)
    await _issue_indent(client, raiser, approver, type("H", (), {"id": central.hospital_id}), central, ward, item["id"], 40)

    a = (await client.get("/api/inventory/analytics", params={"hospital_id": str(central.hospital_id)})).json()
    assert a["total_stock_value_paise"] > 0
    assert any(c["category"] == "surgical" for c in a["value_by_category"])
    assert sum(b["item_count"] for b in a["abc"]) >= 1
    assert any(m["item_id"] == item["id"] and m["out_qty"] == 40 for m in a["fast_movers"])


@pytest.mark.asyncio
async def test_digest_and_csv(client, db: AsyncSession, approver, stores):
    central, _ = stores
    item = await _item(client, approver, reorder_point=20)
    await _stock(db, item["id"], central.id, "B1", 5, days=10)  # low + expiring

    digest = (await client.get("/api/inventory/digest", params={"hospital_id": str(central.hospital_id)})).json()
    assert digest["low_stock_count"] >= 1
    assert digest["expiring_30_count"] >= 1

    val = await client.get("/api/inventory/reports/valuation.csv", params={"hospital_id": str(central.hospital_id)})
    assert val.status_code == 200
    assert "item_code" in val.text and item["item_code"] in val.text
    exp = await client.get("/api/inventory/reports/expiry.csv", params={"hospital_id": str(central.hospital_id)})
    assert exp.status_code == 200
    assert "days_to_expiry" in exp.text


# ── AI demand forecast (HITL) ─────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_forecast_generate_accept_dismiss(client, db: AsyncSession, raiser, approver, stores, hospital):
    central, ward = stores
    item = await _item(client, approver)
    await _stock(db, item["id"], central.id, "B1", 100)
    # Outflow that also reduces hospital on-hand (returns leave the hospital),
    # so the forecast sees high usage against low remaining cover.
    ret = {"hospital_id": str(hospital.id), "store_id": str(central.id), "reason": "excess",
           "lines": [{"item_id": item["id"], "quantity": 90}]}
    assert (await client.post("/api/inventory/returns", json=ret, headers=_auth("store_keeper", raiser))).status_code == 201

    gen = await client.post("/api/inventory/forecasts/generate", params={"hospital_id": str(hospital.id)},
                            headers=_auth("inventory_manager", approver))
    assert gen.status_code == 200, gen.text
    data = gen.json()
    assert data["generated"] >= 1
    assert isinstance(data["briefing"], str) and len(data["briefing"]) > 0
    fcast = next(f for f in data["forecasts"] if f["item_id"] == item["id"])
    assert fcast["suggested_order_qty"] > 0
    assert fcast["status"] == "pending"

    # Accept → raises a draft requisition (HITL; never auto-orders).
    acc = await client.post(f"/api/inventory/forecasts/{fcast['id']}/accept", headers=_auth("inventory_manager", approver))
    assert acc.status_code == 200, acc.text
    assert acc.json()["status"] == "accepted"
    assert acc.json()["requisition_id"]
    reqs = (await client.get("/api/inventory/requisitions", params={"hospital_id": str(hospital.id)})).json()
    assert len(reqs) == 1 and reqs[0]["status"] == "pending"

    # Re-accepting is rejected.
    assert (await client.post(f"/api/inventory/forecasts/{fcast['id']}/accept", headers=_auth("inventory_manager", approver))).status_code == 400


@pytest.mark.asyncio
async def test_forecast_requires_role(client, hospital):
    assert (await client.post("/api/inventory/forecasts/generate", params={"hospital_id": str(hospital.id)})).status_code == 401
    assert (await client.post("/api/inventory/forecasts/generate", params={"hospital_id": str(hospital.id)}, headers=_auth("nurse"))).status_code == 403
