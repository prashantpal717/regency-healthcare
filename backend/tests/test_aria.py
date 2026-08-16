from __future__ import annotations

from datetime import date, time
from uuid import UUID

import pytest
import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.consent import Consent
from app.models.doctor_availability import AvailabilityMode
from app.models.opd_session import OpdSession, OpdSessionStatus
from app.models.slot import Slot


# ── Chat ─────────────────────────────────────────────────────────────────────
#
# `POST /api/aria/chat` used to be the legacy SSE streamer. It is now the
# LangGraph endpoint: it takes a single `message` string (not a `messages`
# array) and returns an `AriaChatResponse` JSON body, while the old streaming
# contract moved to `POST /api/aria/chat-stream`. These tests were left on the
# old request shape and so 422'd against the new schema; they now cover both
# endpoints — the production path that the web widget and the WhatsApp adapter
# actually call, and the legacy streamer that is still routed.


async def test_aria_chat_returns_structured_turn(client: httpx.AsyncClient) -> None:
    r = await client.post(
        "/api/aria/chat",
        json={
            "message": "I have a headache",
            "language": "en",
            "session_id": "test-session-1",
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["response"]
    assert body["language"] == "en"
    # `intent` drives routing in every caller (the WhatsApp adapter branches on
    # it), so it must always come back populated.
    assert body["intent"]
    assert body["session_id"] == "test-session-1"


async def test_aria_chat_rejects_legacy_messages_array(client: httpx.AsyncClient) -> None:
    """The old `messages: [...]` shape must 422 rather than be silently accepted.

    Regression guard for the drift that broke these tests: a caller still on the
    pre-split contract should fail loudly at the schema, not get a 200 with an
    empty turn.
    """
    r = await client.post(
        "/api/aria/chat",
        json={
            "messages": [{"role": "user", "content": "I have a headache"}],
            "language": "en",
            "session_id": "test-session-1b",
        },
    )
    assert r.status_code == 422


async def test_aria_chat_stream_legacy_endpoint(client: httpx.AsyncClient) -> None:
    """The deprecated SSE streamer still serves the old AriaWidget contract."""
    r = await client.post(
        "/api/aria/chat-stream",
        json={
            "messages": [{"role": "user", "content": "I have a headache"}],
            "language": "en",
            "session_id": "test-session-1c",
        },
    )
    assert r.status_code == 200
    assert "text/event-stream" in r.headers.get("content-type", "")
    assert len(r.text) > 0


async def test_aria_emergency_triggers_alert(client: httpx.AsyncClient) -> None:
    """A recognised emergency must route to the emergency node and hand off.

    Uses wording the offline classifier actually matches. The previous version
    of this test sent "severe chest pain" and asserted only that the reply
    *mentioned* an emergency number — which passed incidentally, because BM25
    retrieves the emergency knowledge-base chunk for that query even when the
    emergency node never fires. Asserting `intent` and `requires_handoff` is
    what makes this a test of escalation rather than of phrasing.
    """
    r = await client.post(
        "/api/aria/chat",
        json={
            "message": "I need an ambulance, this is an emergency",
            "language": "en",
            "session_id": "test-session-2",
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["intent"] == "emergency"
    # An emergency turn must always ask for a human — this is the clinical
    # escalation contract, not a formatting detail.
    assert body["requires_handoff"] is True
    assert (
        "9228052805" in body["response"]
        or "emergency" in body["response"].lower()
    )


async def test_aria_chest_pain_escalates(client: httpx.AsyncClient) -> None:
    """A textbook cardiac presentation must escalate, not fall through to RAG.

    This was an xfail: `_keyword_intent_fallback` had no cardiac or respiratory
    vocabulary, so "chest pain" classified as `regency_info` and never handed
    off. It looked fine from the outside only because BM25 happens to retrieve
    the emergency knowledge-base chunk for that query.
    """
    r = await client.post(
        "/api/aria/chat",
        json={
            "message": "I have severe chest pain and can't breathe",
            "language": "en",
            "session_id": "test-session-2b",
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["intent"] == "emergency"
    assert body["requires_handoff"] is True


@pytest.mark.parametrize(
    "message",
    [
        pytest.param("मुझे सीने में दर्द है", id="devanagari-chest-pain"),
        pytest.param("साँस नहीं आ रही है", id="devanagari-cannot-breathe"),
        pytest.param("बेहोश हो गए हैं", id="devanagari-unconscious"),
        pytest.param("seene me dard ho raha hai", id="hinglish-chest-pain"),
        pytest.param("saans nahi aa rahi", id="hinglish-cannot-breathe"),
        pytest.param("behosh ho gaye hain", id="hinglish-unconscious"),
    ],
)
async def test_aria_emergency_escalates_in_hindi_and_hinglish(
    client: httpx.AsyncClient, message: str
) -> None:
    """Hindi and romanised-Hinglish emergencies escalate like English ones.

    Patients in the Kanpur/Lucknow/Gorakhpur catchment type all three forms
    interchangeably; the classifier was English-only, so two of the three
    silently fell through to the RAG path.
    """
    r = await client.post(
        "/api/aria/chat",
        json={"message": message, "language": "hi", "session_id": "test-session-em"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["intent"] == "emergency"
    assert body["requires_handoff"] is True


@pytest.mark.parametrize(
    "message",
    [
        pytest.param("I want to book an appointment", id="booking"),
        pytest.param("cancel my appointment please", id="cancel"),
        pytest.param("what are the OPD timings", id="opd-timings"),
        pytest.param("I have a headache", id="minor-symptom"),
        pytest.param("show me my lab report", id="lab-report"),
        pytest.param("what is my outstanding bill", id="billing"),
        # Regression: "112" used to be substring-matched, so any phone number
        # containing those digits escalated. 9112…/8112…/7112… are ordinary
        # Indian mobile prefixes and patients type their number into the
        # booking flow constantly, so this misfired often enough to devalue
        # the signal.
        pytest.param("my number is 9112345678", id="phone-containing-112"),
        pytest.param("call me on 9811234567", id="phone-containing-1123"),
    ],
)
async def test_aria_ordinary_requests_do_not_escalate(
    client: httpx.AsyncClient, message: str
) -> None:
    """The emergency branch runs first, so over-matching would hijack everything.

    Guards the cost of biasing that list toward over-triggering: routine
    booking, billing and info turns must still reach their own intents.
    """
    r = await client.post(
        "/api/aria/chat",
        json={"message": message, "language": "en", "session_id": "test-session-ne"},
    )
    assert r.status_code == 200
    assert r.json()["intent"] != "emergency"


@pytest.mark.parametrize(
    "message",
    [
        pytest.param("please call 112 immediately", id="national-emergency-number"),
        pytest.param("ambulance number 1800 123 1337", id="regency-ambulance-number"),
    ],
)
async def test_aria_emergency_numbers_still_escalate(
    client: httpx.AsyncClient, message: str
) -> None:
    """Tightening the digit match must not stop the real numbers escalating."""
    r = await client.post(
        "/api/aria/chat",
        json={"message": message, "language": "en", "session_id": "test-session-num"},
    )
    assert r.status_code == 200
    assert r.json()["intent"] == "emergency"


async def test_aria_hindi_emergency(client: httpx.AsyncClient) -> None:
    # Escalation itself is covered by
    # `test_aria_emergency_escalates_in_hindi_and_hinglish`; this one pins the
    # separate property that an emergency turn is answered *in Hindi*, so the
    # patient can act on it.
    r = await client.post(
        "/api/aria/chat",
        json={
            "message": "मुझे सीने में दर्द है",
            "language": "hi",
            "session_id": "test-session-3",
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["response"]
    assert body["language"] == "hi"
    assert body["intent"] == "emergency"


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


# ── Booking facade — OPD (token) vs Teleconsult (slot) ────────────────────
#
# Phase 1 fix: `book_via_aria` used to always book through the slot
# mechanism regardless of `appt_type`, bypassing the real OPD token/session
# queue (`opd_booking_service`) that WhatsApp and front-desk use. These
# tests cover the corrected branch plus the new Consent audit row.


@pytest.fixture
async def opd_session(db: AsyncSession, doctor):
    session = OpdSession(
        doctor_id=doctor.id, session_date=date.today(),
        start_time=time(9, 0), end_time=time(13, 0),
        max_capacity=1, tokens_issued=0, tokens_completed=0,
        status=OpdSessionStatus.SCHEDULED,
    )
    db.add(session)
    await db.commit()
    await db.refresh(session)
    return session


@pytest.fixture
async def teleconsult_slot(db: AsyncSession, doctor):
    slot = Slot(
        doctor_id=doctor.id, date=date.today(),
        start_time=time(15, 0), end_time=time(15, 15),
        is_booked=False, mode=AvailabilityMode.TELECONSULT,
    )
    db.add(slot)
    await db.commit()
    await db.refresh(slot)
    return slot


async def test_aria_booking_confirm_opd_issues_token_and_records_consent(
    client: httpx.AsyncClient,
    db: AsyncSession,
    doctor,
    opd_session,
) -> None:
    r = await client.post(
        "/api/aria/booking/confirm",
        json={
            "doctor_id": str(doctor.id),
            "session_id": str(opd_session.id),
            "appt_type": "opd",
            "chief_complaint": "fever",
            "patient_name": "Aria Test Patient",
            "patient_phone": "9812345670",
            "language": "en",
            "consent_given": True,
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["success"] is True
    assert body["token_number"] == 1
    assert body["estimated_visit_time"] is not None
    assert "token" in body["message"].lower()

    await db.refresh(opd_session)
    assert opd_session.tokens_issued == 1

    consent_rows = (
        await db.execute(select(Consent).where(Consent.purpose == "aria_booking"))
    ).scalars().all()
    assert len(consent_rows) == 1
    assert consent_rows[0].version
    assert consent_rows[0].is_active is True


async def test_aria_booking_confirm_opd_session_full_returns_friendly_message(
    client: httpx.AsyncClient,
    db: AsyncSession,
    doctor,
    opd_session,
) -> None:
    # opd_session.max_capacity == 1 — one real booking fills it. Capacity is
    # now derived from active appointments, not a mutated counter, so the
    # session must actually be filled to exercise the "full" branch.
    first = await client.post(
        "/api/aria/booking/confirm",
        json={
            "doctor_id": str(doctor.id),
            "session_id": str(opd_session.id),
            "appt_type": "opd",
            "chief_complaint": "fever",
            "patient_name": "Filler Patient",
            "patient_phone": "9812345699",
            "language": "en",
            "consent_given": True,
        },
    )
    assert first.status_code == 200
    assert first.json()["success"] is True

    r = await client.post(
        "/api/aria/booking/confirm",
        json={
            "doctor_id": str(doctor.id),
            "session_id": str(opd_session.id),
            "appt_type": "opd",
            "chief_complaint": "fever",
            "patient_name": "Aria Test Patient",
            "patient_phone": "9812345671",
            "language": "en",
            "consent_given": True,
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["success"] is False
    assert body["message"]


async def test_aria_booking_confirm_teleconsult_still_uses_slot_path(
    client: httpx.AsyncClient,
    db: AsyncSession,
    doctor,
    teleconsult_slot,
) -> None:
    r = await client.post(
        "/api/aria/booking/confirm",
        json={
            "doctor_id": str(doctor.id),
            "slot_id": str(teleconsult_slot.id),
            "appt_type": "teleconsult",
            "chief_complaint": "follow-up",
            "patient_name": "Aria Test Patient",
            "patient_phone": "9812345672",
            "language": "en",
            "consent_given": True,
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["success"] is True
    assert body["token_number"] is None

    await db.refresh(teleconsult_slot)
    assert teleconsult_slot.is_booked is True


async def test_aria_booking_confirm_rejects_mismatched_mode_and_target(
    client: httpx.AsyncClient,
    doctor,
    opd_session,
) -> None:
    # appt_type="opd" with slot_id (not session_id) must 422 instead of
    # silently falling through to the wrong booking mechanism.
    r = await client.post(
        "/api/aria/booking/confirm",
        json={
            "doctor_id": str(doctor.id),
            "slot_id": str(opd_session.id),
            "appt_type": "opd",
            "chief_complaint": "fever",
            "patient_name": "Aria Test Patient",
            "patient_phone": "9812345673",
            "language": "en",
            "consent_given": True,
        },
    )
    assert r.status_code == 422
    assert len(r.text) > 0


# ── Manage booking — lookup / cancel / reschedule (Phase 2) ───────────────


async def test_aria_booking_confirm_persists_reference_for_later_lookup(
    client: httpx.AsyncClient,
    db: AsyncSession,
    doctor,
    teleconsult_slot,
) -> None:
    r = await client.post(
        "/api/aria/booking/confirm",
        json={
            "doctor_id": str(doctor.id),
            "slot_id": str(teleconsult_slot.id),
            "appt_type": "teleconsult",
            "chief_complaint": "checkup",
            "patient_name": "Reference Test Patient",
            "patient_phone": "9812345674",
            "language": "en",
            "consent_given": True,
        },
    )
    assert r.status_code == 200
    body = r.json()
    reference = body["booking_reference"]
    assert reference

    from app.models.appointment import Appointment

    appt = (
        await db.execute(select(Appointment).where(Appointment.id == UUID(body["appointment_id"])))
    ).scalar_one()
    assert reference in (appt.notes or "")


async def test_aria_booking_lookup_finds_active_appointment_by_phone(
    client: httpx.AsyncClient,
    doctor,
    teleconsult_slot,
) -> None:
    confirm = await client.post(
        "/api/aria/booking/confirm",
        json={
            "doctor_id": str(doctor.id),
            "slot_id": str(teleconsult_slot.id),
            "appt_type": "teleconsult",
            "chief_complaint": "checkup",
            "patient_name": "Lookup Test Patient",
            "patient_phone": "9812345675",
            "language": "en",
            "consent_given": True,
        },
    )
    assert confirm.status_code == 200

    r = await client.post(
        "/api/aria/booking/lookup",
        json={"phone": "9812345675", "language": "en"},
    )
    assert r.status_code == 200
    appts = r.json()["appointments"]
    assert len(appts) == 1
    assert appts[0]["doctor_name"] == doctor.full_name
    assert appts[0]["appt_type"] == "teleconsult"
    assert appts[0]["booking_reference"]


async def test_aria_booking_lookup_returns_empty_for_unknown_phone(
    client: httpx.AsyncClient,
) -> None:
    r = await client.post(
        "/api/aria/booking/lookup",
        json={"phone": "9800000000", "language": "en"},
    )
    assert r.status_code == 200
    assert r.json()["appointments"] == []


async def test_aria_booking_cancel_happy_path(
    client: httpx.AsyncClient,
    db: AsyncSession,
    doctor,
    teleconsult_slot,
) -> None:
    confirm = await client.post(
        "/api/aria/booking/confirm",
        json={
            "doctor_id": str(doctor.id),
            "slot_id": str(teleconsult_slot.id),
            "appt_type": "teleconsult",
            "chief_complaint": "checkup",
            "patient_name": "Cancel Test Patient",
            "patient_phone": "9812345676",
            "language": "en",
            "consent_given": True,
        },
    )
    appt_id = confirm.json()["appointment_id"]

    r = await client.post(
        "/api/aria/booking/cancel",
        json={"appointment_id": appt_id, "reason": "changed my mind", "language": "en"},
    )
    assert r.status_code == 200
    assert r.json()["success"] is True

    from app.models.appointment import Appointment

    await db.refresh(teleconsult_slot)
    appt = (await db.execute(select(Appointment).where(Appointment.id == UUID(appt_id)))).scalar_one()
    assert appt.status.value == "cancelled"
    assert teleconsult_slot.is_booked is False


async def test_aria_booking_cancel_already_cancelled_returns_friendly_message(
    client: httpx.AsyncClient,
    doctor,
    teleconsult_slot,
) -> None:
    confirm = await client.post(
        "/api/aria/booking/confirm",
        json={
            "doctor_id": str(doctor.id),
            "slot_id": str(teleconsult_slot.id),
            "appt_type": "teleconsult",
            "chief_complaint": "checkup",
            "patient_name": "Double Cancel Patient",
            "patient_phone": "9812345677",
            "language": "en",
            "consent_given": True,
        },
    )
    appt_id = confirm.json()["appointment_id"]
    await client.post("/api/aria/booking/cancel", json={"appointment_id": appt_id, "language": "en"})

    r = await client.post("/api/aria/booking/cancel", json={"appointment_id": appt_id, "language": "en"})
    assert r.status_code == 200
    assert r.json()["success"] is False


async def test_aria_booking_reschedule_teleconsult_frees_old_slot_books_new(
    client: httpx.AsyncClient,
    db: AsyncSession,
    doctor,
    teleconsult_slot,
) -> None:
    new_slot = Slot(
        doctor_id=doctor.id, date=date.today(),
        start_time=time(16, 0), end_time=time(16, 15),
        is_booked=False, mode=AvailabilityMode.TELECONSULT,
    )
    db.add(new_slot)
    await db.commit()
    await db.refresh(new_slot)

    confirm = await client.post(
        "/api/aria/booking/confirm",
        json={
            "doctor_id": str(doctor.id),
            "slot_id": str(teleconsult_slot.id),
            "appt_type": "teleconsult",
            "chief_complaint": "checkup",
            "patient_name": "Reschedule Test Patient",
            "patient_phone": "9812345678",
            "language": "en",
            "consent_given": True,
        },
    )
    old_appt_id = confirm.json()["appointment_id"]

    r = await client.post(
        "/api/aria/booking/reschedule",
        json={"appointment_id": old_appt_id, "slot_id": str(new_slot.id), "language": "en"},
    )
    assert r.status_code == 200
    body = r.json()
    assert body["success"] is True
    new_appt_id = body["appointment_id"]
    assert new_appt_id != old_appt_id

    from app.models.appointment import Appointment

    await db.refresh(teleconsult_slot)
    await db.refresh(new_slot)
    old_appt = (
        await db.execute(select(Appointment).where(Appointment.id == UUID(old_appt_id)))
    ).scalar_one()
    assert old_appt.status.value == "cancelled"
    assert teleconsult_slot.is_booked is False
    assert new_slot.is_booked is True


async def test_aria_booking_confirm_chat_channel_still_unverified_by_default(
    client: httpx.AsyncClient,
    doctor,
    teleconsult_slot,
) -> None:
    """Regression guard: the public-web chat booking path must keep working
    with zero OTP friction, exactly as Phase 1/2 shipped."""
    r = await client.post(
        "/api/aria/booking/confirm",
        json={
            "doctor_id": str(doctor.id),
            "slot_id": str(teleconsult_slot.id),
            "appt_type": "teleconsult",
            "chief_complaint": "checkup",
            "patient_name": "Chat Patient No OTP",
            "patient_phone": "9800044444",
            "language": "en",
            "consent_given": True,
        },
    )
    assert r.status_code == 200
    assert r.json()["success"] is True
