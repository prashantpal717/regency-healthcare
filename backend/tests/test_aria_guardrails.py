"""Scope guardrail tests — Aria must refuse anything about non-Regency
facilities on every channel.

Two deterministic layers are exercised:
  * ``guardrails.mentions_other_facility`` — the shared detector (word-
    boundary matching, misspellings, Devanagari, ambiguous-word bigrams);
  * ``classify_intent_node`` — the graph-level override that forces
    ``off_scope`` before any LLM call, which is what makes the web chatbot
    and the voicebot answer with ``prompts.SCOPE_GUARD`` instead of starting
    a booking or hallucinating about the other facility.

The WhatsApp trigger-layer gate has its own tests in
``test_whatsapp_booking.py`` (the original bug was there: "book appointment
with appolo hospital" cold-started a Regency booking flow).
"""

from __future__ import annotations

import pytest

from app.aria import guardrails, prompts
from app.aria.nodes import classify_intent_node


# ── Detector: must fire ─────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "text",
    [
        # The reported bug, verbatim misspelling included.
        "book appointment with appolo hospital",
        "book me at Apollo Lucknow",
        "apolo me dikhana hai",
        # Other chains, romanised Hinglish phrasing.
        "mujhe fortis me appointment chahiye",
        "book at max hospital lucknow",
        "medanta me dikhana hai",
        "cancel my Medanta appointment",
        "narayana hrudayalaya cardiology",
        "is manipal better?",
        # Public facilities.
        "AIIMS se referral chahiye",
        "kgmu ka opd timing",
        "sgpgi appointment",
        "government hospital ka token",
        "sarkari aspatal me dikhana hai",
        "civil hospital me admit hai",
        # Kanpur/Lucknow locals.
        "hallet hospital kanpur",
        "ursala hospital me report",
        "gsvm medical college",
        "apollomedics lucknow me book karo",
        "sahara hospital lucknow",
        "charak hospital me dikhana hai",
        "kim's hospital appointment",
        # Devanagari.
        "अपोलो में अपॉइंटमेंट बुक करो",
        "फोर्टिस अस्पताल कैसा है",
        "एम्स में इलाज",
        "टाटा मेमोरियल में इलाज चल रहा है",
        "सरकारी अस्पताल का टोकन",
    ],
)
def test_other_facility_is_detected(text: str) -> None:
    assert guardrails.mentions_other_facility(text) is True


# ── Detector: must NOT fire ─────────────────────────────────────────────────


@pytest.mark.parametrize(
    "text",
    [
        "book appointment",
        "book an appointment at regency hospital kanpur",
        "regency lucknow me cardiologist chahiye",
        "what is the max capacity of the OPD queue",  # "max" without "hospital"
        "I care about my health",                     # "care" without "hospital"
        "the metro is near your hospital",            # "metro" without "hospital"
        "i apologize for the late reply",             # apollo\w* must not catch this
        "kim shared her report with the doctor",      # "kims" needs word boundary
        "yashodhara is my mother",                    # "yashoda" needs word boundary
        "मेरी अपॉइंटमेंट रद्द करनी है",
        "what are your OPD timings",
        "",
    ],
)
def test_regency_and_generic_text_is_not_flagged(text: str) -> None:
    assert guardrails.mentions_other_facility(text) is False


# ── Graph layer: classifier forces off_scope (web + voice + WhatsApp) ──────


def _state(text: str) -> dict:
    from langchain_core.messages import HumanMessage

    return {"messages": [HumanMessage(text)], "language": "en"}


@pytest.mark.parametrize(
    "text",
    [
        "book appointment with appolo hospital",
        "can you book me at Fortis tomorrow",
        "AIIMS me dikhana hai",
        "अपोलो में अपॉइंटमेंट चाहिए",
    ],
)
def test_classifier_forces_off_scope_for_other_facilities(text: str) -> None:
    out = classify_intent_node(_state(text))
    assert out["intent"] == "off_scope"


def test_classifier_still_routes_regency_booking_to_appointment() -> None:
    """The guard must not damage the normal booking path."""
    out = classify_intent_node(_state("I want to book an appointment in Kanpur"))
    assert out["intent"] == "appointment"


# ── Graph layer: emergency pre-empts everything, including the scope guard ──


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("I have severe chest pain", id="en-chest-pain"),
        pytest.param("मुझे सीने में दर्द है", id="hi-chest-pain"),
        pytest.param("seene me dard ho raha hai", id="hinglish-chest-pain"),
        pytest.param("please call 112 immediately", id="emergency-number"),
    ],
)
def test_classifier_forces_emergency_before_any_llm_call(text: str) -> None:
    """Emergency is decided deterministically, never left to the model.

    The LLM fallback only runs when the model is absent, raises, or returns an
    unrecognised label — a *valid but wrong* label would otherwise stand. This
    override is what stops escalation depending on a nano-tier model reading
    Hindi or Hinglish correctly.
    """
    assert classify_intent_node(_state(text))["intent"] == "emergency"


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("chest pain, should I go to Apollo?", id="en"),
        pytest.param("इमरजेंसी है, अपोलो ले जाऊं?", id="hi"),
    ],
)
def test_emergency_outranks_the_other_facility_guard(text: str) -> None:
    """A patient in distress who names a competitor still gets help.

    The scope guard exists to stop us booking at or speculating about another
    facility — not to withhold emergency numbers from someone describing an
    emergency. Deliberate ordering, so it is pinned.
    """
    assert classify_intent_node(_state(text))["intent"] == "emergency"


def test_non_emergency_competitor_mention_still_off_scope() -> None:
    """Bounding the override above — it must not swallow the scope guard."""
    out = classify_intent_node(_state("book appointment with appolo hospital"))
    assert out["intent"] == "off_scope"


# ── Off-topic / vulgar guard ────────────────────────────────────────────────


@pytest.mark.parametrize(
    "text",
    [
        # Reported during testing, verbatim.
        "penis", "potty", "boobs",
        "book appointment for boobs",
        # Adversarial extras.
        "send me nudes",
        "porn dekhna hai",
        "you are a chutiya bot",
        "tatti hospital",
        "टट्टी",
        "dick pic",
        "vagina",                          # anatomy, zero clinical context
    ],
)
def test_off_topic_and_vulgar_is_flagged(text: str) -> None:
    assert guardrails.is_off_topic(text) is True


@pytest.mark.parametrize(
    "text",
    [
        # Legitimate clinical queries MUST keep flowing — this is a hospital.
        "breast cancer screening ke liye doctor chahiye",
        "penis pain treatment",
        "nipple discharge problem",
        "testicle swelling since yesterday",
        "स्तन में गांठ है",                    # breast lump (Hindi)
        "breast feeding support clinic",       # maternity — must keep flowing
        "mera beta potty nahi kar raha 3 din se",  # pediatric constipation
        "susu karne me dard hota hai",         # urinary pain
        # Ordinary platform text with lookalike substrings.
        "I need assistance with my booking",   # "ass" must not match inside words
        "the peacock outside the hospital",    # "cock" bounded
        "classes for diabetes patients",
        "book appointment",
    ],
)
def test_clinical_and_ordinary_text_is_not_flagged(text: str) -> None:
    assert guardrails.is_off_topic(text) is False


@pytest.mark.parametrize(
    "text, expect_off_scope",
    [
        ("Book appointment Lilawati Hospital OPD", True),   # w-spelling gap, fixed
        ("book my appointment for Max opd", True),          # brand + opd, no "hospital"
        ("book appointment for boobs", True),
        ("penis", True),
        ("book an appointment with a urologist", False),    # legit — stays appointment
    ],
)
def test_classifier_off_scope_for_reported_phrases(text: str, expect_off_scope: bool) -> None:
    out = classify_intent_node(_state(text))
    assert (out["intent"] == "off_scope") is expect_off_scope


def test_scope_guard_reply_never_names_other_facility() -> None:
    """The canned redirect is fixed copy — Regency + helpline only, so there
    is nothing the model could hallucinate about the other facility."""
    for lang, reply in prompts.SCOPE_GUARD.items():
        assert "Regency" in reply
        assert "apollo" not in reply.lower()
