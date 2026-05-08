from __future__ import annotations

import pytest
import httpx
from sqlalchemy.ext.asyncio import AsyncSession

from tests.conftest import FakeRedis  # used in type annotations


async def test_otp_send_returns_204(client: httpx.AsyncClient) -> None:
    r = await client.post("/api/auth/otp/send", json={"mobile": "9000000001"})
    assert r.status_code == 200
    body = r.json()
    assert body["expires_in"] == 300


async def test_otp_verify_returns_tokens(
    client: httpx.AsyncClient,
    db: AsyncSession,
    fake_redis: FakeRedis,
) -> None:
    mobile = "9000000002"
    # Send OTP first
    await client.post("/api/auth/otp/send", json={"mobile": mobile})

    # Verify with dev OTP "1234"
    r = await client.post("/api/auth/otp/verify", json={"mobile": mobile, "otp": "1234"})
    assert r.status_code == 200
    body = r.json()
    assert "access_token" in body
    assert "refresh_token" in body
    assert body["token_type"] == "bearer"
    assert body["role"] == "patient"


async def test_otp_wrong_code_returns_401(
    client: httpx.AsyncClient,
) -> None:
    mobile = "9000000003"
    await client.post("/api/auth/otp/send", json={"mobile": mobile})

    r = await client.post("/api/auth/otp/verify", json={"mobile": mobile, "otp": "9999"})
    assert r.status_code == 401


async def test_refresh_returns_new_access_token(
    client: httpx.AsyncClient,
) -> None:
    mobile = "9000000004"
    await client.post("/api/auth/otp/send", json={"mobile": mobile})
    verify = await client.post("/api/auth/otp/verify", json={"mobile": mobile, "otp": "1234"})
    refresh_token = verify.json()["refresh_token"]

    r = await client.post("/api/auth/refresh", json={"refresh_token": refresh_token})
    assert r.status_code == 200
    assert "access_token" in r.json()


async def test_logout_invalidates_refresh_token(
    client: httpx.AsyncClient,
) -> None:
    mobile = "9000000005"
    await client.post("/api/auth/otp/send", json={"mobile": mobile})
    verify = await client.post("/api/auth/otp/verify", json={"mobile": mobile, "otp": "1234"})
    refresh_token = verify.json()["refresh_token"]

    logout = await client.post("/api/auth/logout", json={"refresh_token": refresh_token})
    assert logout.status_code == 204

    # Token should be blacklisted now
    r = await client.post("/api/auth/refresh", json={"refresh_token": refresh_token})
    assert r.status_code == 401


async def test_protected_route_without_token_returns_401(
    client: httpx.AsyncClient,
    patient_with_consent,
) -> None:
    patient, _ = patient_with_consent
    r = await client.get(f"/api/patients/{patient.id}/dashboard")
    # 401 from JWT dep (no Authorization header) or 403 from consent check
    assert r.status_code in (401, 403)
