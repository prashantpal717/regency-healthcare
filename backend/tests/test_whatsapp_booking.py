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
from app.services import aria_service, opd_booking_service, whatsapp_booking_service as bk
from app.services import whatsapp_service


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

    async def _book_token(db, session_id, *, patient_name=None, patient_phone=None, chief_complaint=None, is_walk_in=False):
        captured["opd_booked"] = {"session_id": session_id, "patient_name": patient_name, "patient_phone": patient_phone}
        return {
            "appointment_id": str(uuid.uuid4()), "token_number": 1,
            "estimated_visit_time": "2026-07-04T09:00:00", "queue_position": 1,
            "session_date": "2026-07-04", "start_time": "09:00", "doctor_name": "Dr. Test",
            "avg_consultation_minutes": 10.0, "overlap_warning": None,
        }

    monkeypatch.setattr(bk, "_top_specialties", _top_specialties)
    monkeypatch.setattr(bk, "_load_doctor", _load_doctor)
    monkeypatch.setattr(bk, "_resolve_patient_name", _name)
    monkeypatch.setattr(aria_service, "search_doctors_for_aria", _search)
    monkeypatch.setattr(aria_service, "list_available_dates_for_aria", _dates)
    monkeypatch.setattr(aria_service, "list_slots_for_aria", _slots)
    monkeypatch.setattr(aria_service, "book_via_aria", _book)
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
    assert req.patient_phone == wa
    assert req.patient_name == "Ravi"  # zero-typing name from the WhatsApp profile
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
    assert backend["opd_booked"]["patient_phone"] == wa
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
