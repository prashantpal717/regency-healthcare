"""Regression tests for booking-flow routing and Devanagari name matching.

Every case here is taken verbatim from the live call of 2026-08-31 09:53
(``5cb4056fd9c171148db1cc342e5c1a8v``), where the caller asked to book with a
gynaecologist and Aria ran an invented date/time interview that booked
nothing. The booking state machine never claimed a single turn of that call.

These are the routing decisions that failed. They are pure — no network, no
LLM — so a regression fails here loudly instead of silently handing a whole
call to the LLM, which is exactly how the original bug hid.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import booking_flow as bf  # noqa: E402
import knowledge as kn  # noqa: E402

# The two Kanpur gynaecologists Aria read out on the call (turn 8), as the
# doctor-search rows the sidecar holds in conversation memory.
DOCTORS = [
    {"id": "88b", "full_name": "Dr. Abhishek Mishra",
     "specialty": "Gynecology", "city": "Kanpur"},
    {"id": "81a", "full_name": "Dr. Ritu Bajpai",
     "specialty": "Gynecology", "city": "Kanpur"},
]

# Verbatim caller utterances from the call.
TURN_7_OPENER = (
    "मुझे स्त्री रोग विशेषज्ञ के साथ appointment book करना है क्या आप मुझे "
    "स्त्री रोग विशेषज्ञ जो कानपुर में उपलब्ध हैं उनके बारे में बता सकते हो"
)
TURN_9_PICK = "डॉक्टर ऋतु वाजपेयी"
TURN_11_AVAILABILITY = (
    "क्या आप मुझे बताएंगे कि Dr. किस किस दिन उपलब्ध रहते हैं मैं उसके basis "
    "पर ही आपको बता पाऊंगा"
)
# The older live bug the deferral guard was originally added for. It must
# keep working: this one really is asking INSTEAD of booking.
DEFERRED_INFO_ASK = (
    "Dr. चौधरी के बारे में विस्तार में जानना चाहता हूँ booking करने से पहले"
)


@pytest.fixture
def flow():
    f = bf.BookingFlow(None)
    f.recent_doctors = list(DOCTORS)
    return f


# ── The opener that broke the call ──────────────────────────────────────────


def test_opener_requests_a_booking():
    """Sanity: the utterance really does carry booking intent."""
    assert bf.detect_booking_intent(TURN_7_OPENER) is True


def test_opener_is_not_treated_as_asking_instead_of_booking(flow):
    """The bug: 'book an appointment AND tell me who's available' was read as
    a pure info question, so the flow declined every turn of the call."""
    assert flow._asks_before_booking(TURN_7_OPENER) is False


def test_info_ask_before_booking_still_defers_to_the_llm(flow):
    """Regression guard for the bug the original blanket check fixed."""
    assert flow._asks_before_booking(DEFERRED_INFO_ASK) is True


def test_named_doctor_question_defers_even_without_a_marker(flow):
    """A question about one specific doctor on the table is the LLM's."""
    assert flow._asks_before_booking("Dr. Ritu Bajpai के बारे में बताइए") is True


@pytest.mark.asyncio
async def test_route_turn_starts_the_flow_on_the_opener(flow, monkeypatch):
    """End of the chain: route_turn must enter the state machine, not
    return None (which is what handed the call to the LLM)."""
    started = {}

    async def fake_start(text):
        started["text"] = text
        return "ok"

    monkeypatch.setattr(flow, "start", fake_start)
    assert await flow.route_turn(TURN_7_OPENER) == "ok"
    assert started["text"] == TURN_7_OPENER


# ── The doctor pick nobody owned ────────────────────────────────────────────


def test_bare_doctor_name_is_recognised_as_a_pick(flow):
    assert flow._is_bare_doctor_pick(TURN_9_PICK) is True


@pytest.mark.parametrize("text", ["पहले वाले", "दूसरे वाले", "Dr Ritu Bajpai"])
def test_other_pick_shapes(flow, text):
    assert flow._is_bare_doctor_pick(text) is True


@pytest.mark.parametrize(
    "text",
    [
        "उनकी fees कितनी है",                 # question about a candidate
        "Dr. Ritu Bajpai के बारे में बताइए",   # profile question
        "मुझे कल का मौसम बताओ",                # unrelated chatter
        "धन्यवाद ऋतु जी",                      # ringing off, not picking
    ],
)
def test_questions_are_not_picks(flow, text):
    assert flow._is_bare_doctor_pick(text) is False


@pytest.mark.asyncio
async def test_route_turn_recovers_the_pick_after_an_llm_turn(flow, monkeypatch):
    """Turn 9: the LLM listed the doctors, the caller named one. That turn
    carries no booking noun+verb, so the flow used to decline it and the LLM
    improvised 'which date and time would you like?'."""
    async def fake_start(text):
        return "entered"

    monkeypatch.setattr(flow, "start", fake_start)
    assert await flow.route_turn(TURN_9_PICK) == "entered"


@pytest.mark.asyncio
async def test_no_recovery_without_doctors_on_the_table(flow):
    """Nothing to pick from → the turn is still the LLM's."""
    flow.recent_doctors = []
    assert await flow.route_turn(TURN_9_PICK) is None


# ── Devanagari name matching ────────────────────────────────────────────────


def test_spoken_name_matches_the_roster_row():
    """The STT wrote वाजपेयी (va) for a roster row spelled Bajpai (ba), and
    ऋतु collapsed to a 1-char skeleton — so the caller's own words scored
    zero against the doctor they had just chosen."""
    match = kn.best_person_match(TURN_9_PICK, DOCTORS)
    assert match is not None and match["full_name"] == "Dr. Ritu Bajpai"


@pytest.mark.parametrize(
    "spoken",
    ["ऋतु वाजपेयी", "ऋतु बाजपेयी", "रितु वाजपेयी", "Dr Ritu Bajpai"],
)
def test_name_spelling_variants_all_match(spoken):
    match = kn.best_person_match(spoken, DOCTORS)
    assert match is not None and match["full_name"] == "Dr. Ritu Bajpai"


def test_same_given_name_still_disambiguated_by_surname():
    """व/ब folding must not make every Ritu the same Ritu."""
    both = DOCTORS + [{"id": "ff2", "full_name": "Dr. Ritu Malhotra"}]
    assert kn.best_person_match("रितु मल्होत्रा", both)["full_name"] == "Dr. Ritu Malhotra"
    assert kn.best_person_match(TURN_9_PICK, both)["full_name"] == "Dr. Ritu Bajpai"


def test_city_word_is_not_read_as_a_name():
    """Guard on the known Kanpur≈Kapoor trap, now that skeletons fold v→b."""
    assert kn.best_person_match("मुझे कानपुर में डॉक्टर चाहिए", DOCTORS) is None


# ── Availability questions ──────────────────────────────────────────────────


def test_which_days_question_routes_to_live_availability():
    """Turn 11 matched no timing keyword, so the live availability lookup
    never ran and Aria said she could not help — while the data sat behind
    /api/aria/booking/available-dates."""
    assert kn.wants_fee_or_timing(TURN_11_AVAILABILITY) is True


@pytest.mark.parametrize(
    "text",
    ["डॉक्टर किन दिनों में उपलब्ध हैं", "which days is the doctor available",
     "Vijay Reddy ki fees kya hai"],
)
def test_other_availability_and_fee_phrasings(text):
    assert kn.wants_fee_or_timing(text) is True


def test_doctor_search_phrasing_does_not_become_a_timing_lookup():
    """'available' alone is search vocabulary — folding it into timing would
    turn every 'who is available' into a per-doctor availability lookup."""
    assert kn.wants_fee_or_timing("कानपुर में कौन कौन से gynecologist available हैं") is False


@pytest.mark.asyncio
async def test_availability_question_mid_flow_is_answered_by_the_flow(flow):
    """At the OPD-vs-tele step the answer depends on the type, so the flow
    says so and re-asks rather than letting the LLM invent days."""
    flow.session.doctor = DOCTORS[1]
    flow.session.state = "appt_type"
    reply = await flow._answer_availability_question(TURN_11_AVAILABILITY)
    assert reply is not None
    assert "OPD" in reply and "tele" in reply.lower()


@pytest.mark.asyncio
async def test_non_availability_turn_is_left_to_the_step_handler(flow):
    flow.session.doctor = DOCTORS[1]
    flow.session.state = "appt_type"
    assert await flow._answer_availability_question("OPD") is None


@pytest.mark.asyncio
@pytest.mark.parametrize("answer", ["सोमवार को सुबह के समय", "मंगलवार 10 बजे"])
async def test_day_answer_carrying_a_timing_word_is_not_intercepted(flow, answer):
    """'सोमवार को सुबह के समय' matches the timing vocabulary but ANSWERS the
    day question — intercepting it would re-offer the same days forever."""
    flow.session.doctor = DOCTORS[1]
    flow.session.state = "opd_day"
    assert await flow._answer_availability_question(answer) is None
