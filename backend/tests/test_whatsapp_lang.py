"""Tests for per-conversation WhatsApp language (Hindi/Hinglish/English).

Covers the three behaviours the UP use-case needs:
* **Hinglish → Hindi** — Latin-script Hindi ("doctor book karna hai") is
  detected as ``hi`` (``langdetect`` alone mislabels it English).
* **Detect once, then persist** — a Hindi user who later types "ok"/"yes"
  keeps getting Hindi; the language is not re-detected per message.
* **Explicit switch** — "talk in english" / "hindi me baat karo" flips (and
  persists) the preference.

Plus the shared-graph contract: ``detect_language_node`` trusts a *locked*
language instead of re-detecting, so the WhatsApp channel can pin the reply
language for a whole conversation.
"""

from __future__ import annotations

import pytest

from app.aria.nodes import detect_language, detect_language_node
from app.redis_client import _MemoryRedis
from app.services import whatsapp_lang_service as lang


# ── Detection (incl. Hinglish) ──────────────────────────────────────────────


@pytest.mark.parametrize(
    "text, expected",
    [
        ("doctor book karna hai", "hi"),
        ("mujhe cardiologist chahiye kanpur me", "hi"),
        ("नमस्ते डॉक्टर चाहिए", "hi"),
        ("what are your OPD timings", "en"),
        ("hello there how are you", "en"),
        ("", "en"),
    ],
)
def test_detect_language(text: str, expected: str) -> None:
    assert detect_language(text) == expected


# ── Switch detection ────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "text, expected",
    [
        ("talk in english", "en"),
        ("english me baat karo", "en"),
        ("hindi me baat karo", "hi"),
        ("switch to hindi", "hi"),
        ("हिंदी में बात करो", "hi"),
        ("I want an english speaking doctor", None),  # not a switch request
        ("book appointment", None),
    ],
)
def test_detect_switch(text: str, expected) -> None:
    assert lang.detect_switch(text) == expected


# ── Persist-until-switch (the core requirement) ─────────────────────────────


async def test_language_detected_once_then_persisted() -> None:
    redis = _MemoryRedis()
    wa = "919812300001"
    assert await lang.resolve(redis, wa, "doctor chahiye kal ka") == "hi"  # first contact
    assert await lang.resolve(redis, wa, "ok") == "hi"          # would be "en" if re-detected
    assert await lang.resolve(redis, wa, "yes please") == "hi"  # still persisted


async def test_explicit_switch_overrides_and_persists() -> None:
    redis = _MemoryRedis()
    wa = "919812300002"
    assert await lang.resolve(redis, wa, "doctor chahiye") == "hi"
    assert await lang.resolve(redis, wa, "talk in english") == "en"  # switch
    assert await lang.resolve(redis, wa, "kya haal hai") == "en"     # switch persisted
    assert await lang.resolve(redis, wa, "hindi me baat karo") == "hi"  # switch back


async def test_english_first_contact_persists_english() -> None:
    redis = _MemoryRedis()
    wa = "919812300003"
    assert await lang.resolve(redis, wa, "what are your timings") == "en"
    assert await lang.resolve(redis, wa, "acha theek hai") == "en"  # persisted, not flipped


# ── Shared graph: language lock ─────────────────────────────────────────────


def test_detect_language_node_respects_lock() -> None:
    """A locked language is trusted as-is — no re-detection off the message."""
    from langchain_core.messages import HumanMessage

    state = {"messages": [HumanMessage(content="Tell me about Regency")], "language": "hi", "language_locked": True}
    assert detect_language_node(state) == {"language": "hi"}


def test_detect_language_node_detects_when_unlocked() -> None:
    from langchain_core.messages import HumanMessage

    state = {"messages": [HumanMessage(content="doctor book karna hai")], "language": "en"}
    assert detect_language_node(state) == {"language": "hi"}
