"""Regression tests for mid-call language switching.

From the live calls of 2026-08-31. Two distinct failures, both of which made
Aria look broken to a caller who simply asked to be spoken to in Hindi:

  * "मैं हिंदी में बात करूँगा" was classified as a request to be TRANSFERRED
    to a person (the connect-intent table carried the bare stem "बात कर"), so
    Aria replied — twice — "मैं इस कॉल को किसी और के पास ट्रांसफर नहीं कर
    सकती" and the caller never got Hindi.
  * A request made IN ENGLISH ("Please speak in Hindi") was judged by the
    script it was written in, so the sticky detector read it as English and
    the call stayed in English. The caller could not get back to Hindi at all.
"""

import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import booking_flow as bf  # noqa: E402
import knowledge as kn  # noqa: E402


# ── Detecting the request ───────────────────────────────────────────────────


@pytest.mark.parametrize(
    "text,want",
    [
        # Asked in Hindi (the call that got the transfer refusal).
        ("मैं हिंदी में बात करूँगा", "hi"),
        ("हिंदी में बात करो", "hi"),
        ("हिंदी में जवाब दीजिए", "hi"),
        # Asked in English — the script says English, the request says Hindi.
        ("Please speak in Hindi", "hi"),
        ("Can you switch to Hindi please", "hi"),
        # Naming the language you DON'T follow asks for the other one.
        ("मुझे English नहीं आती", "hi"),
        ("I cannot understand Hindi", "en"),
        # The other direction.
        ("can you speak in English", "en"),
        ("English में बताइए", "en"),
    ],
)
def test_language_requests_are_detected(text, want):
    assert bf.detect_language_request(text) == want


@pytest.mark.parametrize(
    "text",
    [
        "मुझे डॉक्टर से बात करनी है",           # wants a person, not a language
        "मुझे appointment book करना है",
        "सोमवार का token बना दीजिए",
        # Aria's own greeting offers both — a menu, not a request.
        "आप हिंदी या English में बात कर सकते हैं",
    ],
)
def test_non_requests_are_ignored(text):
    assert bf.detect_language_request(text) is None


# ── The transfer-refusal false positive ─────────────────────────────────────


@pytest.mark.parametrize(
    "text",
    ["मैं हिंदी में बात करूँगा", "हिंदी में बात करो", "Please speak in Hindi"],
)
def test_language_request_is_not_a_transfer_request(text):
    """The bug: asking for Hindi was answered with a transfer refusal."""
    assert kn.detect_connect_intent(text) is False


@pytest.mark.parametrize(
    "text",
    ["मुझे डॉक्टर से बात करनी है", "please connect me to the doctor",
     "डॉक्टर से बात करा दीजिए"],
)
def test_real_connect_requests_still_detected(text):
    """Narrowing the table must not lose genuine connect requests."""
    assert kn.detect_connect_intent(text) is True


# ── Interrupting a booking to change language ───────────────────────────────


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "request_text", ["Please speak in Hindi", "मुझे English नहीं आती"]
)
@pytest.mark.parametrize("step", ["doctor", "appt_type", "opd_day", "name", "confirm"])
async def test_language_request_never_answers_the_current_step(request_text, step):
    """Mid-flow this used to be force-fit into whatever was being asked — at
    the name step it would have been stored as the patient's NAME. The flow
    must decline the turn and stay parked so the caller resumes, not restarts.
    """
    flow = bf.BookingFlow(None)
    flow.session.state = step
    flow.session.doctor = {"id": "81a", "full_name": "Dr. Ritu Bajpai"}

    assert await flow.route_turn(request_text) is None
    assert flow.session.state == step, "the flow moved off the step it was on"
