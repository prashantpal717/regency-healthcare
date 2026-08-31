"""Regression tests for doctor-detail questions going unanswered.

From the live call of 2026-08-31 08:59. The caller asked for a urologist, was
offered two doctors, and then asked three times what they actually treat:

    turn 19  ये किस चीज के Dr. ये किस चीज के Dr. हैं?
    turn 23  अरे मुझे पहले यह बताओ यह किस चीज़ का इलाज करते हैं
    turn 25  मैं appointment book करके क्या करूँगा जब मुझे पता ही नहीं होगा
             वो किस चीज़ का इलाज करते हैं

Every one was answered "मैं डॉक्टरों के विशेषीकरण के बारे में जानकारी नहीं दे
सकती" and the caller abandoned the booking. Two separate causes: the
speciality question matched no grounding vocabulary at all, and when two
doctors were on the table with neither named, no facts were attached.

These tests are offline — the paths they cover reach neither the portal nor
the LLM (no search terms, no name query), so they stay fast and hermetic.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import knowledge as kn  # noqa: E402

# The two doctors Aria had just read out — note Dr. Gupta is a NEUROLOGIST,
# which is what the caller was trying to find out.
ON_THE_TABLE = [
    {"id": "4053", "full_name": "Dr. Abhijeet Gupta", "specialty": "Neurology",
     "hospital": "Saral Hospital Kanpur", "city": "Kanpur",
     "consultation_fee": 500, "rating": 4.7, "experience_years": 7},
    {"id": "e639", "full_name": "Dr. Abhijeet Joshi", "specialty": "Urology",
     "hospital": "Saral Hospital Kanpur", "city": "Kanpur",
     "consultation_fee": 600, "rating": 4.7, "experience_years": 7},
]

SPECIALITY_QUESTIONS = [
    "ये किस चीज के Dr. ये किस चीज के Dr. हैं?",
    "अरे मुझे पहले यह बताओ यह किस चीज़ का इलाज करते हैं",
    "इनकी specialise किस चीज़ में है",
    "what kind of doctor is he",
    "which specialty is she in",
]


@pytest.mark.parametrize("text", SPECIALITY_QUESTIONS)
def test_speciality_questions_are_doctor_info(text):
    assert kn.wants_doctor_info(text) is True


@pytest.mark.parametrize("text", SPECIALITY_QUESTIONS)
def test_speciality_questions_are_about_the_doctors(text):
    assert kn._asks_about_doctors(text) is True


@pytest.mark.asyncio
@pytest.mark.parametrize("text", SPECIALITY_QUESTIONS[:2])
async def test_speciality_question_grounds_on_the_doctors_offered(text):
    """Neither doctor is named, so there is no single focus to pick — ground
    on the ones actually on the table rather than on nothing."""
    grounding, source, rows, _ = await kn.get_grounding_detailed(
        text, recent_doctors=ON_THE_TABLE
    )
    assert source == "doctor_search"
    assert grounding is not None
    # The answer the caller could never get: which one is the urologist.
    assert "Neurology" in grounding and "Urology" in grounding
    assert len(rows) == 2


@pytest.mark.asyncio
async def test_experience_question_carries_the_experience():
    """Turn 16 DID have grounding and was still refused — the facts must at
    least be present for the prompt fix to have anything to work with."""
    grounding, source, _, _ = await kn.get_grounding_detailed(
        "थोड़ा इनके experience के बारे में बताएं कैसे doctor हैं ये",
        recent_doctors=ON_THE_TABLE,
    )
    assert source == "doctor_search"
    assert "7 years experience" in grounding
    assert "rating 4.7" in grounding


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "text",
    [
        "मुझे Saral Healthcare के बारे में जानकारी चाहिए",
        "visiting hours के बारे में बताइए",
    ],
)
async def test_non_doctor_questions_do_not_get_doctor_rows(text):
    """'बारे में' alone must not push two doctors' fees at a question that
    named nobody — a hospital question is not a doctor question."""
    grounding, source, _, _ = await kn.get_grounding_detailed(
        text, recent_doctors=ON_THE_TABLE
    )
    assert source != "doctor_search"
    if grounding:
        assert "consultation fee" not in grounding


@pytest.mark.asyncio
@pytest.mark.parametrize("text", SPECIALITY_QUESTIONS[:2])
async def test_speciality_question_midflow_is_not_treated_as_a_pick(text):
    """Asked at the doctor step, this used to be answered "पहले वाले या
    दूसरे?" — the flow force-fitting a question into a choice. It must yield
    the turn to the LLM (which now has the facts) and stay on the same step.
    """
    import booking_flow as bf

    flow = bf.BookingFlow(None)
    flow.recent_doctors = list(ON_THE_TABLE)
    flow.session.state = "doctor"
    flow.session.doctors = list(ON_THE_TABLE)

    assert bf.asks_about_candidate(text) is True
    assert await flow.route_turn(text) is None
    assert flow.session.state == "doctor"


def test_hospital_name_is_not_read_as_a_doctor_name():
    """A doctor search for "Saral Healthcare" found nobody and suppressed the
    KB answer that did exist, so the caller got nothing at all."""
    assert kn.extract_name_query("मुझे Saral Healthcare के बारे में जानकारी चाहिए") is None
    # A real name in the same shape still survives.
    assert kn.extract_name_query("Vijay Reddy ki fees kya hai") == "Vijay Reddy"
