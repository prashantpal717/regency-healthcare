"""Tests for the button-based WhatsApp appointment booking flow (Phase 7).

Two layers:

* **Pure logic** — booking-trigger detection, interactive-reply-id parsing,
  bilingual copy parity, and the ``bk:`` id namespace. Deterministic, no I/O.
* **State machine** — a full tap-through (specialty → city → doctor → date →
  slot → Confirm) with the DB-touching collaborators (``aria_service`` lookups,
  ``_top_specialties`` / ``_load_doctor``) *and* the outbound ``send_*``
  transports monkeypatched, so the test exercises *this service's* transitions
  with no database at all. The real DB write path (``book_via_aria`` →
  ``appointment_service.book_appointment``) has its own coverage; here we assert
  only that Confirm calls it with the chosen doctor/slot and ``consent_given``.
"""

from __future__ import annotations

import uuid
from types import SimpleNamespace

import pytest

from app.redis_client import _MemoryRedis
from app.schemas.aria import AriaBookingResponse
from app.schemas.whatsapp import WhatsAppInboundMessage
from app.services import aria_service, booking_identity, opd_booking_service
from app.services import whatsapp_booking_service as bk
from app.services import whatsapp_identity_service, whatsapp_service


# ── Message + capture helpers ───────────────────────────────────────────────


def _text(wa_id: str, body: str) -> WhatsAppInboundMessage:
    return WhatsAppInboundMessage.model_validate(
        {"id": f"wamid.{uuid.uuid4().hex}", "from": wa_id, "type": "text", "text": {"body": body}}
    )


def _tap(wa_id: str, reply_id: str, title: str, kind: str = "list_reply") -> WhatsAppInboundMessage:
    return WhatsAppInboundMessage.model_validate(
        {
            "id": f"wamid.{uuid.uuid4().hex}",
            "from": wa_id,
            "type": "interactive",
            "interactive": {"type": kind, kind: {"id": reply_id, "title": title}},
        }
    )


@pytest.fixture
def sent(monkeypatch: pytest.MonkeyPatch) -> list[dict]:
    """Capture outbound interactive/text sends without touching the DB or Meta.

    Each capture is ``{"rows": [...] }`` for a list/button message (row/button
    dicts carry the ``id``/``title`` the flow depends on) or ``{"text": ...}``.
    """
    log: list[dict] = []

    async def _list(db, to, *, body_text, button_text, rows, section_title=None):
        log.append({"rows": rows, "body": body_text})

    async def _buttons(db, to, *, body_text, buttons):
        log.append({"rows": buttons, "body": body_text})

    async def _send_text(db, to, body):
        log.append({"text": body})

    monkeypatch.setattr(whatsapp_service, "send_interactive_list", _list)
    monkeypatch.setattr(whatsapp_service, "send_interactive_buttons", _buttons)
    monkeypatch.setattr(whatsapp_service, "send_text", _send_text)
    return log


# ── Pure logic ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "text, expected",
    [
        ("book appointment", True),
        ("I want to book a doctor", True),
        ("मुझे अपॉइंटमेंट बुक करना है", True),  # "बुक"
        ("what are your OPD timings", False),
        ("appointment timings please", False),  # "appointment" without a booking verb
        ("tell me about cardiology", False),
    ],
)
def test_booking_trigger_detection(text: str, expected: bool) -> None:
    assert bk._is_booking_trigger(_text("911234567890", text)) is expected


def test_reply_id_reads_list_and_button_taps() -> None:
    assert bk._reply_id(_tap("91x", "bk:spec:cardiology", "Cardiology")) == "bk:spec:cardiology"
    assert bk._reply_id(_tap("91x", "bk:confirm", "Confirm", kind="button_reply")) == "bk:confirm"
    assert bk._reply_id(_text("91x", "hello")) == ""


def test_booking_id_namespace_is_bk() -> None:
    """The router routes taps to booking purely by the ``bk:`` prefix, so every
    id this service emits must carry it — otherwise the tap leaks to Aria."""
    assert bk._ID_PREFIX == "bk:"


def test_copy_has_english_hindi_parity() -> None:
    assert set(bk._COPY["en"]) == set(bk._COPY["hi"])
    assert all(bk._COPY["hi"][k].strip() for k in bk._COPY["hi"])


# ── State machine (all collaborators mocked; no DB) ─────────────────────────


@pytest.fixture
def backend(monkeypatch: pytest.MonkeyPatch) -> dict:
    """Stub the DB-touching lookups. Returns the ``book_via_aria`` request."""
    doctor_id = uuid.uuid4()
    slot_id = uuid.uuid4()
    captured: dict = {"doctor_id": doctor_id, "slot_id": slot_id, "request": None}

    async def _top_specialties(db, limit=9):
        return [SimpleNamespace(slug="cardiology", name_en="Cardiology", name_hi="हृदय रोग")]

    async def _search(db, specialty=None, city=None, query=None, limit=10):
        return [SimpleNamespace(
            id=doctor_id, full_name="Dr. Test", specialty="Cardiology",
            hospital="Regency Kanpur", city="Kanpur", consultation_fee=800,
            rating=4.8, languages=["English"],
        )]

    async def _load_doctor(db, did):
        return {"doctor_id": str(did), "doctor_name": "Dr. Test", "specialty": "Cardiology",
                "city": "Kanpur", "hospital": "Regency Kanpur", "fee": 800}

    async def _dates(db, did, days=14):
        return [{"date": "2026-07-04", "weekday": "Sat", "slot_count": 8}]

    async def _slots(db, did, d):
        return [SimpleNamespace(id=slot_id, date="2026-07-04", start_time="16:00", end_time="16:15")]

    async def _book(db, req):
        captured["request"] = req
        return AriaBookingResponse(success=True, appointment_id=uuid.uuid4(),
                                   message="✅ Appointment confirmed! Booking reference: ARIA-TEST.",
                                   booking_reference="ARIA-TEST")

    async def _name(db, wa_id, contact_name):
        return contact_name or "WhatsApp Patient"

    # Identity gate (multi-account selection / onboarding). Default: exactly
    # one registered patient under the number, so the gate auto-selects
    # silently and the classic walkthroughs run unchanged. Tests override
    # ``captured["roster"]`` for the multi-patient and first-time-user paths.
    roster_patient_id = uuid.uuid4()
    captured["roster_patient_id"] = roster_patient_id
    captured["roster"] = [{"id": str(roster_patient_id), "name": "Ravi Kumar", "age": 34}]

    async def _roster(phone, db):
        return captured["roster"]

    captured["resolved_ownership"] = None

    async def _resolve_online(db, *, phone, patient_id, new_patient_name, new_patient_dob):
        captured["resolved_ownership"] = {
            "phone": phone, "patient_id": patient_id,
            "name": new_patient_name, "dob": new_patient_dob,
        }
        return SimpleNamespace(
            id=patient_id or uuid.uuid4(),
            full_name=new_patient_name or "Ravi Kumar",
        )

    captured["linked"] = None

    async def _link_patient(db, wa_id, patient_id):
        captured["linked"] = {"wa_id": wa_id, "patient_id": patient_id}

    monkeypatch.setattr(booking_identity, "roster", _roster)
    monkeypatch.setattr(booking_identity, "resolve_online_patient", _resolve_online)
    monkeypatch.setattr(whatsapp_identity_service, "link_patient", _link_patient)

    # OPD (token queue) collaborators.
    opd_session_id = uuid.uuid4()
    captured["opd_session_id"] = opd_session_id
    captured["opd_booked"] = None

    async def _list_sessions(doctor_id, from_date, to_date, db):
        return {
            "opd_sessions": [{
                "id": str(opd_session_id), "session_date": "2026-07-04", "weekday": "Sat",
                "start_time": "09:00", "end_time": "11:00", "max_capacity": 30,
                "tokens_issued": 0, "tokens_remaining": 30, "is_full": False, "status": "SCHEDULED",
            }],
            "teleconsult_days": [],
        }

    async def _book_token(db, session_id, *, patient_id=None, patient_name=None, patient_phone=None, chief_complaint=None, is_walk_in=False):
        captured["opd_booked"] = {"session_id": session_id, "patient_id": patient_id, "patient_name": patient_name, "patient_phone": patient_phone}
        return {
            "appointment_id": str(uuid.uuid4()), "token_number": 1,
            "estimated_visit_time": "2026-07-04T09:00:00", "queue_position": 1,
            "session_date": "2026-07-04", "start_time": "09:00", "doctor_name": "Dr. Test",
            "avg_consultation_minutes": 10.0, "overlap_warning": None,
        }

    # Cancellation collaborators (Phase 8).
    cancel_appt_id = uuid.uuid4()
    captured["cancel_appt_id"] = cancel_appt_id
    captured["cancelled"] = None
    captured["managed_appts"] = [{
        "id": cancel_appt_id, "doctor_id": doctor_id, "doctor_name": "Dr. Test",
        "appt_type": "teleconsult", "status": "confirmed",
        "date": "2026-07-10", "time": "16:00", "booking_reference": "ARIA-TEST",
    }]

    captured["managed_lookups"] = []

    async def _find_managed(db, *, phone, booking_reference=None):
        captured["managed_lookups"].append(phone)
        return captured["managed_appts"]

    # No Phase 2 identity link by default — tests that exercise the verified
    # path set ``captured["linked_patient"]`` to a stand-in patient object.
    captured["linked_patient"] = None

    async def _linked_patient(db, wa_id):
        return captured["linked_patient"]

    monkeypatch.setattr(whatsapp_identity_service, "linked_patient", _linked_patient)

    async def _cancel(db, appointment_id, reason, language):
        captured["cancelled"] = {"appointment_id": appointment_id, "reason": reason}
        return AriaBookingResponse(
            success=True, appointment_id=appointment_id,
            message="✅ Your appointment has been cancelled.",
        )

    captured["rescheduled"] = None

    async def _reschedule(db, body):
        captured["rescheduled"] = body
        # Mirror the real service: the OPD leg reports the fresh token.
        is_opd = body.session_id is not None
        return AriaBookingResponse(
            success=True, appointment_id=uuid.uuid4(), booking_reference="ARIA-NEW",
            message="✅ Your appointment has been rescheduled! Booking reference: ARIA-NEW.",
            token_number=2 if is_opd else None,
            estimated_visit_time="2026-07-04T09:10:00" if is_opd else None,
            queue_position=2 if is_opd else None,
        )

    monkeypatch.setattr(bk, "_top_specialties", _top_specialties)
    monkeypatch.setattr(bk, "_load_doctor", _load_doctor)
    monkeypatch.setattr(bk, "_resolve_patient_name", _name)
    monkeypatch.setattr(aria_service, "search_doctors_for_aria", _search)
    monkeypatch.setattr(aria_service, "list_available_dates_for_aria", _dates)
    monkeypatch.setattr(aria_service, "list_slots_for_aria", _slots)
    monkeypatch.setattr(aria_service, "book_via_aria", _book)
    monkeypatch.setattr(aria_service, "find_appointments_for_management", _find_managed)
    monkeypatch.setattr(aria_service, "cancel_via_aria", _cancel)
    monkeypatch.setattr(aria_service, "reschedule_via_aria", _reschedule)
    monkeypatch.setattr(opd_booking_service, "list_doctor_sessions", _list_sessions)
    monkeypatch.setattr(opd_booking_service, "book_opd_token", _book_token)
    return captured


async def test_full_booking_walkthrough_books_the_chosen_doctor_and_slot(
    backend: dict, sent: list[dict]
) -> None:
    wa = "919000000001"
    redis = _MemoryRedis()

    assert await bk.handle_inbound_booking(None, redis, _text(wa, "book appointment"), "Ravi") is True
    spec = sent[-1]["rows"][0]
    assert spec["id"].startswith("bk:spec:")

    await bk.handle_inbound_booking(None, redis, _tap(wa, spec["id"], spec["title"]), "Ravi")
    city = next(r for r in sent[-1]["rows"] if r["title"] == "Kanpur")

    await bk.handle_inbound_booking(None, redis, _tap(wa, city["id"], "Kanpur"), "Ravi")
    doc = sent[-1]["rows"][0]
    assert doc["id"].startswith("bk:doc:")

    # doctor → consultation type (OPD vs tele-consult)
    await bk.handle_inbound_booking(None, redis, _tap(wa, doc["id"], doc["title"]), "Ravi")
    assert {b["id"] for b in sent[-1]["rows"]} == {"bk:type:opd", "bk:type:teleconsult"}

    await bk.handle_inbound_booking(None, redis, _tap(wa, "bk:type:teleconsult", "Video consult", kind="button_reply"), "Ravi")
    date = sent[-1]["rows"][0]
    assert date["id"].startswith("bk:date:")

    await bk.handle_inbound_booking(None, redis, _tap(wa, date["id"], date["title"]), "Ravi")
    slot = sent[-1]["rows"][0]
    assert slot["id"].startswith("bk:slot:")

    await bk.handle_inbound_booking(None, redis, _tap(wa, slot["id"], slot["title"]), "Ravi")
    assert {b["id"] for b in sent[-1]["rows"]} == {"bk:confirm", "bk:cancel"}

    await bk.handle_inbound_booking(None, redis, _tap(wa, "bk:confirm", "Confirm", kind="button_reply"), "Ravi")

    req = backend["request"]
    assert req is not None, "Confirm must call book_via_aria"
    assert req.doctor_id == backend["doctor_id"]
    assert req.slot_id == backend["slot_id"]
    assert req.appt_type == "teleconsult"  # the mode the patient picked
    assert req.consent_given is True  # the Confirm tap is the DPDP/HITL gate
    # wa_id → bare-10-digit mobile so the booking links to an existing portal
    # account instead of an orphan Patient (M19.9 sync fix).
    assert req.patient_phone == "9000000001"
    # Identity gate: the number's single registered patient was auto-selected
    # and the booking is strictly theirs (id + name, not the profile name).
    assert req.patient_id == backend["roster_patient_id"]
    assert req.patient_name == "Ravi Kumar"
    assert await bk._load_session(redis, wa) is None  # cleared after booking


async def test_direct_doctor_tap_asks_consultation_type(backend: dict, sent: list[dict]) -> None:
    """Tapping a doctor in an Aria search list starts booking at the type step."""
    wa = "919000000002"
    redis = _MemoryRedis()
    doctor_id = backend["doctor_id"]

    claimed = await bk.handle_inbound_booking(
        None, redis, _tap(wa, f"bk:doc:{doctor_id}", "Dr. Test"), "Meena"
    )
    assert claimed is True
    assert {b["id"] for b in sent[-1]["rows"]} == {"bk:type:opd", "bk:type:teleconsult"}
    session = await bk._load_session(redis, wa)
    assert session["step"] == bk.STEP_TYPE
    assert session["doctor_id"] == str(doctor_id)


async def test_opd_flow_uses_session_token_not_slots(backend: dict, sent: list[dict]) -> None:
    """OPD is a token queue: doctor → OPD → session picker (no date/slot) →
    Confirm → ``book_opd_token``. The tele slot path must NOT run."""
    wa = "919000000009"
    redis = _MemoryRedis()
    doctor_id = backend["doctor_id"]

    await bk.handle_inbound_booking(None, redis, _tap(wa, f"bk:doc:{doctor_id}", "Dr. Test"), "Amit")
    # type → OPD → OPD session picker (not a date list)
    await bk.handle_inbound_booking(None, redis, _tap(wa, "bk:type:opd", "Hospital (OPD)", kind="button_reply"), "Amit")
    session_row = sent[-1]["rows"][0]
    assert session_row["id"].startswith("bk:opdsess:")

    await bk.handle_inbound_booking(None, redis, _tap(wa, session_row["id"], session_row["title"]), "Amit")
    # straight to confirm — no slot step
    assert {b["id"] for b in sent[-1]["rows"]} == {"bk:confirm", "bk:cancel"}

    await bk.handle_inbound_booking(None, redis, _tap(wa, "bk:confirm", "Confirm", kind="button_reply"), "Amit")

    assert backend["opd_booked"] is not None, "Confirm must issue an OPD token"
    assert str(backend["opd_booked"]["session_id"]) == str(backend["opd_session_id"])
    # Ownership re-validated against the phone's roster before the token write.
    assert backend["opd_booked"]["patient_id"] == backend["roster_patient_id"]
    assert backend["resolved_ownership"]["patient_id"] == backend["roster_patient_id"]
    assert backend["request"] is None  # the tele slot-booking path did not run
    assert await bk._load_session(redis, wa) is None


async def test_cancel_clears_the_session(backend: dict, sent: list[dict]) -> None:
    wa = "919000000003"
    redis = _MemoryRedis()
    await bk.start_booking(None, redis, _text(wa, "book"), None)
    assert await bk._load_session(redis, wa) is not None
    claimed = await bk.handle_inbound_booking(
        None, redis, _tap(wa, "bk:cancel", "Cancel", kind="button_reply")
    )
    assert claimed is True
    assert await bk._load_session(redis, wa) is None


async def test_unrelated_text_is_not_claimed(backend: dict, sent: list[dict]) -> None:
    """No session + no booking trigger → booking declines so Aria can answer."""
    wa = "919000000004"
    redis = _MemoryRedis()
    assert await bk.handle_inbound_booking(None, redis, _text(wa, "what are your timings")) is False


async def test_stray_text_nudges_once_then_hands_back(backend: dict, sent: list[dict]) -> None:
    wa = "919000000005"
    redis = _MemoryRedis()
    await bk.start_booking(None, redis, _text(wa, "book"), None)
    assert await bk.handle_inbound_booking(None, redis, _text(wa, "hmm")) is True
    # second stray → give up and let Aria take over
    assert await bk.handle_inbound_booking(None, redis, _text(wa, "hello?")) is False
    assert await bk._load_session(redis, wa) is None


# ── Cancellation flow (Phase 8) ─────────────────────────────────────────────


@pytest.mark.parametrize(
    "text, expected",
    [
        ("cancel my appointment", True),
        ("please cancel my booking", True),
        ("मुझे अपना अपॉइंटमेंट रद्द करना है", True),
        ("cancel", False),                 # bare verb — belongs to a live flow
        ("appointment timings please", False),
        ("book appointment", False),
    ],
)
def test_cancel_trigger_detection(text: str, expected: bool) -> None:
    assert bk._is_cancel_trigger(_text("911234567890", text)) is expected


def test_wants_cancellation_is_verb_only() -> None:
    """The Aria-adapter split needs only the verb — the LLM already scoped
    the message to the appointment intent."""
    assert bk.wants_cancellation("I want to cancel") is True
    assert bk.wants_cancellation("रद्द कर दो") is True
    assert bk.wants_cancellation("I want to book a doctor") is False


async def test_cancel_my_booking_starts_cancellation_not_booking(
    backend: dict, sent: list[dict]
) -> None:
    """"cancel my booking" contains "book" — the cancel gate must win."""
    wa = "919000000006"
    redis = _MemoryRedis()
    assert await bk.handle_inbound_booking(None, redis, _text(wa, "cancel my booking")) is True
    assert sent[-1]["rows"][0]["id"].startswith("bk:cxl:")


async def test_full_cancellation_walkthrough(backend: dict, sent: list[dict]) -> None:
    wa = "919000000007"
    redis = _MemoryRedis()

    assert await bk.handle_inbound_booking(None, redis, _text(wa, "cancel my appointment")) is True
    row = sent[-1]["rows"][0]
    assert row["id"] == f"bk:cxl:{backend['cancel_appt_id']}"
    assert row["title"] == "Dr. Test"

    await bk.handle_inbound_booking(None, redis, _tap(wa, row["id"], row["title"]))
    assert {b["id"] for b in sent[-1]["rows"]} == {"bk:cxlyes", "bk:cxlno"}
    assert "Dr. Test" in sent[-1]["body"]  # confirm prompt names the appointment

    await bk.handle_inbound_booking(None, redis, _tap(wa, "bk:cxlyes", "Yes, cancel it", kind="button_reply"))
    assert backend["cancelled"] is not None, "confirmed tap must call cancel_via_aria"
    assert backend["cancelled"]["appointment_id"] == backend["cancel_appt_id"]
    # WhatsApp-styled confirmation card: success mark + the cancelled
    # appointment's own label (language-agnostic assertions — the lang
    # detector may resolve short English phrases as Hinglish→Hindi).
    assert sent[-1]["text"].startswith("✅")
    assert "Dr. Test" in sent[-1]["text"]
    assert await bk._load_session(redis, wa) is None


async def test_cancel_keep_leaves_appointment_alone(backend: dict, sent: list[dict]) -> None:
    wa = "919000000008"
    redis = _MemoryRedis()
    await bk.handle_inbound_booking(None, redis, _text(wa, "cancel my appointment"))
    row = sent[-1]["rows"][0]
    await bk.handle_inbound_booking(None, redis, _tap(wa, row["id"], row["title"]))
    await bk.handle_inbound_booking(None, redis, _tap(wa, "bk:cxlno", "Keep it", kind="button_reply"))
    assert backend["cancelled"] is None
    assert await bk._load_session(redis, wa) is None


async def test_cancel_with_no_active_appointments(backend: dict, sent: list[dict]) -> None:
    wa = "919000000010"
    redis = _MemoryRedis()
    backend["managed_appts"] = []
    assert await bk.handle_inbound_booking(None, redis, _text(wa, "cancel my appointment")) is True
    # Language-agnostic: the lang detector maps short Hinglish-adjacent phrases
    # to "hi", so assert against the copy table rather than one language.
    assert sent[-1]["text"] in (
        bk._COPY["en"]["no_active_appts"], bk._COPY["hi"]["no_active_appts"]
    )
    assert await bk._load_session(redis, wa) is None


async def test_spoofed_cancel_id_is_rejected(backend: dict, sent: list[dict]) -> None:
    """A crafted ``bk:cxl:<uuid>`` for an appointment we never listed for this
    contact must not reach ``cancel_via_aria`` — the session's own listed ids
    are the ownership boundary."""
    wa = "919000000011"
    redis = _MemoryRedis()
    await bk.handle_inbound_booking(None, redis, _text(wa, "cancel my appointment"))
    foreign_id = uuid.uuid4()
    await bk.handle_inbound_booking(None, redis, _tap(wa, f"bk:cxl:{foreign_id}", "Dr. Foreign"))
    assert backend["cancelled"] is None
    assert await bk._load_session(redis, wa) is None  # session torn down, not advanced


# ── Reschedule flow (Phase 8) ───────────────────────────────────────────────


@pytest.mark.parametrize(
    "text, expected",
    [
        ("reschedule my appointment", True),
        ("can you postpone my booking", True),
        ("i want to change my appointment", True),
        ("अपॉइंटमेंट बदलना है", True),
        ("reschedule", False),             # bare verb — no booking noun
        ("book appointment", False),
        ("cancel my appointment", False),
    ],
)
def test_reschedule_trigger_detection(text: str, expected: bool) -> None:
    assert bk._is_reschedule_trigger(_text("911234567890", text)) is expected


def test_wants_reschedule_is_verb_only() -> None:
    assert bk.wants_reschedule("can we postpone it") is True
    assert bk.wants_reschedule("बदल दो") is True
    assert bk.wants_reschedule("I want to book a doctor") is False


async def test_reschedule_trigger_beats_booking_trigger(backend: dict, sent: list[dict]) -> None:
    """"reschedule" contains "schedule" (a booking verb) — the reschedule gate
    must claim the message before the booking gate cold-starts a new booking."""
    wa = "919000000012"
    redis = _MemoryRedis()
    assert await bk.handle_inbound_booking(None, redis, _text(wa, "reschedule my appointment")) is True
    assert sent[-1]["rows"][0]["id"].startswith("bk:rs:")


async def test_reschedule_wins_over_a_stale_live_booking_session(
    backend: dict, sent: list[dict]
) -> None:
    """A patient who started (and abandoned) a fresh booking earlier must
    still be able to reschedule/cancel later — the leftover session must not
    swallow the request as a stray nudge instead of routing to reschedule."""
    wa = "919000000013"
    redis = _MemoryRedis()
    await bk.start_booking(None, redis, _text(wa, "book"), None)  # stale session
    assert (await bk._load_session(redis, wa))["step"] == bk.STEP_SPECIALTY

    assert await bk.handle_inbound_booking(None, redis, _text(wa, "reschedule my appointment")) is True
    assert sent[-1]["rows"][0]["id"].startswith("bk:rs:")
    assert (await bk._load_session(redis, wa))["step"] == bk.STEP_RESCH_PICK


async def test_cancel_wins_over_a_stale_live_booking_session(
    backend: dict, sent: list[dict]
) -> None:
    wa = "919000000014"
    redis = _MemoryRedis()
    await bk.start_booking(None, redis, _text(wa, "book"), None)  # stale session

    assert await bk.handle_inbound_booking(None, redis, _text(wa, "cancel my appointment")) is True
    assert sent[-1]["rows"][0]["id"].startswith("bk:cxl:")


async def test_full_teleconsult_reschedule_walkthrough(backend: dict, sent: list[dict]) -> None:
    """Tele appointment → pick → date → slot → Confirm → ``reschedule_via_aria``
    with the old appointment id and the new slot (never a session)."""
    wa = "919000000013"
    redis = _MemoryRedis()

    await bk.handle_inbound_booking(None, redis, _text(wa, "reschedule my appointment"))
    row = sent[-1]["rows"][0]
    assert row["id"] == f"bk:rs:{backend['cancel_appt_id']}"

    # picked appointment is teleconsult → date picker, no type step
    await bk.handle_inbound_booking(None, redis, _tap(wa, row["id"], row["title"]))
    date = sent[-1]["rows"][0]
    assert date["id"].startswith("bk:date:")

    await bk.handle_inbound_booking(None, redis, _tap(wa, date["id"], date["title"]))
    slot = sent[-1]["rows"][0]
    assert slot["id"].startswith("bk:slot:")

    await bk.handle_inbound_booking(None, redis, _tap(wa, slot["id"], slot["title"]))
    assert {b["id"] for b in sent[-1]["rows"]} == {"bk:confirm", "bk:cancel"}
    # confirm headline says "new time", in whichever language resolved
    assert sent[-1]["body"].splitlines()[0] in (
        bk._COPY["en"]["resch_confirm_prompt"], bk._COPY["hi"]["resch_confirm_prompt"]
    )

    await bk.handle_inbound_booking(None, redis, _tap(wa, "bk:confirm", "Confirm", kind="button_reply"))
    req = backend["rescheduled"]
    assert req is not None, "Confirm must call reschedule_via_aria"
    assert req.appointment_id == backend["cancel_appt_id"]
    assert req.slot_id == backend["slot_id"]
    assert req.session_id is None
    assert backend["request"] is None  # the fresh-booking path did not run
    assert await bk._load_session(redis, wa) is None


async def test_opd_reschedule_moves_to_a_new_session_and_reports_token(
    backend: dict, sent: list[dict]
) -> None:
    """OPD appointment → pick → OPD session picker (no date/slot) → Confirm →
    ``reschedule_via_aria`` with ``session_id``; the fresh token is surfaced."""
    wa = "919000000014"
    redis = _MemoryRedis()
    backend["managed_appts"][0]["appt_type"] = "opd"

    await bk.handle_inbound_booking(None, redis, _text(wa, "reschedule my appointment"))
    row = sent[-1]["rows"][0]
    await bk.handle_inbound_booking(None, redis, _tap(wa, row["id"], row["title"]))
    sess_row = sent[-1]["rows"][0]
    assert sess_row["id"].startswith("bk:opdsess:")

    await bk.handle_inbound_booking(None, redis, _tap(wa, sess_row["id"], sess_row["title"]))
    assert {b["id"] for b in sent[-1]["rows"]} == {"bk:confirm", "bk:cancel"}

    await bk.handle_inbound_booking(None, redis, _tap(wa, "bk:confirm", "Confirm", kind="button_reply"))
    req = backend["rescheduled"]
    assert req is not None
    assert req.appointment_id == backend["cancel_appt_id"]
    assert str(req.session_id) == str(backend["opd_session_id"])
    assert req.slot_id is None
    assert "#2" in sent[-1]["text"]  # new token number appended for the OPD leg
    assert await bk._load_session(redis, wa) is None


async def test_manage_picker_looks_up_both_phone_formats(
    backend: dict, sent: list[dict]
) -> None:
    """The number is the patient's unique identifier, but it is stored in two
    formats: WhatsApp-created Users carry the 12-digit wa_id, portal-registered
    ones the bare 10-digit mobile. The picker must query both — and dedupe."""
    wa = "919000000016"
    redis = _MemoryRedis()
    await bk.handle_inbound_booking(None, redis, _text(wa, "cancel my appointment"))
    assert backend["managed_lookups"] == [wa, "9000000016"]
    # same appointment came back from both lookups → listed once
    assert len(sent[-1]["rows"]) == 1


async def test_spoofed_reschedule_id_is_rejected(backend: dict, sent: list[dict]) -> None:
    wa = "919000000015"
    redis = _MemoryRedis()
    await bk.handle_inbound_booking(None, redis, _text(wa, "reschedule my appointment"))
    await bk.handle_inbound_booking(None, redis, _tap(wa, f"bk:rs:{uuid.uuid4()}", "Dr. Foreign"))
    assert backend["rescheduled"] is None
    assert await bk._load_session(redis, wa) is None


# ── "My appointments" list ──────────────────────────────────────────────────


@pytest.mark.parametrize(
    "text, expected",
    [
        ("my appointments", True),
        ("show my appointments", True),
        ("show me my appointment list", True),
        ("मेरी अपॉइंटमेंट", True),
        ("book my appointment", False),   # booking verb wins
        ("what are your OPD timings", False),
    ],
)
def test_appointment_list_trigger_detection(text: str, expected: bool) -> None:
    assert bk.wants_appointment_list(text) is expected


async def test_book_my_appointment_starts_booking_not_list(
    backend: dict, sent: list[dict]
) -> None:
    wa = "919000000017"
    redis = _MemoryRedis()
    assert await bk.handle_inbound_booking(None, redis, _text(wa, "book my appointment")) is True
    assert sent[-1]["rows"][0]["id"].startswith("bk:spec:")  # specialty picker, not a list card


async def test_appointment_list_shows_every_doctor(backend: dict, sent: list[dict]) -> None:
    """A patient with bookings across multiple doctors sees one entry per
    appointment — every doctor named, count in the title, refs included."""
    wa = "919000000018"
    redis = _MemoryRedis()
    second_id = uuid.uuid4()
    backend["managed_appts"] = backend["managed_appts"] + [{
        "id": second_id, "doctor_id": uuid.uuid4(), "doctor_name": "Dr. Second",
        "appt_type": "opd", "status": "waiting",
        "date": "2026-07-12", "time": "09:00", "booking_reference": "ARIA-2ND",
    }]

    assert await bk.handle_inbound_booking(None, redis, _text(wa, "show my appointments")) is True
    text = sent[-1]["text"]
    assert "(2)" in text
    assert "Dr. Test" in text and "Dr. Second" in text
    assert "ARIA-TEST" in text and "ARIA-2ND" in text
    assert await bk._load_session(redis, wa) is None  # read-only — no session


async def test_appointment_list_empty_uses_no_appts_copy(
    backend: dict, sent: list[dict]
) -> None:
    wa = "919000000019"
    redis = _MemoryRedis()
    backend["managed_appts"] = []
    assert await bk.handle_inbound_booking(None, redis, _text(wa, "my appointments")) is True
    assert sent[-1]["text"] in (
        bk._COPY["en"]["no_active_appts"], bk._COPY["hi"]["no_active_appts"]
    )


# ── Scope guardrail (other-facility requests must never start a flow) ──────


@pytest.mark.parametrize(
    "text",
    [
        "book appointment with appolo hospital",   # the reported bug, verbatim
        "book me at apollo lucknow",
        "cancel my apollo appointment",
        "reschedule my fortis booking",
        "show my AIIMS appointments",
        "अपोलो में अपॉइंटमेंट बुक करो",
    ],
)
async def test_other_facility_request_gets_scope_guard_not_a_flow(
    backend: dict, sent: list[dict], text: str
) -> None:
    """Any trigger phrase naming another hospital is claimed with the fixed
    scope redirect — no picker, no session, no lookups, no cancellation."""
    wa = "919000000021"
    redis = _MemoryRedis()
    assert await bk.handle_inbound_booking(None, redis, _text(wa, text)) is True
    assert sent[-1].get("text") in (
        bk._COPY["en"]["off_scope_facility"], bk._COPY["hi"]["off_scope_facility"]
    )
    assert await bk._load_session(redis, wa) is None
    assert backend["managed_lookups"] == []   # no appointment data was touched
    assert backend["cancelled"] is None
    assert backend["rescheduled"] is None
    assert backend["request"] is None


@pytest.mark.parametrize(
    "text",
    [
        "help me Book my appointment for Max Hospital opd",  # reported verbatim
        "Book my appointment for Medanta OPD",
        "Book appointment Lilawati Hospital OPD",
        "book my appointment for Max opd",
    ],
)
async def test_reported_other_hospital_bookings_are_blocked(
    backend: dict, sent: list[dict], text: str
) -> None:
    wa = "919000000023"
    redis = _MemoryRedis()
    assert await bk.handle_inbound_booking(None, redis, _text(wa, text)) is True
    assert sent[-1].get("text") in (
        bk._COPY["en"]["off_scope_facility"], bk._COPY["hi"]["off_scope_facility"]
    )
    assert await bk._load_session(redis, wa) is None
    assert backend["request"] is None


async def test_vulgar_booking_request_gets_scope_guard(
    backend: dict, sent: list[dict]
) -> None:
    """"book appointment for boobs" must never reach a specialty picker —
    it gets the fixed SCOPE_GUARD redirect, no session, no booking."""
    from app.aria import prompts as aria_prompts

    wa = "919000000024"
    redis = _MemoryRedis()
    assert await bk.handle_inbound_booking(
        None, redis, _text(wa, "book appointment for boobs")
    ) is True
    assert sent[-1].get("text") in (
        aria_prompts.SCOPE_GUARD["en"], aria_prompts.SCOPE_GUARD["hi"]
    )
    assert await bk._load_session(redis, wa) is None
    assert backend["request"] is None


async def test_regency_booking_still_starts_after_guard(
    backend: dict, sent: list[dict]
) -> None:
    """The guard must not block legitimate Regency bookings."""
    wa = "919000000022"
    redis = _MemoryRedis()
    assert await bk.handle_inbound_booking(
        None, redis, _text(wa, "book an appointment at regency hospital")
    ) is True
    assert sent[-1]["rows"][0]["id"].startswith("bk:spec:")


async def test_verified_account_also_queries_registered_mobile(
    backend: dict, sent: list[dict]
) -> None:
    """A verified number (Phase 2 link) whose patient registered under yet
    another mobile format gets that number queried too — the complete list."""
    from types import SimpleNamespace

    wa = "919000000020"
    user_id = uuid.uuid4()
    backend["linked_patient"] = SimpleNamespace(user_id=user_id, full_name="Ravi Kumar")

    class _FakeDb:
        async def get(self, model, pk):
            assert pk == user_id
            return SimpleNamespace(mobile="0512999888")  # landline-style third format

    redis = _MemoryRedis()
    await bk.handle_inbound_booking(_FakeDb(), redis, _text(wa, "my appointments"))
    assert backend["managed_lookups"] == [wa, "9000000020", "0512999888"]


# ── Identity gate: multi-account selection (owner requirement 2026-07) ──────


def _two_member_roster() -> list[dict]:
    return [
        {"id": str(uuid.uuid4()), "name": "Shivani Kapoor", "age": 34},
        {"id": str(uuid.uuid4()), "name": "Rohit Kapoor", "age": 9},
    ]


async def test_multi_patient_number_asks_whom_to_book_for(
    backend: dict, sent: list[dict]
) -> None:
    """>1 patient under the number → the flow must ask which person the
    appointment is for before any booking step, and then book strictly for
    the selected patient."""
    wa = "919000000030"
    redis = _MemoryRedis()
    backend["roster"] = _two_member_roster()
    dependent = backend["roster"][1]

    assert await bk.handle_inbound_booking(None, redis, _text(wa, "book appointment"), "Shivani") is True
    rows = sent[-1]["rows"]
    assert [r["id"] for r in rows] == [f"bk:member:{p['id']}" for p in backend["roster"]]
    assert (await bk._load_session(redis, wa))["step"] == bk.STEP_MEMBER

    # Pick the dependent → flow resumes at the specialty step, for THEM.
    await bk.handle_inbound_booking(None, redis, _tap(wa, f"bk:member:{dependent['id']}", "Rohit Kapoor"), "Shivani")
    assert sent[-1]["rows"][0]["id"].startswith("bk:spec:")
    session = await bk._load_session(redis, wa)
    assert session["patient_id"] == dependent["id"]
    assert session["patient_name"] == "Rohit Kapoor"

    # Finish the booking — the write carries the dependent's id + name.
    spec = sent[-1]["rows"][0]
    await bk.handle_inbound_booking(None, redis, _tap(wa, spec["id"], spec["title"]), "Shivani")
    city = next(r for r in sent[-1]["rows"] if r["title"] == "Kanpur")
    await bk.handle_inbound_booking(None, redis, _tap(wa, city["id"], "Kanpur"), "Shivani")
    doc = sent[-1]["rows"][0]
    await bk.handle_inbound_booking(None, redis, _tap(wa, doc["id"], doc["title"]), "Shivani")
    await bk.handle_inbound_booking(None, redis, _tap(wa, "bk:type:teleconsult", "Video consult", kind="button_reply"), "Shivani")
    date = sent[-1]["rows"][0]
    await bk.handle_inbound_booking(None, redis, _tap(wa, date["id"], date["title"]), "Shivani")
    slot = sent[-1]["rows"][0]
    await bk.handle_inbound_booking(None, redis, _tap(wa, slot["id"], slot["title"]), "Shivani")
    # The confirm card names the selected patient (booking-scoped addressing).
    assert "Rohit Kapoor" in sent[-1]["body"]
    await bk.handle_inbound_booking(None, redis, _tap(wa, "bk:confirm", "Confirm", kind="button_reply"), "Shivani")

    req = backend["request"]
    assert req is not None
    assert str(req.patient_id) == dependent["id"]
    assert req.patient_name == "Rohit Kapoor"


async def test_member_picker_accepts_a_typed_name(backend: dict, sent: list[dict]) -> None:
    wa = "919000000031"
    redis = _MemoryRedis()
    backend["roster"] = _two_member_roster()
    await bk.handle_inbound_booking(None, redis, _text(wa, "book appointment"))
    assert (await bk._load_session(redis, wa))["step"] == bk.STEP_MEMBER

    assert await bk.handle_inbound_booking(None, redis, _text(wa, "Rohit")) is True
    session = await bk._load_session(redis, wa)
    assert session["patient_id"] == backend["roster"][1]["id"]
    assert sent[-1]["rows"][0]["id"].startswith("bk:spec:")


async def test_spoofed_member_id_is_rejected(backend: dict, sent: list[dict]) -> None:
    """A crafted ``bk:member:<uuid>`` not on this number's roster must never
    become the booking's patient."""
    wa = "919000000032"
    redis = _MemoryRedis()
    backend["roster"] = _two_member_roster()
    await bk.handle_inbound_booking(None, redis, _text(wa, "book appointment"))

    await bk.handle_inbound_booking(None, redis, _tap(wa, f"bk:member:{uuid.uuid4()}", "Someone Else"))
    assert sent[-1]["text"] in (
        bk._COPY["en"]["member_expired"], bk._COPY["hi"]["member_expired"]
    )
    assert await bk._load_session(redis, wa) is None


async def test_doctor_tap_entry_also_passes_the_identity_gate(
    backend: dict, sent: list[dict]
) -> None:
    """A doctor tapped from an Aria search list is a booking entry point too —
    the member question must come before the consultation-type step."""
    wa = "919000000033"
    redis = _MemoryRedis()
    backend["roster"] = _two_member_roster()
    doctor_id = backend["doctor_id"]

    await bk.handle_inbound_booking(None, redis, _tap(wa, f"bk:doc:{doctor_id}", "Dr. Test"))
    assert sent[-1]["rows"][0]["id"].startswith("bk:member:")

    picked = backend["roster"][0]
    await bk.handle_inbound_booking(None, redis, _tap(wa, f"bk:member:{picked['id']}", "Shivani Kapoor"))
    # resumes at the type picker (doctor already chosen), not specialty
    assert {b["id"] for b in sent[-1]["rows"]} == {"bk:type:opd", "bk:type:teleconsult"}
    session = await bk._load_session(redis, wa)
    assert session["patient_id"] == picked["id"]
    assert session["doctor_id"] == str(doctor_id)


async def test_manage_picker_names_the_patient_on_family_numbers(
    backend: dict, sent: list[dict]
) -> None:
    """Bookings for several family members → each row and the confirm label
    say whose visit it is, so a tap can't hit the wrong person's appointment."""
    wa = "919000000034"
    redis = _MemoryRedis()
    second_id = uuid.uuid4()
    backend["managed_appts"][0]["patient_name"] = "Shivani Kapoor"
    backend["managed_appts"] = backend["managed_appts"] + [{
        "id": second_id, "doctor_id": backend["doctor_id"], "doctor_name": "Dr. Test",
        "patient_name": "Rohit Kapoor", "appt_type": "teleconsult", "status": "confirmed",
        "date": "2026-07-11", "time": "10:00", "booking_reference": "ARIA-2ND",
    }]

    await bk.handle_inbound_booking(None, redis, _text(wa, "cancel my appointment"))
    rows = sent[-1]["rows"]
    assert "Shivani" in rows[0]["description"]
    assert "Rohit" in rows[1]["description"]

    await bk.handle_inbound_booking(None, redis, _tap(wa, rows[1]["id"], rows[1]["title"]))
    assert "Rohit Kapoor" in sent[-1]["body"]  # confirm prompt names the member


# ── Identity gate: first-time-user onboarding (owner requirement 2026-07) ───


class _RegDb:
    """Just enough of an AsyncSession for the registration commit path."""

    def __init__(self) -> None:
        self.added: list = []

    def add(self, obj) -> None:
        self.added.append(obj)

    async def commit(self) -> None:
        return None

    async def rollback(self) -> None:
        return None


async def test_first_time_user_onboarding_walkthrough(
    backend: dict, sent: list[dict]
) -> None:
    """No patient under the number → name → DOB → consent tap → registered
    (phone auto-captured from the wa_id) → booking resumes at specialty."""
    wa = "919000000040"
    db = _RegDb()
    redis = _MemoryRedis()
    backend["roster"] = []

    assert await bk.handle_inbound_booking(db, redis, _text(wa, "book appointment")) is True
    assert sent[-1]["text"] in (
        bk._COPY["en"]["reg_name_prompt"], bk._COPY["hi"]["reg_name_prompt"]
    )
    assert (await bk._load_session(redis, wa))["step"] == bk.STEP_REG_NAME

    # Name (typed) → DOB prompt.
    assert await bk.handle_inbound_booking(db, redis, _text(wa, "Rahul Sharma")) is True
    assert "Rahul Sharma" in sent[-1]["text"]
    assert (await bk._load_session(redis, wa))["step"] == bk.STEP_REG_DOB

    # DOB (typed) → details card with the explicit consent button. The phone
    # on the card is the wa_id's bare-mobile form — never typed by the user.
    assert await bk.handle_inbound_booking(db, redis, _text(wa, "12/08/1990")) is True
    assert {b["id"] for b in sent[-1]["rows"]} >= {"bk:regok", "bk:regedit"}
    assert "Rahul Sharma" in sent[-1]["body"]
    assert "9000000040" in sent[-1]["body"]

    # Consent tap → registered + booking resumes at the specialty picker.
    await bk.handle_inbound_booking(db, redis, _tap(wa, "bk:regok", "I agree ✅", kind="button_reply"))
    reg = backend["resolved_ownership"]
    assert reg is not None and reg["name"] == "Rahul Sharma"
    assert reg["phone"] == "9000000040"          # auto-captured from the wa_id
    assert str(reg["dob"]) == "1990-08-12"
    from app.models.consent import Consent

    consents = [o for o in db.added if isinstance(o, Consent)]
    assert consents and consents[0].purpose == "whatsapp_registration"
    assert backend["linked"] is not None          # wa_id linked to the new patient
    assert sent[-1]["rows"][0]["id"].startswith("bk:spec:")
    session = await bk._load_session(redis, wa)
    assert session["patient_id"] and session["patient_name"] == "Rahul Sharma"


async def test_onboarding_accepts_age_instead_of_dob(backend: dict, sent: list[dict]) -> None:
    wa = "919000000041"
    db = _RegDb()
    redis = _MemoryRedis()
    backend["roster"] = []
    await bk.handle_inbound_booking(db, redis, _text(wa, "book appointment"))
    await bk.handle_inbound_booking(db, redis, _text(wa, "Meena Devi"))
    assert await bk.handle_inbound_booking(db, redis, _text(wa, "35")) is True
    assert {b["id"] for b in sent[-1]["rows"]} >= {"bk:regok", "bk:regedit"}
    assert "35" in sent[-1]["body"]  # the card echoes the age for confirmation


async def test_onboarding_rejects_garbage_name_and_dob(backend: dict, sent: list[dict]) -> None:
    wa = "919000000042"
    db = _RegDb()
    redis = _MemoryRedis()
    backend["roster"] = []
    await bk.handle_inbound_booking(db, redis, _text(wa, "book appointment"))

    await bk.handle_inbound_booking(db, redis, _text(wa, "12345"))
    assert sent[-1]["text"] in (
        bk._COPY["en"]["reg_name_invalid"], bk._COPY["hi"]["reg_name_invalid"]
    )
    assert (await bk._load_session(redis, wa))["step"] == bk.STEP_REG_NAME

    await bk.handle_inbound_booking(db, redis, _text(wa, "Rahul Sharma"))
    await bk.handle_inbound_booking(db, redis, _text(wa, "yesterday maybe"))
    assert sent[-1]["text"] in (
        bk._COPY["en"]["reg_dob_invalid"], bk._COPY["hi"]["reg_dob_invalid"]
    )
    assert (await bk._load_session(redis, wa))["step"] == bk.STEP_REG_DOB


def test_parse_dob_or_age_formats() -> None:
    assert bk._parse_dob_or_age("12/08/1990") == {"dob": "1990-08-12", "age": None, "given": "dob"}
    assert bk._parse_dob_or_age("1990-08-12")["dob"] == "1990-08-12"
    parsed = bk._parse_dob_or_age("i am 35 years old")
    assert parsed["age"] == 35 and parsed["given"] == "age"
    assert bk._parse_dob_or_age("31/02/1990") is None   # impossible date
    assert bk._parse_dob_or_age("12/08/2090") is None   # in the future
    assert bk._parse_dob_or_age("300") is None          # impossible age
    assert bk._parse_dob_or_age("no digits here") is None
