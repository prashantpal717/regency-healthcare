from __future__ import annotations

import pytest
import httpx


async def test_live(client: httpx.AsyncClient) -> None:
    r = await client.get("/live")
    assert r.status_code == 200
    assert r.json()["status"] == "ok"


async def test_health_returns_json(client: httpx.AsyncClient) -> None:
    r = await client.get("/health")
    assert r.status_code == 200
    body = r.json()
    assert "status" in body
    assert "db" in body
    assert "redis" in body
    assert "ai_mode" in body
    assert body["ai_mode"] in ("demo", "live")


async def test_openapi_schema(client: httpx.AsyncClient) -> None:
    r = await client.get("/api/openapi.json")
    assert r.status_code == 200
    schema = r.json()
    assert schema["info"]["title"] == "Regency Healthcare API"
    # Verify key route groups are present
    paths = schema["paths"]
    assert any("/api/auth" in p for p in paths)
    assert any("/api/doctors" in p for p in paths)
    assert any("/api/aria" in p for p in paths)
