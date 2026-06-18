"""Inventory portal (Phase 1) tests — item master, stores, stock visibility.

Covers item create/duplicate/list with stock roll-up, store create, batch
listing in FEFO order, the dashboard KPI summary, the grouped at-risk
alerts (low / out / near-expiry / expired), and role gating on mutations.
Staff JWTs are minted directly; a real ``inventory_manager`` user backs the
writes so any future ``users.id`` FKs stay valid.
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
    token = jwt.encode(
        {"sub": str(user_id or uuid.uuid4()), "role": role},
        settings.JWT_SECRET,
        algorithm=settings.JWT_ALGORITHM,
    )
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture
async def inv_user(db: AsyncSession):
    """A real inventory_manager User for authenticated mutations."""
    from app.models.user import User, UserRole

    u = User(
        mobile=None,
        email=f"inv-{uuid.uuid4().hex[:6]}@e.com",
        role=UserRole.inventory_manager,
        is_active=True,
    )
    db.add(u)
    await db.flush()
    return u.id


@pytest.fixture
async def store(db: AsyncSession, hospital):
    from app.models.inventory_portal import Store, StoreType

    s = Store(
        hospital_id=hospital.id,
        code="CENTRAL",
        name_en="Central Store",
        name_hi="केंद्रीय भंडार",
        store_type=StoreType.central,
    )
    db.add(s)
    await db.flush()
    return s


def _item_body(**over) -> dict:
    body = {
        "item_code": f"RH-{uuid.uuid4().hex[:6].upper()}",
        "name_en": "Nitrile Gloves (L)",
        "name_hi": "नाइट्राइल दस्ताने",
        "category": "consumable",
        "uom": "box",
        "pack_size": 100,
        "gst_rate": 12,
        "reorder_point": 10,
        "default_cost_paise": 50000,
    }
    body.update(over)
    return body


# ── Item master ───────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_create_item_and_duplicate(client: httpx.AsyncClient, inv_user):
    body = _item_body()
    resp = await client.post("/api/inventory/items", json=body, headers=_auth("inventory_manager", inv_user))
    assert resp.status_code == 201, resp.text
    item = resp.json()
    assert item["item_code"] == body["item_code"]
    assert item["stock_status"] == "out"  # no batches yet
    assert item["total_on_hand"] == 0

    # Duplicate item_code → 400.
    dup = await client.post("/api/inventory/items", json=body, headers=_auth("inventory_manager", inv_user))
    assert dup.status_code == 400


@pytest.mark.asyncio
async def test_create_item_requires_inventory_role(client: httpx.AsyncClient):
    # No token → 401.
    anon = await client.post("/api/inventory/items", json=_item_body())
    assert anon.status_code == 401
    # Wrong role → 403.
    forbidden = await client.post(
        "/api/inventory/items", json=_item_body(), headers=_auth("nurse")
    )
    assert forbidden.status_code == 403


@pytest.mark.asyncio
async def test_list_items_with_stock_rollup(
    client: httpx.AsyncClient, db: AsyncSession, inv_user, store
):
    from app.models.inventory_portal import SupplyBatch

    created = (
        await client.post(
            "/api/inventory/items",
            json=_item_body(reorder_point=10),
            headers=_auth("inventory_manager", inv_user),
        )
    ).json()
    item_id = uuid.UUID(created["id"])

    # 8 on-hand against a reorder point of 10 → "low".
    db.add(
        SupplyBatch(
            item_id=item_id,
            store_id=store.id,
            batch_number="B1",
            expiry_date=date.today() + timedelta(days=200),
            quantity_available=8,
            cost_price_paise=50000,
        )
    )
    await db.flush()

    rows = (await client.get("/api/inventory/items")).json()
    row = next(r for r in rows if r["id"] == str(item_id))
    assert row["total_on_hand"] == 8
    assert row["stock_status"] == "low"
    assert row["stock_value_paise"] == 8 * 50000

    # stock_status filter narrows correctly.
    low = (await client.get("/api/inventory/items", params={"stock_status": "low"})).json()
    assert any(r["id"] == str(item_id) for r in low)
    ok = (await client.get("/api/inventory/items", params={"stock_status": "ok"})).json()
    assert all(r["id"] != str(item_id) for r in ok)


# ── Stores ────────────────────────────────────────────────────────────────────


@pytest.mark.asyncio
async def test_create_and_list_stores(client: httpx.AsyncClient, hospital, inv_user):
    body = {
        "hospital_id": str(hospital.id),
        "code": "WARD-3",
        "name_en": "Ward 3 Sub-store",
        "store_type": "ward",
    }
    resp = await client.post("/api/inventory/stores", json=body, headers=_auth("admin", inv_user))
    assert resp.status_code == 201, resp.text

    listed = (await client.get("/api/inventory/stores", params={"hospital_id": str(hospital.id)})).json()
    assert any(s["code"] == "WARD-3" for s in listed)


# ── Stock / batches / dashboard ───────────────────────────────────────────────


@pytest.mark.asyncio
async def test_batches_fefo_and_dashboard_alerts(
    client: httpx.AsyncClient, db: AsyncSession, inv_user, store
):
    from app.models.inventory_portal import SupplyBatch

    item = (
        await client.post(
            "/api/inventory/items",
            json=_item_body(reorder_point=5),
            headers=_auth("inventory_manager", inv_user),
        )
    ).json()
    item_id = uuid.UUID(item["id"])

    today = date.today()
    # Three batches: expired, near-expiry (within 90d), and healthy.
    db.add_all(
        [
            SupplyBatch(item_id=item_id, store_id=store.id, batch_number="EXP",
                        expiry_date=today - timedelta(days=5), quantity_available=4,
                        cost_price_paise=50000),
            SupplyBatch(item_id=item_id, store_id=store.id, batch_number="NEAR",
                        expiry_date=today + timedelta(days=20), quantity_available=10,
                        cost_price_paise=50000),
            SupplyBatch(item_id=item_id, store_id=store.id, batch_number="FAR",
                        expiry_date=today + timedelta(days=300), quantity_available=20,
                        cost_price_paise=50000),
        ]
    )
    await db.flush()

    # Batches list is FEFO-ordered (earliest expiry first).
    batches = (await client.get("/api/inventory/batches", params={"item_id": str(item_id)})).json()
    assert [b["batch_number"] for b in batches] == ["EXP", "NEAR", "FAR"]
    assert batches[0]["days_to_expiry"] < 0

    # near_expiry filter excludes expired + far batches.
    near = (await client.get("/api/inventory/batches", params={"near_expiry": True})).json()
    assert {b["batch_number"] for b in near} == {"NEAR"}

    # Summary: active on-hand = 4+10+20 = 34 (> reorder 5 → not low/out).
    summary = (await client.get("/api/inventory/summary")).json()
    assert summary["total_items"] == 1
    assert summary["near_expiry_count"] == 1
    assert summary["expired_count"] == 1
    assert summary["low_stock_count"] == 0
    assert summary["out_of_stock_count"] == 0
    assert summary["total_stock_value_paise"] == 34 * 50000

    # Alerts group the expiry rows correctly.
    alerts = (await client.get("/api/inventory/alerts")).json()
    assert {a["batch_number"] for a in alerts["near_expiry"]} == {"NEAR"}
    assert {a["batch_number"] for a in alerts["expired"]} == {"EXP"}


@pytest.mark.asyncio
async def test_out_of_stock_alert(client: httpx.AsyncClient, inv_user):
    # An active item with no batches is out-of-stock.
    item = (
        await client.post(
            "/api/inventory/items",
            json=_item_body(reorder_point=5),
            headers=_auth("inventory_manager", inv_user),
        )
    ).json()
    alerts = (await client.get("/api/inventory/alerts")).json()
    assert any(a["item_id"] == item["id"] for a in alerts["out_of_stock"])
