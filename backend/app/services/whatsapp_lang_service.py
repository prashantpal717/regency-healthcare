"""Per-conversation language for the WhatsApp channel (Hindi / English).

Regency serves Uttar Pradesh, where most people write in Hindi — very often
**Hinglish** (Hindi typed in Latin script, e.g. "doctor book karna hai",
"appointment chahiye kal ke liye"). Two rules follow:

1. **Detect once, then persist.** Detecting per-message is wrong — a Hindi user
   who types a single English word ("ok", "yes") would flip the reply to
   English. So we detect on the *first* message, store the choice in Redis, and
   reuse it for every turn (Aria answers + the booking flow) until the user
   explicitly asks to switch.
2. **Hinglish counts as Hindi.** Detection reuses ``app.aria.nodes.detect_language``
   (script scan + Hinglish keyword scan + langdetect), which correctly maps
   Latin-script Hindi to ``"hi"`` where ``langdetect`` alone would say English.

The WhatsApp copy (Aria + booking) is written in ``en`` / ``hi`` only, so a
non-Hindi Indic detection collapses to English here (UP is Hindi/English in
practice); this is intentional, not a bug.
"""

from __future__ import annotations

import hashlib
from typing import Any, Optional

from app.aria.nodes import detect_language

# 30-day durable per-contact preference — a returning patient keeps their
# language across sessions until they ask to change it.
_LANG_KEY_PREFIX = "whatsapp_lang"
_LANG_TTL_SECONDS = 60 * 60 * 24 * 30
_SUPPORTED = ("en", "hi")


def _key(wa_id: str) -> str:
    return f"{_LANG_KEY_PREFIX}:{hashlib.sha256(wa_id.encode()).hexdigest()}"


# Explicit "switch language" phrases. Kept specific (a language word paired with
# a switch/context cue) so "I want an English-speaking doctor" does NOT trigger.
_TO_ENGLISH = (
    "in english", "english me", "english mein", "english mai", "speak english",
    "talk in english", "reply in english", "switch to english", "english please",
    "english m", "angrezi", "angreji", "अंग्रेज़ी", "अंग्रेजी",
)
_TO_HINDI = (
    "in hindi", "hindi me", "hindi mein", "hindi mai", "speak hindi",
    "talk in hindi", "reply in hindi", "switch to hindi", "hindi please",
    "hindi m", "हिंदी में", "हिंदी मे", "हिन्दी",
)


def detect_switch(text: str) -> Optional[str]:
    """Return the requested language if the message is a switch request, else None."""
    t = (text or "").lower()
    if not t:
        return None
    if any(p in t for p in _TO_ENGLISH):
        return "en"
    if any(p in t for p in _TO_HINDI):
        return "hi"
    return None


async def get_pref(redis: Any, wa_id: str) -> Optional[str]:
    """Stored language preference for a contact, or None if not set yet."""
    value = await redis.get(_key(wa_id))
    return value if value in _SUPPORTED else None


async def set_pref(redis: Any, wa_id: str, lang: str) -> None:
    """Persist (or refresh) a contact's language preference."""
    if lang in _SUPPORTED:
        await redis.setex(_key(wa_id), _LANG_TTL_SECONDS, lang)


async def resolve(redis: Any, wa_id: str, text: str) -> str:
    """The language to answer this contact in — "hi" or "en".

    Precedence: explicit switch request (persisted) → stored preference →
    first-contact detection (persisted). Always refreshes the TTL so an active
    conversation keeps its language.
    """
    switched = detect_switch(text)
    if switched:
        await set_pref(redis, wa_id, switched)
        return switched

    stored = await get_pref(redis, wa_id)
    if stored:
        await set_pref(redis, wa_id, stored)  # refresh TTL
        return stored

    # First contact — detect, collapse to the two supported codes, persist.
    lang = "hi" if detect_language(text or "", "en") == "hi" else "en"
    await set_pref(redis, wa_id, lang)
    return lang
