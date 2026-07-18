"""Tests for the Aria-on-WhatsApp conversational adapter (Phase 4).

Covers the bug-avoidance contracts called out in the adapter's module
docstring (exact-fallback-safe consent buttons, canned-consent-prompt
detection), the ``_aware()`` timezone fix, the 24h session-window gate, the
Redis-backed conversation-history cache, doctor-list List Message rendering,
the Front-Desk hand-off broadcast, and the full three-way claim chain through
the webhook (Aria only answers once Phase 2 identity and Phase 3 no-show
handling have both declined the message).

No OpenAI key is configured in the test environment, so every Aria turn
exercises the deterministic keyword-classifier / offline-stub path in
``app/aria/nodes.py`` — the same offline-first contract ``test_aria.py``
already relies on for the web channel. Outbound sends are exercised
end-to-end except for the actual Graph API call, monkeypatched at
``whatsapp_service._post_to_graph`` — the same network-avoidance strategy
``test_whatsapp_noshow.py`` uses.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from datetime import datetime, timedelta, timezone
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.aria import prompts
from app.config import settings as app_settings
from app.dependencies import settings as dep_settings
from app.models.doctor import Doctor
from app.models.hospital import Hospital
from app.models.notification import Notification, NotificationEventType
from app.models.patient import Patient
from app.models.specialty import Specialty
from app.models.user import User, UserRole
from app.models.whatsapp_link import WhatsAppLink
from app.models.whatsapp_message import WhatsAppDirection, WhatsAppMessage
from app.schemas.aria import AriaHistoryTurn
from app.services import whatsapp_aria_service, whatsapp_service

_APP_SECRET = "test_whatsapp_app_secret"


@pytest.fixture(autouse=True)
def _whatsapp_settings(monkeypatch: pytest.MonkeyPatch) -> None:
    """Configure the webhook app secret so signed test requests verify."""
    monkeypatch.setattr(dep_settings, "WHATSAPP_APP_SECRET", _APP_SECRET, raising=False)


@pytest.fixture(autouse=True)
def _mock_graph_send(monkeypatch: pytest.MonkeyPatch) -> None:
    """Avoid real network calls: every outbound send "succeeds" against a fake Graph API."""

    async def _fake_post_to_graph(payload: dict) -> dict:
        return {"messages": [{"id": f"wamid.mock.{uuid.uuid4().hex}"}]}

    monkeypatch.setattr(whatsapp_service, "_post_to_graph", _fake_post_to_graph)


def _signed_body(payload: dict) -> tuple[bytes, dict[str, str]]:
    body = json.dumps(payload).encode("utf-8")
    digest = hmac.new(_APP_SECRET.encode("utf-8"), body, hashlib.sha256).hexdigest()
    return body, {"X-Hub-Signature-256": f"sha256={digest}", "Content-Type": "application/json"}


def _inbound_text_payload(message_id: str, wa_id: str, text: str) -> dict:
    return {
        "object": "whatsapp_business_account",
        "entry": [
            {
                "id": "WABA_ID",
                "changes": [
                    {
                        "field": "messages",
                        "value": {
                            "messaging_product": "whatsapp",
                            "contacts": [{"wa_id": wa_id}],
                            "messages": [
                                {
                                    "id": message_id,
                                    "from": wa_id,
                                    "timestamp": "1700000000",
                                    "type": "text",
                                    "text": {"body": text},
                                }
                            ],
                        },
                    }
                ],
            }
        ],
    }


async def _outbound_messages(db: AsyncSession, wa_id: str) -> list[WhatsAppMessage]:
    rows = (
        await db.execute(
            select(WhatsAppMessage)
            .where(
                WhatsAppMessage.wa_id == wa_id,
                WhatsAppMessage.direction == WhatsAppDirection.outbound.value,
            )
            .order_by(WhatsAppMessage.created_at)
        )
    ).scalars().all()
    return list(rows)


@pytest.fixture
async def cardiology_kanpur_doctor(db: AsyncSession) -> Doctor:
    """A doctor matching ``doctor_lookup``'s real ``"cardiology"``/``"Kanpur"``
    keyword tables.

    The shared ``specialty``/``hospital`` fixtures in ``conftest.py`` use a
    test-only slug (``"cardiology-test"``) that never matches
    ``doctor_lookup``'s live keyword-to-slug table, so this adapter's own
    doctor-search tests need a fixture with the real slug/city instead.
    """
    hospital = Hospital(
        name_en="Regency Cardiac Centre",
        name_hi="रीजेंसी कार्डियक सेंटर",
        slug="regency-cardiac-centre",
        city="Kanpur",
        phone="0512-1111111",
        emergency_phone="9228052805",
        total_beds=50,
        icu_beds=5,
        nabh_accredited=True,
        established_year=2005,
    )
    db.add(hospital)
    await db.flush()

    specialty = Specialty(name_en="Cardiology", name_hi="हृदय रोग", slug="cardiology", sort_order=1)
    db.add(specialty)
    await db.flush()

    doctor = Doctor(
        specialty_id=specialty.id,
        hospital_id=hospital.id,
        full_name="Dr. Aria Cardiologist",
        qualification="MD, DM (Cardiology)",
        experience_years=15,
        photo_initials="AC",
        consultation_fee_inr=800,
        available_days=["Mon", "Tue", "Wed"],
        languages=["Hindi", "English"],
        rating=Decimal("4.8"),
        total_reviews=200,
        is_active=True,
    )
    db.add(doctor)
    await db.flush()
    return doctor


# ── Consent-button exact-fallback-safety (the named bug-avoidance contract) ─


def test_consent_buttons_english_are_single_word() -> None:
    assert whatsapp_aria_service._consent_buttons("en") == [
        {"id": "consent_yes", "title": "Yes"},
        {"id": "consent_no", "title": "No"},
    ]


def test_consent_buttons_hindi_are_single_word() -> None:
    assert whatsapp_aria_service._consent_buttons("hi") == [
        {"id": "consent_yes", "title": "हाँ"},
        {"id": "consent_no", "title": "नहीं"},
    ]


def test_consent_buttons_every_title_is_an_exact_keyword_fallback_member() -> None:
    """Regression guard for the bug the module docstring calls out: a
    bilingual ``"Yes / हाँ"``-style title would silently fail
    ``classify_intent_node``'s exact lowercase-membership test."""
    exact_fallback_members = {"yes", "no", "haan", "nahi", "हाँ", "नहीं", "ok", "agree", "decline"}
    for lang in ("en", "hi"):
        for button in whatsapp_aria_service._consent_buttons(lang):
            assert button["title"].lower() in exact_fallback_members


# ── Canned consent-prompt detection ─────────────────────────────────────────


def test_is_consent_prompt_matches_canned_template_exactly() -> None:
    assert whatsapp_aria_service._is_consent_prompt(
        prompts.template(prompts.CONSENT_TEMPLATES, "en"), "en"
    )
    assert whatsapp_aria_service._is_consent_prompt(
        prompts.template(prompts.CONSENT_TEMPLATES, "hi"), "hi"
    )


def test_is_consent_prompt_false_for_an_ordinary_reply() -> None:
    assert not whatsapp_aria_service._is_consent_prompt("Our OPD opens at 9am.", "en")


# ── PII redaction / hashing helpers ─────────────────────────────────────────


def test_redact_keeps_only_last_4_digits() -> None:
    assert whatsapp_aria_service._redact("919812340099") == "...0099"


def test_redact_short_or_empty_is_fully_masked() -> None:
    assert whatsapp_aria_service._redact("123") == "***"
    assert whatsapp_aria_service._redact("") == "***"


def test_wa_hash_is_deterministic_and_distinct_per_number() -> None:
    a1 = whatsapp_aria_service._wa_hash("919812340001")
    a2 = whatsapp_aria_service._wa_hash("919812340001")
    b = whatsapp_aria_service._wa_hash("919812340002")
    assert a1 == a2
    assert a1 != b


def test_session_id_is_a_32_char_prefix_of_the_wa_hash() -> None:
    wa_id = "919812340003"
    session_id = whatsapp_aria_service._session_id(wa_id)
    assert session_id == whatsapp_aria_service._wa_hash(wa_id)[:32]
    assert len(session_id) == 32


# ── _aware() timezone normalisation ──────────────────────────────────────────


def test_aware_stamps_naive_datetime_as_utc() -> None:
    naive = datetime(2026, 1, 1, 12, 0, 0)
    result = whatsapp_aria_service._aware(naive)
    assert result is not None
    assert result.tzinfo is timezone.utc


def test_aware_leaves_tz_aware_datetime_unchanged() -> None:
    aware = datetime(2026, 1, 1, 12, 0, 0, tzinfo=timezone.utc)
    assert whatsapp_aria_service._aware(aware) == aware


def test_aware_passes_through_none() -> None:
    assert whatsapp_aria_service._aware(None) is None


# ── 24h session-window check ────────────────────────────────────────────────


async def test_session_window_open_true_for_recent_inbound(db: AsyncSession) -> None:
    wa_id = "919812341001"
    db.add(
        WhatsAppMessage(
            wa_id=wa_id,
            direction=WhatsAppDirection.inbound.value,
            message_type="text",
            status="received",
            body_text="hi",
        )
    )
    await db.flush()

    assert await whatsapp_aria_service._session_window_open(db, wa_id) is True


async def test_session_window_open_false_with_no_inbound_history(db: AsyncSession) -> None:
    assert await whatsapp_aria_service._session_window_open(db, "919812341002") is False


async def test_session_window_open_false_when_last_inbound_too_old(db: AsyncSession) -> None:
    wa_id = "919812341003"
    db.add(
        WhatsAppMessage(
            wa_id=wa_id,
            direction=WhatsAppDirection.inbound.value,
            message_type="text",
            status="received",
            body_text="hi",
            created_at=datetime.now(timezone.utc) - timedelta(hours=25),
        )
    )
    await db.flush()

    assert await whatsapp_aria_service._session_window_open(db, wa_id) is False


# ── Conversation history cache (Redis, short TTL) ───────────────────────────


async def test_history_round_trips_through_redis(fake_redis) -> None:
    wa_id = "919812341010"
    history = [
        AriaHistoryTurn(role="user", content="hello"),
        AriaHistoryTurn(role="assistant", content="hi there"),
    ]
    await whatsapp_aria_service._save_history(fake_redis, wa_id, history)

    loaded = await whatsapp_aria_service._load_history(fake_redis, wa_id)
    assert [t.model_dump() for t in loaded] == [t.model_dump() for t in history]


async def test_history_is_trimmed_to_max_turns(fake_redis) -> None:
    wa_id = "919812341011"
    history = [AriaHistoryTurn(role="user", content=f"turn {i}") for i in range(20)]
    await whatsapp_aria_service._save_history(fake_redis, wa_id, history)

    loaded = await whatsapp_aria_service._load_history(fake_redis, wa_id)
    assert len(loaded) == app_settings.WHATSAPP_ARIA_MAX_HISTORY_TURNS
    assert loaded[-1].content == "turn 19"


async def test_load_history_empty_when_nothing_cached(fake_redis) -> None:
    assert await whatsapp_aria_service._load_history(fake_redis, "919812341012") == []


async def test_load_history_returns_empty_on_malformed_json(fake_redis) -> None:
    wa_id = "919812341013"
    await fake_redis.setex(whatsapp_aria_service._history_key(wa_id), 60, "{not json")
    assert await whatsapp_aria_service._load_history(fake_redis, wa_id) == []


# ── Doctor-list rows ─────────────────────────────────────────────────────────


async def test_doctor_list_rows_none_for_a_non_search_message(db: AsyncSession) -> None:
    assert await whatsapp_aria_service._doctor_list_rows(db, "What are your OPD timings?") is None


async def test_doctor_list_rows_for_a_matching_search(
    db: AsyncSession, cardiology_kanpur_doctor: Doctor
) -> None:
    rows = await whatsapp_aria_service._doctor_list_rows(db, "I need a cardiologist in Kanpur")
    assert rows is not None
    assert len(rows) == 1
    # Row ids are now tap-to-book actions (Phase 7): ``bk:doc:<doctor_id>`` so
    # tapping a doctor launches the booking flow at the date step.
    assert rows[0]["id"] == f"bk:doc:{cardiology_kanpur_doctor.id}"
    assert cardiology_kanpur_doctor.full_name in rows[0]["title"]


# ── Front-Desk hand-off ──────────────────────────────────────────────────────


async def test_patient_label_unregistered_contact(db: AsyncSession) -> None:
    label = await whatsapp_aria_service._patient_label(db, "919812341099")
    assert label == "An unregistered WhatsApp contact"


async def test_patient_label_known_patient(db: AsyncSession) -> None:
    patient = Patient(full_name="Aria Test Patient", ai_health_score=70, ai_score_delta=0)
    db.add(patient)
    await db.flush()
    wa_id = "919812341098"
    db.add(WhatsAppLink(wa_id=wa_id, patient_id=patient.id, link_method="auto_verified_phone"))
    await db.flush()

    label = await whatsapp_aria_service._patient_label(db, wa_id)
    assert label == "Aria Test Patient"


async def test_notify_front_desk_broadcasts_to_every_front_desk_user(db: AsyncSession) -> None:
    fd1 = User(mobile="9900000101", role=UserRole.front_desk, is_active=True)
    fd2 = User(mobile="9900000102", role=UserRole.front_desk, is_active=True)
    other = User(mobile="9900000103", role=UserRole.doctor, is_active=True)
    db.add_all([fd1, fd2, other])
    await db.flush()

    wa_id = "919812341097"
    await whatsapp_aria_service._notify_front_desk(db, wa_id, "I have chest pain and need help")
    await db.commit()

    notifs = (
        await db.execute(
            select(Notification).where(
                Notification.event_type == NotificationEventType.whatsapp_aria_handoff
            )
        )
    ).scalars().all()
    assert {n.user_id for n in notifs} == {fd1.id, fd2.id}
    for n in notifs:
        assert n.action_url == "/frontdesk"
        assert "chest pain" in n.message_en


# ── Full claim-chain integration through the webhook ────────────────────────


async def test_webhook_generic_faq_gets_a_text_reply_from_aria(client, db: AsyncSession) -> None:
    wa_id = "919812342001"
    body, headers = _signed_body(
        _inbound_text_payload(f"wamid.{uuid.uuid4().hex}", wa_id, "What are your OPD timings?")
    )
    r = await client.post("/api/whatsapp/webhook", content=body, headers=headers)
    assert r.status_code == 200

    outbound = await _outbound_messages(db, wa_id)
    assert len(outbound) == 1
    assert outbound[0].message_type == "text"
    assert outbound[0].body_text


async def test_webhook_greeting_gets_fixed_branded_message(client, db: AsyncSession) -> None:
    """A bare greeting returns the fixed WhatsApp welcome — identical for every
    customer, never LLM-generated, with the brand name + support number."""
    wa_id = "919812342010"
    body, headers = _signed_body(
        _inbound_text_payload(f"wamid.{uuid.uuid4().hex}", wa_id, "hi")
    )
    r = await client.post("/api/whatsapp/webhook", content=body, headers=headers)
    assert r.status_code == 200

    outbound = await _outbound_messages(db, wa_id)
    assert len(outbound) == 1
    assert outbound[0].message_type == "text"
    assert outbound[0].body_text == whatsapp_aria_service._WHATSAPP_GREETING["en"]
    # brand + support number must be present
    assert "Regency Healthcare" in outbound[0].body_text
    assert "92 2805 2805" in outbound[0].body_text


def test_first_name_skips_placeholder_and_blank_names() -> None:
    """Auto-created guests are "Patient 1234" — greeting them as "Hi Patient!"
    is worse than the generic welcome, so placeholders resolve to None."""
    assert whatsapp_aria_service._first_name("Sunita Sharma") == "Sunita"
    assert whatsapp_aria_service._first_name("Patient 4521") is None
    assert whatsapp_aria_service._first_name("  ") is None
    assert whatsapp_aria_service._first_name(None) is None


async def test_webhook_greeting_personalised_for_linked_patient(
    client, db: AsyncSession, cardiology_kanpur_doctor: Doctor
) -> None:
    """A number linked to a Patient (Phase 2) gets the recognised welcome —
    greeted by first name, with their next upcoming visit surfaced."""
    from datetime import time as time_cls

    from app.models.appointment import Appointment, AppointmentStatus, AppointmentType

    patient = Patient(full_name="Sunita Sharma", ai_health_score=70, ai_score_delta=0)
    db.add(patient)
    await db.flush()
    wa_id = "919812342020"
    db.add(WhatsAppLink(wa_id=wa_id, patient_id=patient.id, link_method="auto_verified_phone"))
    tomorrow = (datetime.now(timezone.utc) + timedelta(days=1)).date()
    db.add(
        Appointment(
            patient_id=patient.id,
            doctor_id=cardiology_kanpur_doctor.id,
            hospital_id=cardiology_kanpur_doctor.hospital_id,
            type=AppointmentType.teleconsult,
            status=AppointmentStatus.confirmed,
            appointment_date=tomorrow,
            appointment_time=time_cls(16, 0),
        )
    )
    await db.commit()

    body, headers = _signed_body(
        _inbound_text_payload(f"wamid.{uuid.uuid4().hex}", wa_id, "hi")
    )
    r = await client.post("/api/whatsapp/webhook", content=body, headers=headers)
    assert r.status_code == 200

    outbound = await _outbound_messages(db, wa_id)
    assert len(outbound) == 1
    text = outbound[0].body_text
    assert "Sunita" in text
    assert "Sunita Sharma" not in text  # first name only — DPDP minimisation
    assert cardiology_kanpur_doctor.full_name in text  # next-visit line
    assert str(tomorrow) in text


async def test_webhook_greeting_lists_all_upcoming_appointments(
    client, db: AsyncSession, cardiology_kanpur_doctor: Doctor
) -> None:
    """A verified patient with bookings across multiple doctors sees every
    doctor in the greeting block, not just the next visit."""
    from datetime import time as time_cls

    from app.models.appointment import Appointment, AppointmentStatus, AppointmentType

    second_doctor = Doctor(
        specialty_id=cardiology_kanpur_doctor.specialty_id,
        hospital_id=cardiology_kanpur_doctor.hospital_id,
        full_name="Dr. Second Opinion",
        qualification="MD",
        experience_years=10,
        photo_initials="SO",
        consultation_fee_inr=600,
        available_days=["Mon"],
        languages=["Hindi"],
        rating=Decimal("4.5"),
        total_reviews=50,
        is_active=True,
    )
    patient = Patient(full_name="Meena Gupta", ai_health_score=70, ai_score_delta=0)
    db.add_all([second_doctor, patient])
    await db.flush()
    wa_id = "919812342022"
    db.add(WhatsAppLink(wa_id=wa_id, patient_id=patient.id, link_method="auto_verified_phone"))
    base = datetime.now(timezone.utc)
    for offset, doc in ((1, cardiology_kanpur_doctor), (3, second_doctor)):
        db.add(
            Appointment(
                patient_id=patient.id,
                doctor_id=doc.id,
                hospital_id=doc.hospital_id,
                type=AppointmentType.teleconsult,
                status=AppointmentStatus.confirmed,
                appointment_date=(base + timedelta(days=offset)).date(),
                appointment_time=time_cls(10, 0),
            )
        )
    await db.commit()

    body, headers = _signed_body(
        _inbound_text_payload(f"wamid.{uuid.uuid4().hex}", wa_id, "hi")
    )
    r = await client.post("/api/whatsapp/webhook", content=body, headers=headers)
    assert r.status_code == 200

    outbound = await _outbound_messages(db, wa_id)
    assert len(outbound) == 1
    text = outbound[0].body_text
    assert "Meena" in text
    assert cardiology_kanpur_doctor.full_name in text
    assert "Dr. Second Opinion" in text  # every doctor, not just the next one


async def test_webhook_greeting_stays_generic_for_placeholder_named_patient(
    client, db: AsyncSession
) -> None:
    """A linked guest whose record still carries the auto-generated
    "Patient NNNN" name gets the plain branded welcome, not "Hi Patient!"."""
    patient = Patient(full_name="Patient 2020", ai_health_score=70, ai_score_delta=0)
    db.add(patient)
    await db.flush()
    wa_id = "919812342021"
    db.add(WhatsAppLink(wa_id=wa_id, patient_id=patient.id, link_method="auto_verified_phone"))
    await db.commit()

    body, headers = _signed_body(
        _inbound_text_payload(f"wamid.{uuid.uuid4().hex}", wa_id, "hi")
    )
    r = await client.post("/api/whatsapp/webhook", content=body, headers=headers)
    assert r.status_code == 200

    outbound = await _outbound_messages(db, wa_id)
    assert len(outbound) == 1
    assert outbound[0].body_text == whatsapp_aria_service._WHATSAPP_GREETING["en"]


def test_generate_node_addresses_identified_patient_by_name(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """When the channel identified the patient, the generate node appends the
    KNOWN_PATIENT_HINT (with the name) to the system prompt; anonymous
    sessions get no PATIENT block at all."""
    from types import SimpleNamespace

    from langchain_core.messages import HumanMessage

    from app.aria import nodes

    captured: dict = {}

    class _FakeCompletions:
        def create(self, **kwargs):
            captured["messages"] = kwargs["messages"]
            return SimpleNamespace(
                choices=[SimpleNamespace(message=SimpleNamespace(content="ok"))]
            )

    fake_client = SimpleNamespace(chat=SimpleNamespace(completions=_FakeCompletions()))
    monkeypatch.setattr(nodes, "_openai_client", lambda: fake_client)

    base_state = {
        "messages": [HumanMessage("what are the OPD timings?")],
        "language": "en",
        "channel": "whatsapp",
        "retrieved_context": "",
        "doctor_results": "",
    }

    nodes.generate_response_node({**base_state, "customer_name": "Sunita"})
    system = captured["messages"][0]["content"]
    assert "Sunita" in system

    nodes.generate_response_node({**base_state, "customer_name": None})
    system = captured["messages"][0]["content"]
    assert "PATIENT:" not in system


async def test_webhook_other_hospital_question_gets_scope_guard(
    client, db: AsyncSession
) -> None:
    """A non-trigger mention of another hospital falls through to the Aria
    graph, whose classifier guard forces ``off_scope`` — the reply is the
    fixed SCOPE_GUARD redirect, never generated content about that facility."""
    wa_id = "919812342023"
    body, headers = _signed_body(
        _inbound_text_payload(
            f"wamid.{uuid.uuid4().hex}", wa_id, "which is better, apollo or regency?"
        )
    )
    r = await client.post("/api/whatsapp/webhook", content=body, headers=headers)
    assert r.status_code == 200

    outbound = await _outbound_messages(db, wa_id)
    assert len(outbound) == 1
    assert outbound[0].body_text in (
        prompts.template(prompts.SCOPE_GUARD, "en"),
        prompts.template(prompts.SCOPE_GUARD, "hi"),
    )


async def test_webhook_book_at_other_hospital_gets_scope_guard(
    client, db: AsyncSession
) -> None:
    """The reported bug end-to-end: "book appointment with appolo hospital"
    must NOT start the booking flow (no specialty picker) — it gets the
    booking stage's own scope redirect."""
    from app.services import whatsapp_booking_service

    wa_id = "919812342024"
    body, headers = _signed_body(
        _inbound_text_payload(
            f"wamid.{uuid.uuid4().hex}", wa_id, "book appointment with appolo hospital"
        )
    )
    r = await client.post("/api/whatsapp/webhook", content=body, headers=headers)
    assert r.status_code == 200

    outbound = await _outbound_messages(db, wa_id)
    assert len(outbound) == 1
    assert outbound[0].message_type == "text"  # a card, not an interactive picker
    assert outbound[0].body_text in (
        whatsapp_booking_service._COPY["en"]["off_scope_facility"],
        whatsapp_booking_service._COPY["hi"]["off_scope_facility"],
    )


async def test_webhook_book_appointment_launches_button_booking_flow(
    client, db: AsyncSession, cardiology_kanpur_doctor: Doctor
) -> None:
    """A "book appointment" message from a *registered* number starts the
    tap-only booking flow (Phase 7) — the ``whatsapp_booking_service`` claims
    it before Aria and replies with the specialty picker (the number's single
    patient is auto-selected by the identity gate). Its own Confirm step is
    the DPDP gate, superseding the old free-text consent prompt for
    appointment intents.
    """
    wa_id = "919812342002"
    user = User(mobile="9812342002", role=UserRole.patient, is_active=True)
    db.add(user)
    await db.flush()
    db.add(Patient(user_id=user.id, full_name="Ravi Kumar", ai_health_score=75, ai_score_delta=0))
    await db.commit()

    text = "I want to book an appointment"
    body, headers = _signed_body(_inbound_text_payload(f"wamid.{uuid.uuid4().hex}", wa_id, text))
    r = await client.post("/api/whatsapp/webhook", content=body, headers=headers)
    assert r.status_code == 200

    outbound = await _outbound_messages(db, wa_id)
    assert len(outbound) == 1
    sent = outbound[0]
    assert sent.message_type == "interactive"
    rows = sent.raw_payload["interactive"]["action"]["sections"][0]["rows"]
    # Specialty picker — every row is a namespaced booking action.
    assert rows and all(row["id"].startswith("bk:spec:") for row in rows)


async def test_webhook_first_time_booker_gets_onboarding_not_specialty(
    client, db: AsyncSession, cardiology_kanpur_doctor: Doctor
) -> None:
    """A number with NO registered patient must be onboarded before booking:
    the first reply is the registration name prompt (the phone itself is
    captured from the wa_id, never asked)."""
    from app.services import whatsapp_booking_service

    wa_id = "919812342045"
    body, headers = _signed_body(
        _inbound_text_payload(f"wamid.{uuid.uuid4().hex}", wa_id, "I want to book an appointment")
    )
    r = await client.post("/api/whatsapp/webhook", content=body, headers=headers)
    assert r.status_code == 200

    outbound = await _outbound_messages(db, wa_id)
    assert len(outbound) == 1
    assert outbound[0].body_text in (
        whatsapp_booking_service._COPY["en"]["reg_name_prompt"],
        whatsapp_booking_service._COPY["hi"]["reg_name_prompt"],
    )


async def test_webhook_doctor_search_renders_an_interactive_list(
    client, db: AsyncSession, cardiology_kanpur_doctor: Doctor, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Doctor searches render the deterministic card: bold doctor name +
    fixed emoji anchors in the body, tappable rows below — and the LLM is
    never invoked (the card is fixed copy, not generated prose)."""
    from app.services import aria_service

    async def _must_not_run(request):
        raise AssertionError("doctor-search fast path must not call the LLM graph")

    monkeypatch.setattr(aria_service, "run_chat", _must_not_run)

    wa_id = "919812342003"
    body, headers = _signed_body(
        _inbound_text_payload(f"wamid.{uuid.uuid4().hex}", wa_id, "I need a cardiologist in Kanpur")
    )
    r = await client.post("/api/whatsapp/webhook", content=body, headers=headers)
    assert r.status_code == 200

    outbound = await _outbound_messages(db, wa_id)
    assert len(outbound) == 1
    sent = outbound[0]
    assert sent.message_type == "interactive"
    rows = sent.raw_payload["interactive"]["action"]["sections"][0]["rows"]
    assert any(cardiology_kanpur_doctor.full_name in row["title"] for row in rows)
    # Presentation contract: bold name, hospital/rating/fee anchors, CTA.
    assert f"*{cardiology_kanpur_doctor.full_name}*" in sent.body_text
    assert "🏥" in sent.body_text and "⭐" in sent.body_text and "💰" in sent.body_text
    assert "👨‍⚕️" in sent.body_text  # title anchor


def test_doctor_card_body_formats_every_doctor() -> None:
    from types import SimpleNamespace

    docs = [
        SimpleNamespace(
            id=uuid.uuid4(), full_name=f"Dr. Ortho {i}", specialty="Orthopaedics",
            hospital="Regency Kanpur", city="Kanpur", consultation_fee=700,
            rating=4.7, languages=["Hindi"],
        )
        for i in range(7)
    ]
    card = whatsapp_aria_service._doctor_card_body(docs, "en")
    assert card.splitlines()[0] == "👨‍⚕️ *Orthopaedics — our specialists* (7)"
    for i in range(whatsapp_aria_service._DOCTOR_CARD_MAX):
        assert f"*Dr. Ortho {i}*" in card
    assert "…and 2 more in the list below" in card
    assert "👇 Tap *View doctors*" in card
    assert len(card) <= 1024  # Meta's interactive-body hard limit


# ── FAQ answer cache ────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "text, expected",
    [
        ("what are the visiting hours at regency", True),
        ("regency lucknow me parking hai kya", True),
        ("ok", False),                              # too short
        ("what about lucknow?", False),             # context-dependent
        ("my number is 9876543210", False),         # digits → PII guard
        ("thanks", False),
    ],
)
def test_faq_cache_candidate_heuristics(text: str, expected: bool) -> None:
    assert whatsapp_aria_service._is_faq_cache_candidate(text) is expected


async def test_webhook_faq_answer_is_cached_and_replayed(
    client, db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Second asker of the same info question gets byte-identical copy from
    Redis — the LLM graph runs exactly once."""
    from app.schemas.aria import AriaChatResponse
    from app.services import aria_service

    calls = {"n": 0}

    async def _fake_run_chat(request):
        calls["n"] += 1
        return AriaChatResponse(
            response="🏥 *Visiting hours*\n• 10:00–12:00\n• 17:00–19:00",
            intent="regency_info", language=request.language or "en",
            requires_handoff=False, audio_base64="", session_id=request.session_id,
        )

    monkeypatch.setattr(aria_service, "run_chat", _fake_run_chat)

    question = "what are the visiting hours at regency"
    for wa_id in ("919812342030", "919812342031"):
        body, headers = _signed_body(
            _inbound_text_payload(f"wamid.{uuid.uuid4().hex}", wa_id, question)
        )
        r = await client.post("/api/whatsapp/webhook", content=body, headers=headers)
        assert r.status_code == 200

    assert calls["n"] == 1, "the second asker must be served from the FAQ cache"
    first = await _outbound_messages(db, "919812342030")
    second = await _outbound_messages(db, "919812342031")
    assert first[0].body_text == second[0].body_text  # identical quality


async def test_faq_candidate_turn_runs_without_customer_name(
    client, db: AsyncSession, monkeypatch: pytest.MonkeyPatch
) -> None:
    """A cacheable turn must be generated impersonally — a reply carrying one
    patient's name can never be replayed to another asker (DPDP)."""
    from app.schemas.aria import AriaChatResponse
    from app.services import aria_service

    captured: dict = {}

    async def _fake_run_chat(request):
        captured["customer_name"] = request.customer_name
        return AriaChatResponse(
            response="info", intent="regency_info", language="en",
            requires_handoff=False, audio_base64="", session_id=request.session_id,
        )

    monkeypatch.setattr(aria_service, "run_chat", _fake_run_chat)

    patient = Patient(full_name="Sunita Sharma", ai_health_score=70, ai_score_delta=0)
    db.add(patient)
    await db.flush()
    wa_id = "919812342032"
    db.add(WhatsAppLink(wa_id=wa_id, patient_id=patient.id, link_method="auto_verified_phone"))
    await db.commit()

    body, headers = _signed_body(
        _inbound_text_payload(
            f"wamid.{uuid.uuid4().hex}", wa_id, "where is the regency gorakhpur branch located"
        )
    )
    r = await client.post("/api/whatsapp/webhook", content=body, headers=headers)
    assert r.status_code == 200
    assert captured["customer_name"] is None


async def test_webhook_emergency_message_triggers_handoff_notification(
    client, db: AsyncSession
) -> None:
    front_desk = User(mobile="9900000201", role=UserRole.front_desk, is_active=True)
    db.add(front_desk)
    await db.flush()

    wa_id = "919812342004"
    body, headers = _signed_body(
        _inbound_text_payload(
            f"wamid.{uuid.uuid4().hex}", wa_id, "Someone is having a heart attack, please help"
        )
    )
    r = await client.post("/api/whatsapp/webhook", content=body, headers=headers)
    assert r.status_code == 200

    outbound = await _outbound_messages(db, wa_id)
    assert len(outbound) == 1
    assert outbound[0].message_type == "text"

    notif = (
        await db.execute(
            select(Notification).where(
                Notification.event_type == NotificationEventType.whatsapp_aria_handoff,
                Notification.user_id == front_desk.id,
            )
        )
    ).scalar_one()
    assert notif.action_url == "/frontdesk"


async def test_webhook_aria_does_not_run_when_noshow_service_already_claimed(
    client, db: AsyncSession, doctor, hospital
) -> None:
    """A pending no-show check's confirm reply is Phase 3's to answer — Aria
    must not also reply to the same inbound message (the claim-chain
    short-circuit in the router's dispatch loop)."""
    from app.models.appointment import Appointment, AppointmentStatus, AppointmentType
    from app.models.whatsapp_noshow_check import WhatsAppNoShowCheck, WhatsAppNoShowStatus

    patient = Patient(full_name="Patient Claimchain", ai_health_score=70, ai_score_delta=0)
    db.add(patient)
    await db.flush()

    wa_id = "919812342005"
    now = datetime.now(timezone.utc)
    appt = Appointment(
        patient_id=patient.id,
        doctor_id=doctor.id,
        hospital_id=hospital.id,
        type=AppointmentType.opd,
        status=AppointmentStatus.waiting,
        appointment_date=(now + timedelta(hours=1)).date(),
        appointment_time=(now + timedelta(hours=1)).time(),
        estimated_visit_time=now + timedelta(hours=1),
    )
    db.add(appt)
    await db.flush()
    db.add(
        WhatsAppNoShowCheck(
            appointment_id=appt.id,
            patient_id=patient.id,
            wa_id=wa_id,
            status=WhatsAppNoShowStatus.sent,
            sent_at=now,
        )
    )
    await db.flush()

    body, headers = _signed_body(_inbound_text_payload(f"wamid.{uuid.uuid4().hex}", wa_id, "yes"))
    r = await client.post("/api/whatsapp/webhook", content=body, headers=headers)
    assert r.status_code == 200

    check = (
        await db.execute(
            select(WhatsAppNoShowCheck).where(WhatsAppNoShowCheck.appointment_id == appt.id)
        )
    ).scalar_one()
    assert check.status == WhatsAppNoShowStatus.confirmed

    # Exactly one outbound message — the no-show confirm ack. A second
    # message here would mean Aria also answered the same inbound text.
    outbound = await _outbound_messages(db, wa_id)
    assert len(outbound) == 1
    assert "confirming" in outbound[0].body_text.lower()


async def test_handle_inbound_chat_noop_when_session_window_closed(
    db: AsyncSession, fake_redis
) -> None:
    """Defensive branch only reachable via a direct call, never via the live
    webhook (``record_inbound`` always runs first there and opens the
    window) — see the adapter module docstring."""
    from app.schemas.whatsapp import WhatsAppInboundMessage, WhatsAppTextBody

    wa_id = "919812342006"
    db.add(
        WhatsAppMessage(
            wa_id=wa_id,
            direction=WhatsAppDirection.inbound.value,
            message_type="text",
            status="received",
            body_text="hi",
            created_at=datetime.now(timezone.utc) - timedelta(hours=25),
        )
    )
    await db.flush()

    message = WhatsAppInboundMessage(
        id=f"wamid.{uuid.uuid4().hex}",
        from_=wa_id,
        type="text",
        text=WhatsAppTextBody(body="hello again"),
    )
    claimed = await whatsapp_aria_service.handle_inbound_chat(db, fake_redis, message)
    assert claimed is False
    assert await _outbound_messages(db, wa_id) == []
