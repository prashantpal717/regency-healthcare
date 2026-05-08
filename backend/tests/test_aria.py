from __future__ import annotations

import pytest
import httpx
from sqlalchemy.ext.asyncio import AsyncSession


async def test_aria_chat_streams_text(client: httpx.AsyncClient) -> None:
    r = await client.post(
        "/api/aria/chat",
        json={
            "messages": [{"role": "user", "content": "I have a headache"}],
            "language": "en",
            "session_id": "test-session-1",
        },
    )
    assert r.status_code == 200
    assert "text/event-stream" in r.headers.get("content-type", "")
    assert len(r.text) > 0


async def test_aria_emergency_triggers_alert(client: httpx.AsyncClient) -> None:
    r = await client.post(
        "/api/aria/chat",
        json={
            "messages": [{"role": "user", "content": "I have severe chest pain and can't breathe"}],
            "language": "en",
            "session_id": "test-session-2",
        },
    )
    assert r.status_code == 200
    body = r.text
    # Emergency response should mention emergency phone or emergency
    assert "9228052805" in body or "EMERGENCY" in body or "emergency" in body.lower()


async def test_aria_hindi_emergency(client: httpx.AsyncClient) -> None:
    r = await client.post(
        "/api/aria/chat",
        json={
            "messages": [{"role": "user", "content": "मुझे सीने में दर्द है"}],
            "language": "hi",
            "session_id": "test-session-3",
        },
    )
    assert r.status_code == 200
    assert len(r.text) > 0


async def test_triage_routes_to_specialty(
    client: httpx.AsyncClient,
    specialty,
) -> None:
    r = await client.post(
        "/api/aria/triage",
        json={"symptoms": "chest pain and palpitations", "language": "en"},
    )
    assert r.status_code == 200
    body = r.json()
    assert "severity" in body
    assert body["severity"] in ("emergency", "urgent", "routine")
    assert "recommended_specialty" in body
    assert "confidence" in body
    assert 0.0 <= body["confidence"] <= 1.0
    assert "emergency" in body
    assert isinstance(body["suggested_doctors"], list)


async def test_triage_hindi_symptoms(client: httpx.AsyncClient) -> None:
    r = await client.post(
        "/api/aria/triage",
        json={"symptoms": "सिरदर्द और चक्कर आना", "language": "hi"},
    )
    assert r.status_code == 200
    body = r.json()
    assert "recommended_specialty" in body


async def test_health_summary_streams(
    client: httpx.AsyncClient,
    auth_token: str,
    patient_with_consent,
) -> None:
    patient, _ = patient_with_consent
    r = await client.get(
        f"/api/patients/{patient.id}/ai-summary?language=en",
        headers={"Authorization": f"Bearer {auth_token}"},
    )
    assert r.status_code == 200
    assert len(r.text) > 0
