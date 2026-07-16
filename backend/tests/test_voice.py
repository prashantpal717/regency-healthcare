"""Integration tests for the Aria-Voice Command Centre API.

Covers the two endpoint families: internal call-ingest (shared-secret auth,
idempotent, DPDP masking) and the role-gated dashboard reads (history,
drill-down, analytics overview, agent health).
"""

from __future__ import annotations

import uuid

import pytest
from jose import jwt

from app.config import settings
from app.dependencies import settings as dep_settings


_INGEST_SECRET = "test_ingest_secret_value"


@pytest.fixture(autouse=True)
def _voice_ingest_secret(monkeypatch: pytest.MonkeyPatch) -> None:
    """Configure the shared ingest secret on the singleton settings object."""
    monkeypatch.setattr(dep_settings, "VOICE_INGEST_SECRET", _INGEST_SECRET, raising=False)


def _ing() -> dict[str, str]:
    return {"X-Voice-Ingest-Secret": _INGEST_SECRET}


def _token(role: str = "command_centre") -> str:
    return jwt.encode(
        {"sub": str(uuid.uuid4()), "role": role},
        settings.JWT_SECRET,
        algorithm=settings.JWT_ALGORITHM,
    )


def _cc() -> dict[str, str]:
    return {"Authorization": f"Bearer {_token('command_centre')}"}


async def test_ingest_requires_secret(client) -> None:
    # Missing/blank secret header → 401 (secret IS configured server-side).
    r = await client.post("/api/voice/calls/start", json={"call_sid": "x1"})
    assert r.status_code == 401
    r = await client.post(
        "/api/voice/calls/start",
        json={"call_sid": "x1"},
        headers={"X-Voice-Ingest-Secret": "wrong"},
    )
    assert r.status_code == 401


async def test_ingest_fails_closed_when_unconfigured(client, monkeypatch) -> None:
    monkeypatch.setattr(dep_settings, "VOICE_INGEST_SECRET", "", raising=False)
    r = await client.post(
        "/api/voice/calls/start", json={"call_sid": "x2"}, headers=_ing()
    )
    assert r.status_code == 503


async def test_call_lifecycle_history_and_masking(client) -> None:
    sid = "SID_" + uuid.uuid4().hex[:10]

    # start (with raw number + consent) → masked + hashed server-side
    r = await client.post(
        "/api/voice/calls/start",
        headers=_ing(),
        json={
            "call_sid": sid,
            "caller_number": "+919812345610",
            "language": "hi",
            "consent_captured": True,
        },
    )
    assert r.status_code == 200

    # idempotent re-start returns same row, no duplicate
    r2 = await client.post("/api/voice/calls/start", headers=_ing(), json={"call_sid": sid})
    assert r2.status_code == 200 and r2.json()["id"] == r.json()["id"]

    # two transcript turns
    assert (
        await client.post(
            f"/api/voice/calls/{sid}/turn",
            headers=_ing(),
            json={"role": "caller", "text": "कानपुर में cardiologist", "grounding_source": "doctor_search"},
        )
    ).status_code == 200
    assert (
        await client.post(
            f"/api/voice/calls/{sid}/turn",
            headers=_ing(),
            json={"role": "agent", "text": "जी", "llm_ttft_ms": 3900},
        )
    ).status_code == 200

    # end
    assert (
        await client.post(
            f"/api/voice/calls/{sid}/end",
            headers=_ing(),
            json={"status": "completed", "duration_seconds": 42},
        )
    ).status_code == 200

    # history (command_centre): masked caller, never raw
    lst = (await client.get("/api/voice/calls", headers=_cc())).json()
    row = next(c for c in lst["items"] if c["call_sid"] == sid)
    assert row["caller_msisdn_masked"] == "+919XXXXXXX10"
    assert "9812345610" not in (row["caller_msisdn_masked"] or "")
    assert row["status"] == "completed" and row["outcome"] == "resolved"

    # drill-down: transcript + pending analytics + consent captured
    det = (await client.get(f"/api/voice/calls/{row['id']}", headers=_cc())).json()
    assert len(det["turns"]) == 2
    assert det["analytics"]["processing_status"] == "pending"
    assert det["consent_captured"] is True
    assert det["consent_policy_version"] == settings.VOICE_CONSENT_POLICY_VERSION


async def test_unknown_call_sid_is_404(client) -> None:
    r = await client.post(
        "/api/voice/calls/NOPE/turn",
        headers=_ing(),
        json={"role": "caller", "text": "hi"},
    )
    assert r.status_code == 404


async def test_overview_and_health(client) -> None:
    sid = "SID_" + uuid.uuid4().hex[:10]
    await client.post(
        "/api/voice/calls/start", headers=_ing(), json={"call_sid": sid, "language": "hi"}
    )
    await client.post(
        f"/api/voice/calls/{sid}/end",
        headers=_ing(),
        json={"status": "completed", "duration_seconds": 30},
    )

    ov = (await client.get("/api/voice/analytics/overview", headers=_cc())).json()
    assert ov["kpis"]["total_calls"] >= 1
    assert len(ov["peak_hours"]) == 24
    assert any(s["label"] == "hi" for s in ov["language_distribution"])

    # no heartbeat yet → unknown; after a slow-LLM heartbeat → degraded + alert
    assert (await client.get("/api/voice/health", headers=_cc())).json()["status"] == "unknown"
    await client.post(
        "/api/voice/health/heartbeat",
        headers=_ing(),
        json={"sarvam_llm_ttft_ms": 3900, "exotel_webhook_ok": True, "active_calls": 0},
    )
    h = (await client.get("/api/voice/health", headers=_cc())).json()
    assert h["status"] == "degraded"
    assert any(a["metric"] == "sarvam_llm_ttft_ms" for a in h["alerts"])


async def test_dashboard_role_gating(client, auth_token) -> None:
    # no token → 401
    assert (await client.get("/api/voice/calls")).status_code == 401
    # patient token → 403 (wrong role)
    r = await client.get(
        "/api/voice/calls", headers={"Authorization": f"Bearer {auth_token}"}
    )
    assert r.status_code == 403


async def test_live_stream_requires_valid_token(client) -> None:
    # missing token query param → 422; bad token → 401
    assert (await client.get("/api/voice/live/stream")).status_code == 422
    assert (await client.get("/api/voice/live/stream", params={"token": "bad"})).status_code == 401


async def test_patient_lookup_registered_and_guest(client, patient_with_consent) -> None:
    # secret required
    r = await client.get("/api/voice/patient-lookup", params={"phone": "9999900001"})
    assert r.status_code == 401

    # registered patient (fixture: mobile 9999900001, "Test Patient") — matched
    # even when Exotel prefixes +91/0, first name + family roster only.
    r = await client.get(
        "/api/voice/patient-lookup", params={"phone": "+919999900001"}, headers=_ing()
    )
    assert r.status_code == 200
    data = r.json()
    assert data["registered"] is True
    assert data["first_name"] == "Test"
    assert [m["name"] for m in data["members"]] == ["Test Patient"]

    # unknown number → unregistered, no PII
    r = await client.get(
        "/api/voice/patient-lookup", params={"phone": "9111100000"}, headers=_ing()
    )
    assert r.status_code == 200
    assert r.json() == {"registered": False, "first_name": None, "members": []}


async def test_voice_opd_booking_auth_and_unknown_session(client) -> None:
    body = {
        "session_id": str(uuid.uuid4()),
        "patient_name": "Test Caller",
        "patient_phone": "9111100022",
    }
    # secret required
    assert (await client.post("/api/voice/booking/opd", json=body)).status_code == 401
    # unknown session → 404 (LookupError mapping)
    r = await client.post("/api/voice/booking/opd", json=body, headers=_ing())
    assert r.status_code == 404


async def test_voice_opd_booking_rejects_foreign_member_id(client, patient_with_consent) -> None:
    """Family-member booking guard: a patient_id that isn't on the caller's
    roster must 400 BEFORE any session lookup — the sidecar can never book
    onto a Patient the phone doesn't own (session_id here is bogus, so a 404
    would mean the guard ran too late)."""
    body = {
        "session_id": str(uuid.uuid4()),
        "patient_name": "Test Patient",
        "patient_phone": "9999900001",
        "patient_id": str(uuid.uuid4()),
    }
    r = await client.post("/api/voice/booking/opd", json=body, headers=_ing())
    assert r.status_code == 400


async def test_voice_appointments_list_and_cancel(client, patient_with_consent, doctor, db) -> None:
    import datetime as dt
    from app.models.appointment import Appointment, AppointmentStatus, AppointmentType

    patient, _user = patient_with_consent
    appt = Appointment(
        patient_id=patient.id, doctor_id=doctor.id, hospital_id=doctor.hospital_id,
        type=AppointmentType.teleconsult, status=AppointmentStatus.confirmed,
        appointment_date=dt.date.today() + dt.timedelta(days=2),
        appointment_time=dt.time(11, 0), chief_complaint="t",
    )
    db.add(appt)
    await db.commit()

    # list — matches +91-prefixed caller id, speech-ready fields only
    r = await client.get(
        "/api/voice/appointments", params={"phone": "+919999900001"}, headers=_ing()
    )
    assert r.status_code == 200
    items = r.json()["appointments"]
    assert any(a["doctor_name"] == "Dr. Test Doctor" and a["time"] == "11:00" for a in items)

    # cancel: wrong phone → 404 (no ownership probe), right phone → 200 then 404 on repeat... 
    aid = next(a["id"] for a in items if a["doctor_name"] == "Dr. Test Doctor")
    r = await client.post(f"/api/voice/appointments/{aid}/cancel",
                          json={"phone": "9000000000"}, headers=_ing())
    assert r.status_code == 404
    r = await client.post(f"/api/voice/appointments/{aid}/cancel",
                          json={"phone": "9999900001"}, headers=_ing())
    assert r.status_code == 200
    # gone from the upcoming list
    r = await client.get(
        "/api/voice/appointments", params={"phone": "9999900001"}, headers=_ing()
    )
    assert all(a["id"] != aid for a in r.json()["appointments"])
