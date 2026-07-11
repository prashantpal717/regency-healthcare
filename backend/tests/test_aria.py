from __future__ import annotations

from datetime import date, time
from uuid import UUID

import pytest
import httpx
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.aria import booking_agent
from app.aria import nodes as aria_nodes
from app.models.consent import Consent
from app.models.doctor_availability import AvailabilityMode
from app.models.opd_session import OpdSession, OpdSessionStatus
from app.models.slot import Slot
from app.schemas.aria import AriaBookingConverseRequest, AriaBookingConverseSlots
from app.services import aria_service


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


# ── Voice OTP identification (Phase 3) ─────────────────────────────────────
#
# `appt_source` distinguishes the chat/chip flow (Phase 1/2 — no OTP, must
# keep working exactly as before) from voice (Phase 3 — always OTP-verified
# via POST /api/appointments/identify before booking/confirm will accept it).


async def test_aria_booking_confirm_voice_rejected_without_phone_verification(
    client: httpx.AsyncClient,
    doctor,
    teleconsult_slot,
) -> None:
    r = await client.post(
        "/api/aria/booking/confirm",
        json={
            "doctor_id": str(doctor.id),
            "slot_id": str(teleconsult_slot.id),
            "appt_type": "teleconsult",
            "appt_source": "voice",
            "chief_complaint": "checkup",
            "patient_name": "Unverified Voice Patient",
            "patient_phone": "9800011111",
            "language": "en",
            "consent_given": True,
        },
    )
    assert r.status_code == 200
    assert r.json()["success"] is False


async def test_aria_booking_confirm_voice_succeeds_after_otp_verification(
    client: httpx.AsyncClient,
    doctor,
    teleconsult_slot,
) -> None:
    phone = "9800022222"
    send = await client.post("/api/auth/otp/send", json={"mobile": phone})
    assert send.status_code == 200

    identify = await client.post(
        "/api/appointments/identify", json={"phone": phone, "otp": "1234"},
    )
    assert identify.status_code == 200
    assert identify.json()["verified"] is True
    assert identify.json()["patients"] == []  # brand-new number, no roster yet

    r = await client.post(
        "/api/aria/booking/confirm",
        json={
            "doctor_id": str(doctor.id),
            "slot_id": str(teleconsult_slot.id),
            "appt_type": "teleconsult",
            "appt_source": "voice",
            "chief_complaint": "checkup",
            "patient_name": "Verified Voice Patient",
            "patient_phone": phone,
            "language": "en",
            "consent_given": True,
        },
    )
    assert r.status_code == 200
    body = r.json()
    assert body["success"] is True
    assert body["appointment_id"]


async def test_aria_booking_confirm_voice_can_pick_existing_roster_patient(
    client: httpx.AsyncClient,
    db: AsyncSession,
    doctor,
    teleconsult_slot,
) -> None:
    phone = "9800033333"
    await client.post("/api/auth/otp/send", json={"mobile": phone})
    await client.post("/api/appointments/identify", json={"phone": phone, "otp": "1234"})

    # First booking creates a patient under this (now-verified) phone.
    new_slot = Slot(
        doctor_id=doctor.id, date=date.today(),
        start_time=time(18, 0), end_time=time(18, 15),
        is_booked=False, mode=AvailabilityMode.TELECONSULT,
    )
    db.add(new_slot)
    await db.commit()
    await db.refresh(new_slot)

    first = await client.post(
        "/api/aria/booking/confirm",
        json={
            "doctor_id": str(doctor.id),
            "slot_id": str(new_slot.id),
            "appt_type": "teleconsult",
            "appt_source": "voice",
            "chief_complaint": "checkup",
            "patient_name": "Roster Patient",
            "patient_phone": phone,
            "language": "en",
            "consent_given": True,
        },
    )
    assert first.json()["success"] is True

    # Re-verify (a fresh call, mirroring a second call to Aria) and confirm
    # the roster now shows the patient just created.
    await client.post("/api/auth/otp/send", json={"mobile": phone})
    identify2 = await client.post(
        "/api/appointments/identify", json={"phone": phone, "otp": "1234"},
    )
    roster = identify2.json()["patients"]
    assert len(roster) == 1
    assert roster[0]["name"] == "Roster Patient"

    # Second booking picks that patient by id instead of typing a name again.
    second = await client.post(
        "/api/aria/booking/confirm",
        json={
            "doctor_id": str(doctor.id),
            "slot_id": str(teleconsult_slot.id),
            "appt_type": "teleconsult",
            "appt_source": "voice",
            "chief_complaint": "follow-up",
            "patient_id": roster[0]["id"],
            "patient_phone": phone,
            "language": "en",
            "consent_given": True,
        },
    )
    assert second.status_code == 200
    assert second.json()["success"] is True


async def test_aria_booking_confirm_chat_channel_still_unverified_by_default(
    client: httpx.AsyncClient,
    doctor,
    teleconsult_slot,
) -> None:
    """Regression guard: the default (`appt_source` omitted → "chat") path
    must keep working with zero OTP friction, exactly as Phase 1/2 shipped."""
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


async def test_booking_extract_otp_field_parses_four_digits(
    client: httpx.AsyncClient,
) -> None:
    r = await client.post(
        "/api/aria/booking/extract",
        json={"field": "otp", "text": "one two three four", "locale": "en"},
    )
    assert r.status_code == 200
    assert r.json()["value"] == "1234"


# ── Phase 5 — intelligent voice booking (LLM-driven `gathering` turn) ─────
#
# `resolve_time_preference` / `get_patient_booking_history` are pure DB
# queries — tested directly against `booking_agent`, matching the existing
# `test_opd_booking_service.py` convention of calling the service layer
# rather than going through HTTP for logic that doesn't need router
# plumbing. The `converse` orchestration tests force the offline-stub path
# (`monkeypatch` on `nodes._openai_client`) so they're deterministic and
# don't spend a real OpenAI call in CI — same discipline the plan asked
# for ("extract_booking_intent's offline-stub fallback path ... returns
# something sane rather than erroring").


async def test_resolve_time_preference_matches_earliest_in_window(
    db: AsyncSession, doctor,
) -> None:
    early = OpdSession(
        doctor_id=doctor.id, session_date=date.today(),
        start_time=time(9, 0), end_time=time(10, 0),
        max_capacity=5, tokens_issued=0, tokens_completed=0,
        status=OpdSessionStatus.SCHEDULED,
    )
    late = OpdSession(
        doctor_id=doctor.id, session_date=date.today(),
        start_time=time(11, 0), end_time=time(12, 0),
        max_capacity=5, tokens_issued=0, tokens_completed=0,
        status=OpdSessionStatus.SCHEDULED,
    )
    db.add_all([early, late])
    await db.commit()

    result = await booking_agent.resolve_time_preference(
        db, doctor_id=doctor.id, mode="opd",
        date_iso=date.today().isoformat(), start_time="09:00", end_time="10:00",
    )
    assert result["matched"] is not None
    assert result["matched"]["start_time"] == "09:00"
    assert result["alternatives"] == []


async def test_resolve_time_preference_returns_ranked_alternatives_when_out_of_window(
    db: AsyncSession, doctor,
) -> None:
    session = OpdSession(
        doctor_id=doctor.id, session_date=date.today(),
        start_time=time(14, 0), end_time=time(15, 0),
        max_capacity=5, tokens_issued=0, tokens_completed=0,
        status=OpdSessionStatus.SCHEDULED,
    )
    db.add(session)
    await db.commit()

    result = await booking_agent.resolve_time_preference(
        db, doctor_id=doctor.id, mode="opd",
        date_iso=date.today().isoformat(), start_time="09:00", end_time="10:00",
    )
    assert result["matched"] is None
    assert len(result["alternatives"]) == 1
    assert result["alternatives"][0]["start_time"] == "14:00"


async def test_resolve_time_preference_skips_full_opd_session(
    db: AsyncSession, doctor,
) -> None:
    from app.services import opd_booking_service

    full = OpdSession(
        doctor_id=doctor.id, session_date=date.today(),
        start_time=time(9, 0), end_time=time(10, 0),
        max_capacity=1, tokens_issued=0, tokens_completed=0,
        status=OpdSessionStatus.SCHEDULED,
    )
    open_session = OpdSession(
        doctor_id=doctor.id, session_date=date.today(),
        start_time=time(9, 30), end_time=time(10, 30),
        max_capacity=1, tokens_issued=0, tokens_completed=0,
        status=OpdSessionStatus.SCHEDULED,
    )
    db.add_all([full, open_session])
    await db.commit()
    await db.refresh(full)
    # Capacity is now derived from active appointments, not a mutated
    # counter — book a real token so ``full`` is genuinely full.
    await opd_booking_service.book_opd_token(
        db, full.id, patient_name="Filler", patient_phone="9000000021",
    )

    result = await booking_agent.resolve_time_preference(
        db, doctor_id=doctor.id, mode="opd",
        date_iso=date.today().isoformat(), start_time=None, end_time=None,
    )
    assert result["matched"] is not None
    assert result["matched"]["start_time"] == "09:30"


async def test_resolve_time_preference_teleconsult_matches_slot_in_window(
    db: AsyncSession, doctor,
) -> None:
    slot = Slot(
        doctor_id=doctor.id, date=date.today(),
        start_time=time(16, 0), end_time=time(16, 15),
        is_booked=False, mode=AvailabilityMode.TELECONSULT,
    )
    db.add(slot)
    await db.commit()

    result = await booking_agent.resolve_time_preference(
        db, doctor_id=doctor.id, mode="teleconsult",
        date_iso=date.today().isoformat(), start_time="15:00", end_time="17:00",
    )
    assert result["matched"] is not None
    assert result["matched"]["start_time"] == "16:00"


async def test_get_patient_booking_history_returns_last_doctor(
    db: AsyncSession, doctor, opd_session, patient_with_consent,
) -> None:
    from app.services import opd_booking_service

    patient, _user = patient_with_consent
    await opd_booking_service.book_opd_token(
        db, opd_session.id, patient_id=patient.id, chief_complaint="checkup",
    )

    history = await booking_agent.get_patient_booking_history(db, patient.id)
    assert history is not None
    assert history["last_doctor_id"] == doctor.id
    assert history["last_doctor_name"] == doctor.full_name
    assert history["has_upcoming_appointment"] is True


async def test_get_patient_booking_history_none_for_new_patient(
    db: AsyncSession, patient_with_consent,
) -> None:
    patient, _user = patient_with_consent
    history = await booking_agent.get_patient_booking_history(db, patient.id)
    assert history is None


async def test_extract_booking_intent_offline_fallback_returns_sane_dict(
    db: AsyncSession, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """No API key configured → deterministic single-field extractors run
    instead of erroring (same offline-stub discipline as `aria/nodes.py`)."""
    monkeypatch.setattr(aria_nodes, "_openai_client", lambda: None)
    result = await booking_agent.extract_booking_intent(
        "I want a video consultation tomorrow", "en", {}, db,
    )
    assert result["mode"] == "teleconsult"
    assert result["reply_text"]


async def test_converse_offline_asks_for_mode_first(
    db: AsyncSession, monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(aria_nodes, "_openai_client", lambda: None)
    body = AriaBookingConverseRequest(text="cardiology", locale="en", state=AriaBookingConverseSlots())
    resp = await aria_service.converse_for_aria(db, body)
    assert resp.need == "mode"


async def test_converse_offline_asks_for_city_once_specialty_resolved(
    db: AsyncSession, monkeypatch: pytest.MonkeyPatch, specialty,
) -> None:
    monkeypatch.setattr(aria_nodes, "_openai_client", lambda: None)
    body = AriaBookingConverseRequest(
        text="cardiology", locale="en",
        state=AriaBookingConverseSlots(mode="teleconsult"),
    )
    resp = await aria_service.converse_for_aria(db, body)
    assert resp.updated_slots.mode == "teleconsult"
    assert resp.updated_slots.specialty == specialty.name_en
    assert resp.need == "city"


async def test_converse_offline_offers_doctor_options_when_doctor_unknown(
    db: AsyncSession, monkeypatch: pytest.MonkeyPatch, doctor, specialty, hospital,
) -> None:
    monkeypatch.setattr(aria_nodes, "_openai_client", lambda: None)
    body = AriaBookingConverseRequest(
        text="any doctor is fine", locale="en",
        state=AriaBookingConverseSlots(mode="opd", specialty=specialty.name_en, city=hospital.city),
    )
    resp = await aria_service.converse_for_aria(db, body)
    assert resp.need == "doctor_confirm"
    assert len(resp.doctor_options) == 1
    assert resp.doctor_options[0].id == doctor.id


async def test_converse_offline_resolves_session_and_still_needs_complaint(
    db: AsyncSession, monkeypatch: pytest.MonkeyPatch, doctor, specialty, hospital, opd_session,
) -> None:
    monkeypatch.setattr(aria_nodes, "_openai_client", lambda: None)
    body = AriaBookingConverseRequest(
        text="book it", locale="en",
        state=AriaBookingConverseSlots(
            mode="opd", specialty=specialty.name_en, city=hospital.city,
            doctor_id=doctor.id, date=date.today().isoformat(),
        ),
    )
    resp = await aria_service.converse_for_aria(db, body)
    assert resp.need == "complaint"
    assert len(resp.session_options) == 1


async def test_converse_offline_reports_no_match_with_alternatives(
    db: AsyncSession, monkeypatch: pytest.MonkeyPatch, doctor, specialty, hospital,
) -> None:
    """The exact behavior asked for after live testing: state a time
    window with nothing free in it, get alternatives back, not a dead end."""
    monkeypatch.setattr(aria_nodes, "_openai_client", lambda: None)
    late = OpdSession(
        doctor_id=doctor.id, session_date=date.today(),
        start_time=time(16, 0), end_time=time(17, 0),
        max_capacity=5, tokens_issued=0, tokens_completed=0,
        status=OpdSessionStatus.SCHEDULED,
    )
    db.add(late)
    await db.commit()

    body = AriaBookingConverseRequest(
        text="book it", locale="en",
        state=AriaBookingConverseSlots(
            mode="opd", specialty=specialty.name_en, city=hospital.city,
            doctor_id=doctor.id, date=date.today().isoformat(),
            start_time="09:00", end_time="10:00",
        ),
    )
    resp = await aria_service.converse_for_aria(db, body)
    assert resp.need == "no_match"
    assert len(resp.alternatives) == 1
    assert resp.alternatives[0]["start_time"] == "16:00"


async def test_resolve_time_preference_widens_search_when_doctor_has_no_session_that_day(
    db: AsyncSession, doctor,
) -> None:
    """Live smoke-test finding: a doctor with zero sessions on the exact
    requested day (not just an out-of-window one) used to come back with
    empty `alternatives` too — a real dead end, since the old query only
    ever looked at the single stated date. `resolve_time_preference` now
    widens to a 14-day rolling window so "doctor doesn't work that day"
    still surfaces the next real session instead of silence."""
    requested_date = date.today()
    next_session_date = date.fromordinal(requested_date.toordinal() + 3)
    session = OpdSession(
        doctor_id=doctor.id, session_date=next_session_date,
        start_time=time(9, 0), end_time=time(11, 0),
        max_capacity=5, tokens_issued=0, tokens_completed=0,
        status=OpdSessionStatus.SCHEDULED,
    )
    db.add(session)
    await db.commit()

    result = await booking_agent.resolve_time_preference(
        db, doctor_id=doctor.id, mode="opd",
        date_iso=requested_date.isoformat(), start_time="09:00", end_time="10:00",
    )
    assert result["matched"] is None
    assert len(result["alternatives"]) == 1
    assert result["alternatives"][0]["session_date"] == next_session_date.isoformat()


async def test_booking_history_endpoint_reflects_last_booking(
    client: httpx.AsyncClient, db: AsyncSession, doctor, opd_session, patient_with_consent,
) -> None:
    from app.services import opd_booking_service

    patient, _user = patient_with_consent
    await opd_booking_service.book_opd_token(
        db, opd_session.id, patient_id=patient.id, chief_complaint="checkup",
    )

    r = await client.get(f"/api/aria/booking/history?patient_id={patient.id}")
    assert r.status_code == 200
    body = r.json()
    assert body["has_last_doctor"] is True
    assert body["last_doctor_name"] == doctor.full_name
