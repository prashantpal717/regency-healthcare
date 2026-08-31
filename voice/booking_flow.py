"""Deterministic voice booking flow for Aria-Voice (OPD + tele-consultation).

Why a state machine and not the LLM: booking is a transaction, not a chat.
Every reply here is a fixed Hindi template filled from real portal data, so
the flow (a) answers instantly — no LLM hop, the whole turn is one localhost
API call — and (b) structurally cannot hallucinate a doctor, slot, or
commitment. The LLM never sees, invents, or confirms booking data; the
patient's explicit spoken "हाँ" at the confirm step is the human-in-the-loop
gate before the single backend write (``POST /api/aria/booking/confirm``).

Backend reuse (same flow the web + WhatsApp booking already use):
    POST /api/aria/booking/search           — doctor options
    GET  /api/aria/booking/available-dates  — days with bookable slots
    GET  /api/aria/booking/slots            — per-day slot times
    POST /api/aria/booking/extract          — Hindi/English field extraction
    POST /api/aria/booking/confirm          — transactional booking
    GET  /api/voice/patient-lookup          — registered-caller shortcut
                                              (shared-secret internal hop)

Registered callers (matched by their caller id) are greeted by first name and
never asked for name or phone. Slots are summarised as day + time ranges
("सोमवार से बुधवार, 11 से 2 बजे तक"), never read out one by one.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Optional

import aiohttp
from loguru import logger

PORTAL_BASE_URL = None  # resolved lazily — see portal_client.py for why
# Individual portal-HTTP cap. Tightened from 5→3s so a single slow backend
# call caps caller dead-air at 3s per hop; a booking turn may chain 2–3 of
# these, so the outer route_turn wrapper in bot.py also enforces a total
# ceiling and speaks a filler if we cross it.
_TIMEOUT_SECS = 3.0

_HI_WEEKDAYS = {
    "Mon": "सोमवार", "Tue": "मंगलवार", "Wed": "बुधवार", "Thu": "गुरुवार",
    "Fri": "शुक्रवार", "Sat": "शनिवार", "Sun": "रविवार",
}

# A booking must be REQUESTED, not merely mentioned. On a live call,
# "क्या मेरा appointment successfully book हो गया है" (a status question)
# matched a bare "appointment" keyword and restarted the whole flow mid-call —
# so intent now needs a booking NOUN plus an action verb, and status-style
# questions are explicitly screened out first (see is_status_query).
_BOOKING_NOUNS: tuple = (
    "appointment", "अपॉइंटमेंट", "अपॉइण्टमेंट", "booking", "बुकिंग",
    "opd", "ओपीडी", "token", "टोकन", "consult", "कंसल्ट",
)
_BOOKING_VERBS: tuple = (
    "book", "बुक", "करना", "करनी", "करवा", "करा दो", "कर दो", "कर सकती",
    "चाहिए", "चाहता", "चाहती", "लेना", "लेनी", "लूँगा", "लूंगा", "दिखाना",
    "मिलना", "schedule", "fix",
)
_STATUS_WORDS: tuple = (
    "हो गया", "हो गयी", "हो गई", "हुआ है", "हुई है", "successfully",
    "success", "status", "स्टेटस", "confirm हुआ", "confirm हो गया",
    "check कर", "पक्का हो",
)

CANCEL_KEYWORDS: tuple = (
    "cancel", "रहने दो", "रहने द", "छोड़ो", "छोड़ द", "मत करो", "नहीं करना",
    "रुक जाओ", "बाद में", "band karo", "बंद करो",
)

#: Pure thanks / call-ending phrases. On a live call "नहीं आपका बहुत बहुत
#: धन्यवाद" (after a successful booking) hit the LLM's out-of-scope
#: last-resort line ("मैं आपकी health assistant हूँ…") — gratitude is not
#: out-of-scope chatter, it's the call wrapping up.
_THANKS_BYE_WORDS: tuple = (
    "धन्यवाद", "शुक्रिया", "thank", "थैंक", "dhanyavad", "dhanyawad",
    "shukriya", "bye", "बाय", "goodbye", "रखता हूँ", "रखती हूँ",
    "चलता हूँ", "चलती हूँ",
)
_QUESTION_WORDS: tuple = (
    "?", "क्या", "kya", "कब", "kab", "कौन", "kaun", "कितन", "kitn",
    "कैसे", "kaise", "कहाँ", "kahan", "how", "what", "when", "which",
)

CLOSING_REPLY = {
    "hi": ("आपका भी धन्यवाद! Saral Healthcare को call करने के लिए शुक्रिया — "
           "ख़याल रखिए!"),
    "en": ("You're most welcome! Thank you for calling Saral Healthcare — "
           "take care!"),
}


def detect_closing(text: str) -> bool:
    """True when the caller is only thanking us / saying goodbye — a short
    utterance with a thanks/bye word and no question or new request in it."""
    if not text:
        return False
    words = [w for w in text.split() if w.strip(".,?!।")]
    if len(words) > 8:
        return False
    t = text.lower()
    if not any(w in t or w in text for w in _THANKS_BYE_WORDS):
        return False
    if any(w in t or w in text for w in _QUESTION_WORDS):
        return False
    if any(n in t or n in text for n in _BOOKING_NOUNS):
        return False
    return True


#: "I want to know about…" — an information question, never an answer to
#: the current booking step. On a live call "First I want to know about
#: Dr. दिशा पटेल" was parsed as the ordinal pick "first" and confirmed the
#: WRONG doctor; these words route the turn to the LLM (with grounding)
#: while the flow stays parked at the same step.
_INFO_QUESTION_WORDS: tuple = (
    "जानना", "जानकारी", "बारे में", "बारे मे", "baare me", "bare me",
    "janna", "jankari", "want to know", "know about", "tell me about",
    "details", "बताइए इनके", "बताइए उनके", "कौन हैं", "कौन है",
    "kaun hain", "kaun hai", "who is",
)


#: Explicit "answer me first, THEN we'll book" markers. These are what make
#: an info question a genuine deferral rather than half of a booking request:
#: "Dr. चौधरी के बारे में जानना चाहता हूँ booking करने से पहले" defers,
#: "appointment book करना है, कौन उपलब्ध हैं बता दीजिए" does not.
_DEFER_MARKERS: tuple = (
    "से पहले", "se pehle", "se pahle", "before booking", "before i book",
    "before we book", "पहले बता", "पहले जान", "pehle bata", "pehle jan",
    "first tell", "first i want to know",
)


def is_info_question(text: str) -> bool:
    t = text.lower()
    return any(w in t or w in text for w in _INFO_QUESTION_WORDS)


def asks_about_candidate(text: str) -> bool:
    """A question ABOUT one of the people on the table — profile, fees, or
    timings — which is never an answer to "who should I book with?". Fee and
    timing words alone don't count unless the sentence also asks something:
    "पहले वाले से, समय कोई भी चलेगा" is still a pick, "Dr. पटेल की fees
    कितनी है?" is not."""
    if is_info_question(text):
        return True
    import knowledge
    # "ये किस चीज के Dr. हैं?" asked at the doctor step is a QUESTION about
    # the candidates, not a pick — without this the flow answered it with
    # "पहले वाले या दूसरे?", which is how a live caller ended up asking three
    # times what the doctors actually treat and never got told.
    if _mentions_any(text, knowledge.DOCTOR_SPECIALITY_KEYWORDS):
        return True
    return knowledge.wants_fee_or_timing(text) and _mentions_any(
        text, _QUESTION_WORDS + ("बताओ", "बताइए", "batao", "tell")
    )

#: Words a real person's name never contains — if the "name" we captured has
#: one, the STT/extractor grabbed the whole sentence (a live call stored
#: "Appointment प्रशांत कुमार पाल के नाम से Book करिए" as the patient name).
_NOT_A_NAME_WORDS: tuple = (
    "appointment", "अपॉइंटमेंट", "book", "बुक", "करिए", "करो", "कर दो",
    "नाम से", "naam se", "booking", "token", "टोकन", "doctor", "डॉक्टर",
    "slot", "opd", "मेरा नाम", "mera naam",
)
_NAME_STRIP_WORDS: frozenset = frozenset(
    "मेरा नाम मेरी नाम नाम से के मेरा mera naam hai है se ke mr mrs श्री श्रीमती "
    "ji जी my name is name का ka appointment अपॉइंटमेंट book बुक करिए करो कर "
    "दो दीजिए booking पर for".split()
)

#: Romanised-Hindi function words: an utterance full of these is Hinglish,
#: not English — "Vijay Reddy ki fees kya hai" must NOT flip the call to
#: English even though every character is Latin.
_ROMAN_HINDI_WORDS: frozenset = frozenset(
    "hai hain ka ki ke ko me mein mera meri mujhe kya kab kaun kaise karo kar "
    "karna karni chahiye nahi nahin haan ji aap tum bata batao dijiye kijiye "
    "wala wali par se aur bhi tho toh na ho gaya gayi raha rahi hu hoon "
    "krna hoga tha thi den do lo".split()
)


#: Devanagari filler/function words the codemix STT sprinkles into ENGLISH
#: speech ("related तो booking", "हम्म whichever will be जी तो") — neutral for
#: language detection, so they can't hold a genuinely English call in Hindi.
#: A real Hindi sentence always carries Devanagari content words too, so
#: dropping these never flips actual Hindi/Hinglish to English.
_DEV_NEUTRAL_FILLERS: frozenset = frozenset(
    "तो जी हाँ हम्म हम् अच्छा ठीक ओके अरे ना बस मेरे मेरा मुझे फिर".split()
)


def detect_language(text: str, current: str = "hi") -> str:
    '''Sticky per-call language detection.

    Flips to English only for genuinely English sentences: >=3 words, >=80%
    Latin-script words, and few romanised-Hindi function words - so 2-3
    English words dropped inside Hindi (or Hinglish) never flip the call.
    Flips back to Hindi when Devanagari dominates again.
    '''
    words = [w.strip(".,?!।") for w in text.split() if w.strip(".,?!।")]
    words = [w for w in words if w not in _DEV_NEUTRAL_FILLERS]
    if len(words) < 3:
        return current
    latin = [w for w in words if all(ord(c) < 128 for c in w)]
    ratio = len(latin) / len(words)
    if ratio >= 0.8:
        roman_hindi = sum(1 for w in latin if w.lower() in _ROMAN_HINDI_WORDS)
        if roman_hindi <= len(latin) * 0.25:
            return "en"
        return current
    # Hindi grammar + English nouns ("मैं Dr. Kiran Pandey के साथ appointment
    # book करना चाहूँगा") is a Hindi sentence — 0.5 (not 0.4) catches it; the
    # Latin words are mostly names and borrowed nouns, not English evidence.
    if ratio <= 0.5:
        return "hi"
    return current


#: Language names as the caller says them, in both scripts.
_LANG_NAMES: dict = {
    "hi": ("हिंदी", "हिन्दी", "hindi", "हिंदि"),
    "en": ("english", "इंग्लिश", "इंग्लिस", "अंग्रेजी", "अंग्रेज़ी", "अंगरेजी"),
}

#: "…speak/talk/tell me in X", "switch to X". The verb is what separates a
#: request from a passing mention.
_LANG_SWITCH_VERBS: tuple = (
    "बात कर", "बोल", "बता", "समझा", "जवाब", "बदल",
    "speak", "talk", "say", "reply", "answer", "switch", "change",
    "continue", "convert", "translate", "explain",
)

#: "I don't understand X" — a request for the OTHER language. This is how a
#: caller most often asks: "मुझे English नहीं आती", "I can't understand Hindi".
_LANG_CANT_UNDERSTAND: tuple = (
    "नहीं आती", "नहीं आता", "नहीं समझ", "समझ नहीं", "नहीं जानता", "नहीं जानती",
    "nahi aati", "nahi samajh", "samajh nahi", "not understand",
    "don't understand", "dont understand", "cannot understand",
    "can't understand", "cant understand", "no understand", "not good at",
)


def detect_language_request(text: str) -> Optional[str]:
    """The language the caller is ASKING to be spoken to in, or None.

    Distinct from :func:`detect_language`, which infers the language from the
    script the caller happens to be using. That inference alone strands a
    caller: "Please speak in Hindi" is an ENGLISH sentence, so the sticky
    detector reads it as English and the call stays in English forever — the
    caller cannot get back to Hindi by asking. Worse, the request carries no
    Saral topic, so the LLM answered it with the out-of-scope line.

    Handles both shapes: naming the language you want ("हिंदी में बात करो")
    and naming the one you don't ("मुझे English नहीं आती" → switch to Hindi).
    """
    if not text:
        return None
    t = text.lower()
    mentioned = [
        lang for lang, names in _LANG_NAMES.items()
        if any(n in t or n in text for n in names)
    ]
    # Exactly one language must be named: the greeting's own "हिंदी या
    # English" shape is a menu, not a request.
    if len(mentioned) != 1:
        return None
    named = mentioned[0]
    if _mentions_any(text, _LANG_CANT_UNDERSTAND):
        # "I don't understand English" asks for the other language.
        return "hi" if named == "en" else "en"
    if _mentions_any(text, _LANG_SWITCH_VERBS):
        return named
    return None


_ANY_TIME_WORDS: tuple = (
    "जो भी", "कोई भी", "koi bhi", "jo bhi", "any", "कभी भी", "first",
    "earliest", "जल्दी", "sabse pehle", "सबसे पहले", "कुछ भी",
)

# Red-flag phrases that must interrupt EVERYTHING (a live call answered
# "सीने में दर्द हो रहा है" with "वो दिन available नहीं है" because the
# booking flow owned the turn). Deliberately specific — bare "दर्द" would
# false-positive on routine "घुटनों में दर्द" support questions.
EMERGENCY_KEYWORDS: tuple = (
    "सीने में दर्द", "छाती में दर्द", "seene me dard", "chest pain",
    "heart attack", "हार्ट अटैक", "दिल का दौरा", "साँस नहीं", "सांस नहीं",
    "saans nahi", "breathing problem", "खून बह", "khoon beh", "bleeding",
    "accident", "एक्सीडेंट", "दुर्घटना", "बेहोश", "behosh", "unconscious",
    "emergency", "इमरजेंसी", "आपातकाल",
)

EMERGENCY_REPLY = {
    "hi": ("यह emergency हो सकती है — कृपया तुरंत हमारी 24 7 emergency helpline "
           "8127248127 पर call करें, या नज़दीकी Saral emergency में पहुँचें। "
           "देर मत कीजिए।"),
    "en": ("This could be an emergency — please call our 24 7 emergency helpline "
           "8127248127 right away, or go to the nearest Saral emergency. "
           "Please don't wait."),
}


#: The bare department-name words in EMERGENCY_KEYWORDS. Symptom phrases
#: ("chest pain", "साँस नहीं") always escalate; these alone don't when the
#: caller is plainly NOT in distress — a live call saying "booking in
#: emergency health care hospital" and then "I don't have emergency" was
#: force-escalated twice and never got its cardiology question answered.
_BARE_EMERGENCY_WORDS: tuple = ("emergency", "इमरजेंसी", "आपातकाल")
_EMERGENCY_NEGATIONS: tuple = (
    "no emergency", "not an emergency", "not emergency", "don't have emergency",
    "dont have emergency", "don't have an emergency", "koi emergency nahi",
    "emergency nahi", "emergency नहीं", "इमरजेंसी नहीं",
)


def detect_emergency(text: str) -> bool:
    """True for red-flag medical phrases that must preempt every other path."""
    if not text:
        return False
    t = text.lower()
    if not any(kw in t or kw in text for kw in EMERGENCY_KEYWORDS):
        return False
    symptom = any(
        kw in t or kw in text
        for kw in EMERGENCY_KEYWORDS
        if kw not in _BARE_EMERGENCY_WORDS
    )
    if symptom:
        return True
    if any(n in t or n in text for n in _EMERGENCY_NEGATIONS):
        return False
    if detect_booking_intent(text):
        return False  # "book ... in emergency hospital" is a booking request
    return True


# "Did the caller even try to answer the question we asked?" — when they
# clearly didn't (no slot-relevant tokens), the state machine hands the turn
# to the LLM (which sees the whole conversation) instead of parroting its
# re-ask; the flow stays where it was so the next on-topic reply resumes it.
_DAYISH_TOKENS: tuple = (
    "सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार",
    "somvar", "mangal", "budh", "guru", "shukra", "shani", "ravivar",
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday",
    "sunday", "mon", "tue", "wed", "thu", "fri", "sat", "sun",
    "कल", "परसों", "parso", "तारीख", "tarikh", "दिन", "din",
    "aaj", "आज", "next", "अगले",
)
_TIMEISH_TOKENS: tuple = (
    "बजे", "baje", "सुबह", "दोपहर", "शाम", "subah", "dopahar", "shaam",
    "morning", "afternoon", "evening", "am", "pm", "समय", "time",
)


def _mentions_any(text: str, words: tuple) -> bool:
    t = text.lower()
    return any(w in t or w in text for w in words)


def _has_digit(text: str) -> bool:
    return any(ch.isdigit() for ch in text)


_WEEKDAY_ALIASES = {
    "Mon": ("mon", "monday", "सोमवार", "somvar"),
    "Tue": ("tue", "tuesday", "मंगलवार", "mangalvar", "mangal"),
    "Wed": ("wed", "wednesday", "बुधवार", "budhvar", "budh"),
    "Thu": ("thu", "thursday", "गुरुवार", "guruvar", "guru", "brihaspativar"),
    "Fri": ("fri", "friday", "शुक्रवार", "shukravar", "shukra"),
    "Sat": ("sat", "saturday", "शनिवार", "shanivar", "shani"),
    "Sun": ("sun", "sunday", "रविवार", "ravivar", "ravi"),
}

_EN_FULL_DAY = {
    "Mon": "Monday", "Tue": "Tuesday", "Wed": "Wednesday", "Thu": "Thursday",
    "Fri": "Friday", "Sat": "Saturday", "Sun": "Sunday",
}


def _match_weekday(text: str) -> Optional[str]:
    """Spoken weekday (either script, short or full) → "Mon".."Sun".

    The bot itself announces days as the API's short English forms when
    speaking English, so callers echo "Sat" — the backend date extractor
    doesn't parse that; this does, deterministically."""
    t = text.lower()
    for short, aliases in _WEEKDAY_ALIASES.items():
        for a in aliases:
            if a in t or a in text:
                return short
    return None


#: Hindi/English ordinals → candidate index. Parsed sidecar-side FIRST: the
#: backend index extractor read "दूसरे वाले Dr. निशा पटेल" as index 0 on a
#: live call and silently booked the wrong doctor.
_ORDINAL_FIRST: tuple = ("पहला", "पहले", "पहली", "pehla", "pehle", "first", "1")
_ORDINAL_SECOND: tuple = ("दूसरा", "दूसरे", "दूसरी", "doosra", "dusre", "doosre", "second", "2")


def clean_person_name(text: str) -> Optional[str]:
    """Best-effort spoken-name cleanup; None when no plausible name survives.

    Strips filler/booking words, rejects digits and sentence-length blobs.
    Returning None makes the flow re-ask rather than store garbage (which
    then poisons the registered-caller lookup for every later call).
    """
    if not text or any(ch.isdigit() for ch in text):
        return None
    words = [w.strip(".,!?।'\"") for w in text.split()]
    kept = [w for w in words if w and w.lower() not in _NAME_STRIP_WORDS]
    if not kept or len(kept) > 4:
        return None
    name = " ".join(kept)
    low = name.lower()
    if any(bad in low or bad in name for bad in _NOT_A_NAME_WORDS):
        return None
    return name[:60] if len(name) >= 2 else None

_TELE_HINTS = ("tele", "टेली", "video", "वीडियो", "online", "ऑनलाइन", "phone par", "फोन पर")
_OPD_HINTS = ("opd", "ओपीडी", "clinic", "क्लिनिक", "hospital", "अस्पताल", "आकर", "visit")


def _base_url() -> str:
    return os.getenv("PORTAL_BASE_URL", "http://localhost:8000").rstrip("/")


def is_status_query(text: str) -> bool:
    """True for "did my booking go through?"-style questions."""
    if not text:
        return False
    t = text.lower()
    has_noun = any(n in t or n in text for n in _BOOKING_NOUNS)
    return has_noun and any(w in t or w in text for w in _STATUS_WORDS)


def detect_booking_intent(text: str) -> bool:
    """True when the caller is asking to MAKE a booking (noun + action verb)."""
    if not text or is_status_query(text):
        return False
    t = text.lower()
    has_noun = any(n in t or n in text for n in _BOOKING_NOUNS)
    has_verb = any(v in t or v in text for v in _BOOKING_VERBS)
    return has_noun and has_verb


def _first_city(text: str, city_table: dict) -> Optional[str]:
    """City mention in an utterance (both scripts), None when absent."""
    tl = text.lower()
    for kw, city in city_table.items():
        if kw in tl or kw in text:
            return city
    return None


def _wants_cancel(text: str) -> bool:
    t = text.lower()
    return any(kw in t for kw in CANCEL_KEYWORDS) or any(kw in text for kw in CANCEL_KEYWORDS)


def _detect_appt_type(text: str) -> Optional[str]:
    t = text.lower()
    if any(h in t or h in text for h in _TELE_HINTS):
        return "teleconsult"
    if any(h in t or h in text for h in _OPD_HINTS):
        return "opd"
    return None


def _parse_time_pref(text: str) -> Optional[int]:
    """Best-effort spoken time → minutes-since-midnight.

    Handles "11 बजे", "11:30", "2 pm", "साढ़े 11", and morning/afternoon/
    evening buckets. Slot matching only needs a target to find the *nearest*
    slot, so a coarse parse is fine.
    """
    t = text.lower()
    m = re.search(r"(\d{1,2})[:.](\d{2})", t)
    hour = minute = None
    if m:
        hour, minute = int(m.group(1)), int(m.group(2))
    elif (m := re.search(r"(\d{1,2})\.5\b", t)):
        # Spoken "4.5 बजे" is साढ़े चार — half past — not 4:05.
        hour, minute = int(m.group(1)), 30
    else:
        m = re.search(r"(\d{1,2})\s*(बजे|baje|am|pm|o'clock)?", t)
        if m and m.group(1):
            hour, minute = int(m.group(1)), 0
    if hour is None:
        # No digits — bucket words give a usable target.
        if any(w in t or w in text for w in ("सुबह", "morning", "subah")):
            return 10 * 60
        if any(w in t or w in text for w in ("दोपहर", "afternoon", "dopahar")):
            return 13 * 60
        if any(w in t or w in text for w in ("शाम", "evening", "shaam", "sham")):
            return 17 * 60
        return None
    if "साढ़े" in text or "sadhe" in t or "साडे" in text:
        minute = 30
    if hour <= 12 and ("pm" in t or "शाम" in text or "दोपहर" in text) and hour != 12:
        hour += 12
    elif 1 <= hour <= 7 and "am" not in t and "सुबह" not in text:
        # Callers say "2 बजे" for 2pm — clinic hours make small bare hours PM.
        hour += 12
    return hour * 60 + minute


def _fmt_time_hi(hhmm: str) -> str:
    """"14:30" → "दोपहर 2:30" — spoken-friendly 12h form."""
    h, m = int(hhmm[:2]), hhmm[3:5]
    part = "सुबह" if h < 12 else ("दोपहर" if h < 17 else "शाम")
    h12 = h if h <= 12 else h - 12
    return f"{part} {h12}:{m}" if m != "00" else f"{part} {h12} बजे"


@dataclass
class BookingSession:
    """Per-call mutable state. Lives on the pipeline processor; no store."""

    caller_phone: Optional[str] = None
    # tele: specialty→doctor→appt_type→day→time→name→confirm→done
    # opd:  specialty→doctor→appt_type→opd_day————————→name→confirm→done
    state: str = "idle"
    specialty: Optional[str] = None
    city: Optional[str] = None
    doctors: list[dict] = field(default_factory=list)
    doctor: Optional[dict] = None
    appt_type: Optional[str] = None
    dates: list[dict] = field(default_factory=list)      # tele available-dates rows
    chosen_date: Optional[str] = None                    # YYYY-MM-DD
    slots: list[dict] = field(default_factory=list)      # tele slot rows for chosen day
    chosen_slot: Optional[dict] = None
    opd_sessions: list[dict] = field(default_factory=list)  # OPD token sessions
    chosen_session: Optional[dict] = None
    doctor_candidate: Optional[dict] = None  # pronoun-referent awaiting a हाँ
    lang: str = "hi"                          # sticky call language (hi | en)
    upcoming: list[dict] = field(default_factory=list)   # caller's appointments
    manage_kind: Optional[str] = None                    # cancel | reschedule
    manage_target: Optional[dict] = None                 # appointment being acted on
    patient_name: Optional[str] = None
    registered: bool = False
    #: Bookable family roster on this number (main account holder first) and
    #: the member this booking is for. With >1 member the flow ASKS whom to
    #: book for — the greeting still addresses the main account holder.
    members: list[dict] = field(default_factory=list)
    member: Optional[dict] = None
    #: The utterance that started this booking — replayed for the
    #: specialty/doctor prefill after the member question detour.
    start_text: Optional[str] = None
    time_range: Optional[str] = None                     # spoken "11 से 2 बजे"
    name_retries: int = 0
    #: Result of the last completed booking this call — lets "did it book?"
    #: be answered from state instead of restarting the flow.
    last_result: Optional[dict] = None

    @property
    def active(self) -> bool:
        return self.state not in ("idle", "done")


async def _get(path: str, params: dict, headers: dict | None = None) -> Optional[dict]:
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(
                f"{_base_url()}{path}", params=params, headers=headers or {},
                timeout=aiohttp.ClientTimeout(total=_TIMEOUT_SECS),
            ) as r:
                return await r.json() if r.status == 200 else None
    except Exception as e:  # booking must degrade, never crash the call
        logger.warning(f"booking GET {path} failed: {e}")
        return None


async def _post(path: str, payload: dict, headers: dict | None = None) -> Optional[dict]:
    data, status = await _post_full(path, payload, headers)
    return data if status in (200, 201) else None


async def _post_full(
    path: str, payload: dict, headers: dict | None = None
) -> tuple[Optional[dict], int]:
    """POST returning (json_or_None, http_status); status 0 = transport error.

    The OPD token endpoint distinguishes 409 (full session / overlapping
    booking) from hard failures, and the flow speaks different guidance for
    each — so the status must survive."""
    try:
        async with aiohttp.ClientSession() as s:
            async with s.post(
                f"{_base_url()}{path}", json=payload, headers=headers or {},
                timeout=aiohttp.ClientTimeout(total=_TIMEOUT_SECS),
            ) as r:
                try:
                    return await r.json(), r.status
                except Exception:
                    return None, r.status
    except Exception as e:
        logger.warning(f"booking POST {path} failed: {e}")
        return None, 0


#: Sidecar-local हाँ/नहीं. Every confirm step depended entirely on the
#: backend extractor over HTTP — on a live call "हां।" (anusvara spelling +
#: the danda the STT appends) missed the backend's token match and Aria
#: looped "हाँ या नहीं?" against the caller's repeated "हां।". Obvious
#: answers now resolve locally (no HTTP hop on the hottest turn of the
#: flow); anything ambiguous still falls through to the backend extractor.
_YES_TOKENS_LOCAL: frozenset = frozenset(
    "हाँ हां haan han yes yeah yep ok okay sure ji जी बिल्कुल ठीक theek "
    "thik sahi सही correct right confirm".split()
)
#: Deliberately excludes "ना"/"na" — the Hinglish tag question ("book kar
#: do na") is emphasis, not refusal.
_NO_TOKENS_LOCAL: frozenset = frozenset(
    "नहीं नहीँ नही nahi nahin no nope मत गलत wrong cancel".split()
)


def parse_yes_no(text: str) -> Optional[str]:
    """Deterministic token-level yes/no; None when absent or contradictory."""
    tokens = {w.strip(".,!?।॥\"'()").lower() for w in text.split()}
    yes = bool(tokens & _YES_TOKENS_LOCAL)
    no = bool(tokens & _NO_TOKENS_LOCAL)
    if yes == no:
        return None  # neither, or both ("ठीक नहीं") — let the backend decide
    return "yes" if yes else "no"


async def _yes_no(text: str) -> Optional[str]:
    return parse_yes_no(text) or await _extract("yes_no", text)


async def _extract(fld: str, text: str, candidates: list[str] | None = None) -> Optional[str]:
    """Portal's Hindi/English field extractor (same one the web voice flow uses)."""
    data = await _post(
        "/api/aria/booking/extract",
        {"field": fld, "text": text, "locale": "hi", "candidates": candidates},
    )
    if data and data.get("value") and float(data.get("confidence") or 0) >= 0.5:
        return str(data["value"])
    return None


async def _lookup_caller(phone: str) -> tuple[bool, Optional[str], list[dict]]:
    """(registered, first_name, members) for the caller id.

    ``members`` is the phone's bookable family roster (main account holder
    first) — when it has more than one entry the flow must ask WHOM the
    booking is for instead of silently booking the main account holder.
    """
    secret = os.getenv("VOICE_INGEST_SECRET", "")
    if not (phone and secret):
        return False, None, []
    data = await _get(
        "/api/voice/patient-lookup", {"phone": phone},
        headers={"X-Voice-Ingest-Secret": secret},
    )
    if not data:
        return False, None, []
    # A previously-stored garbage name ("Appointment ...") must not become
    # the greeting; treat it as unregistered so the flow asks properly.
    first = clean_person_name(data.get("first_name") or "")
    members = [
        m for m in (data.get("members") or [])
        if m.get("id") and clean_person_name(m.get("name") or "")
    ]
    return (bool(data.get("registered")) and first is not None), first, members


_FAIL_MSG = {
    "hi": "माफ़ कीजिए, अभी booking system से संपर्क नहीं हो पा रहा। आप हेल्पलाइन 8127248127 पर call कर सकते हैं।",
    "en": "Sorry, I can't reach the booking system right now. You can call our helpline 8127248127.",
}
_CANCEL_MSG = {
    "hi": "ठीक है, booking रोक दी। और किसी चीज़ में मदद करूँ?",
    "en": "Alright, I've stopped the booking. Anything else I can help with?",
}

# ── manage-appointment intents (cancel / reschedule / my appointments) ──────
_MANAGE_CANCEL_WORDS: tuple = (
    "cancel", "कैंसिल", "रद्द", "काट दो", "हटा दो", "cancel karo",
)
_MANAGE_RESCHED_WORDS: tuple = (
    "reschedule", "re-schedule", "बदलना", "बदल दो", "बदलनी", "change कर",
    "change my", "postpone", "shift", "आगे बढ़ा", "दूसरे दिन", "dusre din", "टाल",
)
_MY_APPT_WORDS: tuple = (
    "मेरी appointment", "मेरा appointment", "मेरे appointment", "my appointment",
    "meri appointment", "mera appointment", "mere appointment",
    "मेरी अपॉइंटमेंट", "मेरा अपॉइंटमेंट", "मेरे अपॉइंटमेंट",
    "appointment details", "मेरी कौन", "kab hai meri",
    "मेरी booking", "my booking", "मेरी बुकिंग",
)


def detect_manage_intent(text):
    '''"cancel" / "reschedule" / "list" for the caller's own appointments.

    Checked BEFORE booking intent in route_turn - "reschedule my appointment"
    contains a booking verb ("schedule") and would otherwise start a fresh
    booking instead of managing the existing one.
    '''
    if not text:
        return None
    t = text.lower()
    has_noun = any(n in t or n in text for n in _BOOKING_NOUNS)
    if not has_noun:
        return None
    if any(w in t or w in text for w in _MANAGE_RESCHED_WORDS):
        return "reschedule"
    if any(w in t or w in text for w in _MANAGE_CANCEL_WORDS):
        return "cancel"
    if any(w in t or w in text for w in _MY_APPT_WORDS):
        # "Can you book my appointment for Monday?" contains "my appointment"
        # but is a BOOKING, not a details request — on a live call it listed
        # the caller's appointments and silently killed the booking flow that
        # was one step from confirming. An explicit booking request wins.
        if detect_booking_intent(text):
            return None
        return "list"
    return None


class BookingFlow:
    """Drives one call's booking conversation. See module docstring."""

    def __init__(self, caller_phone: Optional[str]):
        self.session = BookingSession(caller_phone=caller_phone)
        self._identity_checked = False
        #: Doctors discussed earlier in THIS call (set by the pipeline
        #: processor each turn, most-recent first). Lets "उनके लिए book कर
        #: दो" and "मल्होत्रा Sir के साथ" resolve without re-asking.
        self.recent_doctors: list[dict] = []
        #: Specialty/city the caller last searched with in the Q&A path
        #: (set by the pipeline processor each turn) — "book कर दो" right
        #: after asking about पेट रोग doctors in Kanpur reuses them instead
        #: of re-asking for the specialty.
        self.last_terms: dict = {}

    @property
    def active(self) -> bool:
        return self.session.active

    async def route_turn(self, text: str) -> Optional[str]:
        """Single per-turn entry point. Returns the spoken reply when the
        booking subsystem owns this turn, or None to hand it to the LLM path
        (which sees the full conversation context — the flow's state is
        preserved either way, so the caller can detour and come back).

        Order matters: a status question is answered contextually even
        mid-flow (a live call replied "वो दिन available नहीं है" to "क्या मेरा
        appointment book हो गया?"), an active flow keeps genuinely on-topic
        turns, and only a real new booking request starts the machine.
        """
        # A language request is never an answer to the current step. Mid-flow
        # it would otherwise be force-fit into whatever was being asked —
        # "मुझे हिंदी में बात करनी है" stored as the patient's NAME at the
        # name step, or rejected as an unknown day. Hand it to the LLM (which
        # acknowledges the switch and re-asks this step in the new language)
        # and leave the flow parked exactly where it is, so the caller picks
        # up where they left off instead of starting over.
        if detect_language_request(text) is not None:
            return None
        if is_status_query(text):
            if self.session.last_result:
                return self._status_reply()
            if self.session.active:
                return self._progress_reply()
            return None  # nothing booked, nothing in flight → let the LLM say so
        kind = detect_manage_intent(text)
        if self.session.active:
            # "What are my appointment details?" / "reschedule my appointment"
            # mid-booking must reach the manage flow, not be force-fit into the
            # current step. Bare "cancel" stays in-flow (it means THIS booking).
            if kind in ("list", "reschedule"):
                self.session.state = "idle"
                return await self._start_manage(kind)
            return await self.handle_turn(text)
        if kind is not None:
            return await self._start_manage(kind)
        if detect_booking_intent(text):
            # "Dr. चौधरी के बारे में विस्तार में जानना चाहता हूँ booking करने
            # से पहले" carries booking words but ASKS for information — a
            # live call answered it with "किसके लिए book करनी है?" instead
            # of the doctor's details. Answer first (LLM, grounded); the
            # booking starts when the caller actually asks to book.
            #
            # But this used to defer on ANY info wording, and that broke the
            # most natural way to open a booking call: "मुझे स्त्री रोग
            # विशेषज्ञ के साथ appointment book करना है, क्या आप बता सकते हो
            # कौन कानपुर में उपलब्ध हैं" is a booking REQUEST with the doctor
            # question attached. On a live call it left the session idle for
            # all 22 turns while the LLM improvised a date/time interview and
            # booked nothing. Starting the flow answers the question too —
            # its doctor step lists exactly those doctors from the database.
            # So defer only when the caller is asking INSTEAD of booking.
            if self._asks_before_booking(text):
                return None
            return await self.start(text)
        # The LLM legitimately owns some doctor questions, and the caller's
        # very next turn is then usually the pick ("डॉक्टर ऋतु वाजपेयी") —
        # which carries no booking noun+verb, so the check above declines it
        # and nobody owns the booking. Claim a bare pick that matches a doctor
        # already on the table.
        if self.recent_doctors and self._is_bare_doctor_pick(text):
            # start() resolves the named doctor itself (_after_identity's
            # recent_doctors branch) and lands on the OPD-vs-tele question,
            # keeping the family-member detour intact — so this only decides
            # WHETHER to enter the flow, never re-implements entering it.
            logger.info("booking entered from a bare doctor pick after an LLM turn")
            return await self.start(text)
        return None

    def _asks_before_booking(self, text: str) -> bool:
        """True when an info question is asked INSTEAD of starting a booking.

        Two shapes qualify: an explicit "first tell me…" deferral, or a
        question about one specific named doctor (the original regression —
        "Dr. चौधरी के बारे में जानना चाहता हूँ"). A generic "who is available"
        does not: the flow's own doctor step answers it with real rows.
        """
        if not is_info_question(text):
            return False
        if _mentions_any(text, _DEFER_MARKERS):
            return True
        import knowledge
        return knowledge.best_person_match(text, self.recent_doctors) is not None

    def _is_bare_doctor_pick(self, text: str) -> bool:
        """True when this utterance just names/points at a doctor already on
        the table — "डॉक्टर ऋतु वाजपेयी", "पहले वाले".

        Only a *pick*: a question about one of them ("उनकी fees कितनी है?")
        still belongs to the LLM, and a sentence this long is not a pick.
        """
        if not text or asks_about_candidate(text) or detect_manage_intent(text):
            return False
        # "धन्यवाद ऋतु जी" names a doctor but is the caller ringing off —
        # and bot.py runs the booking flow BEFORE its closing check, so
        # without this a thank-you would open a booking.
        if detect_closing(text):
            return False
        if len(text.split()) > 6:
            return False
        if _mentions_any(text, _ORDINAL_FIRST) or _mentions_any(text, _ORDINAL_SECOND):
            return True
        import knowledge
        return knowledge.best_person_match(text, self.recent_doctors) is not None

    def _status_reply(self) -> str:
        r = self.session.last_result
        if r.get("type") == "opd":
            return self._t(
                f"जी हाँ, आपकी OPD booking confirm है — token number {r['token']}, "
                f"{r['doctor']} के साथ {r['when']}। और किसी चीज़ में मदद करूँ?",
                f"Yes — your OPD booking is confirmed, token number {r['token']}, "
                f"with {r['doctor']} on {r['when']}. Anything else?",
            )
        return self._t(
            f"जी हाँ, आपकी appointment confirm है — reference {r['ref']}, "
            f"{r['doctor']} के साथ {r['when']}। और किसी चीज़ में मदद करूँ?",
            f"Yes — your appointment is confirmed, reference {r['ref']}, "
            f"with {r['doctor']} on {r['when']}. Anything else?",
        )

    def _progress_reply(self) -> str:
        """Honest mid-flow answer to "is it booked?" — nothing is booked until
        the confirm step succeeds, so say where we actually are."""
        s = self.session
        doctor = s.doctor["full_name"] if s.doctor else "doctor"
        step_prompt = {
            "member": "किसके लिए book करूँ?",
            "specialty": "किस specialist से appointment चाहिए?",
            "doctor": "किन doctor से book करूँ?",
            "appt_type": "OPD में आएँगे या tele-consultation लेंगे?",
            "opd_day": "किस दिन का token बना दूँ?",
            "day": "कौन सा दिन ठीक रहेगा?",
            "time": "कौन सा समय ठीक रहेगा?",
            "name": "किस नाम से book करूँ?",
            "confirm": "हाँ बोलिए तो confirm कर दूँ।",
        }.get(s.state, "")
        return self._t(
            f"अभी नहीं — {doctor} के साथ booking अभी पूरी नहीं हुई है। {step_prompt}",
            f"Not yet — the booking with {doctor} isn't complete. {step_prompt}",
        )

    def _t(self, hi, en):
        '''Pick the reply language for this call (sticky, set per turn).'''
        return en if self.session.lang == "en" else hi

    # ── manage appointments: list / cancel / reschedule ──────────────────

    def _phone_digits(self):
        d = "".join(ch for ch in (self.session.caller_phone or "") if ch.isdigit())[-10:]
        return d if len(d) == 10 else None

    async def _fetch_appointments(self):
        secret = os.getenv("VOICE_INGEST_SECRET", "")
        phone = self._phone_digits()
        if not (phone and secret):
            return []
        data = await _get(
            "/api/voice/appointments", {"phone": phone},
            headers={"X-Voice-Ingest-Secret": secret},
        )
        if data is None:
            return None
        return data.get("appointments") or []

    def _speak_appt(self, n, a):
        d = datetime.strptime(a["date"], "%Y-%m-%d") if a.get("date") else None
        when_hi = f"{_HI_WEEKDAYS.get(d.strftime('%a'), '')} {d.day} तारीख़" if d else ""
        when_en = d.strftime("%A %d %B") if d else ""
        kind = "OPD" if a.get("type") == "opd" else "tele-consultation"
        extra_hi = (f", token number {a['token_number']}" if a.get("token_number")
                    else (f", {_fmt_time_hi(a['time'])}" if a.get("time") else ""))
        extra_en = (f", token number {a['token_number']}" if a.get("token_number")
                    else (f", at {a['time']}" if a.get("time") else ""))
        # Family account with appointments for different people: say whose
        # each one is, so "cancel the second one" can't hit the wrong member.
        who_hi = who_en = ""
        holders = {x.get("patient_name") for x in self.session.upcoming if x.get("patient_name")}
        if len(holders) > 1 and a.get("patient_name"):
            who_hi = f", {a['patient_name']} के लिए"
            who_en = f", for {a['patient_name']}"
        return self._t(
            f"{n}) {a['doctor_name']} के साथ {when_hi} की {kind}{extra_hi}{who_hi}।",
            f"{n}) {kind} with {a['doctor_name']} on {when_en}{extra_en}{who_en}.",
        )

    async def _start_manage(self, kind):
        s = self.session
        # Manage ops need the family roster too (whose appointment is whose,
        # and whom a reschedule re-books for) — same lookup booking does.
        if s.caller_phone and not self._identity_checked:
            self._identity_checked = True
            s.registered, name, s.members = await _lookup_caller(s.caller_phone)
            if s.registered and s.patient_name is None:
                s.patient_name = name
        appts = await self._fetch_appointments()
        if appts is None:
            return _FAIL_MSG[s.lang]
        if not appts:
            return self._t(
                "इस number पर कोई upcoming appointment नहीं मिली। नई appointment book करूँ?",
                "I couldn't find any upcoming appointments on this number. Shall I book a new one?",
            )
        s.upcoming = appts[:3]
        if kind == "list":
            lines = " ".join(self._speak_appt(i + 1, a) for i, a in enumerate(s.upcoming))
            return self._t(
                f"आपकी {len(appts)} upcoming appointments हैं: {lines} "
                "क्या किसी को cancel या reschedule करना है?",
                f"You have {len(appts)} upcoming appointments: {lines} "
                "Would you like to cancel or reschedule any of them?",
            )
        s.manage_kind = kind
        if len(s.upcoming) == 1:
            s.manage_target = s.upcoming[0]
            s.state = "manage_confirm"
            verb = "cancel" if kind == "cancel" else "reschedule"
            return self._t(
                f"आपकी appointment — {self._speak_appt(1, s.manage_target)} इसे {verb} कर दूँ? हाँ बोलिए तो आगे बढ़ती हूँ।",
                f"Your appointment — {self._speak_appt(1, s.manage_target)} Shall I {verb} it? Say yes to proceed.",
            )
        s.state = "manage_pick"
        lines = " ".join(self._speak_appt(i + 1, a) for i, a in enumerate(s.upcoming))
        return self._t(
            f"आपकी appointments: {lines} कौन सी — पहली या दूसरी?",
            f"Your appointments: {lines} Which one — the first or the second?",
        )

    async def _on_manage_pick(self, text):
        s = self.session
        import knowledge
        # "First I want to know…" — the ordinal is part of a question, not a
        # pick (same trap as the doctor step). LLM answers; pick stays open.
        if is_info_question(text):
            return None
        picked = None
        if _mentions_any(text, _ORDINAL_SECOND) and len(s.upcoming) > 1:
            picked = s.upcoming[1]
        elif _mentions_any(text, _ORDINAL_FIRST):
            picked = s.upcoming[0]
        if picked is None:
            picked = knowledge.best_person_match(text, s.upcoming, name_key="doctor_name")
        if picked is None:
            if "?" in text or _mentions_any(text, ("क्या", "kya")):
                return None
            return self._t("पहली वाली या दूसरी वाली?", "The first one or the second one?")
        s.manage_target = picked
        s.state = "manage_confirm"
        verb = "cancel" if s.manage_kind == "cancel" else "reschedule"
        return self._t(
            f"{picked['doctor_name']} वाली appointment {verb} कर दूँ? हाँ बोलिए तो आगे बढ़ती हूँ।",
            f"Shall I {verb} the appointment with {picked['doctor_name']}? Say yes to proceed.",
        )

    async def _on_manage_confirm(self, text):
        s = self.session
        yn = await _yes_no(text)
        if yn == "no":
            s.state = "idle"
            return _CANCEL_MSG[s.lang]
        if yn != "yes":
            if "?" in text or _mentions_any(text, ("क्या", "kya", "कितन", "kitn")):
                return None
            return self._t("Confirm करने के लिए हाँ बोलिए, या नहीं।", "Please say yes to confirm, or no.")

        secret = os.getenv("VOICE_INGEST_SECRET", "")
        target = s.manage_target
        data, status = await _post_full(
            f"/api/voice/appointments/{target['id']}/cancel",
            {"phone": self._phone_digits() or ""},
            headers={"X-Voice-Ingest-Secret": secret},
        )
        if status not in (200, 201):
            s.state = "idle"
            return _FAIL_MSG[s.lang]
        if s.manage_kind == "cancel":
            s.state = "idle"
            return self._t(
                f"हो गया — {target['doctor_name']} वाली appointment cancel कर दी है। और किसी चीज़ में मदद करूँ?",
                f"Done — your appointment with {target['doctor_name']} is cancelled. Anything else?",
            )
        # Reschedule: the cancelled appointment's doctor + type seed a fresh
        # booking, so the caller goes straight to picking a new day — for the
        # SAME person the cancelled appointment belonged to.
        s.doctor = {"id": str(target.get("doctor_id")), "full_name": target["doctor_name"]}
        s.appt_type = "opd" if target.get("type") == "opd" else "teleconsult"
        if target.get("patient_name"):
            s.patient_name = target["patient_name"]
            import knowledge
            s.member = knowledge.best_person_match(
                target["patient_name"], s.members, name_key="name"
            )
        avail = await self._offer_availability()
        return self._t(
            f"पुरानी appointment cancel कर दी। अब नई booking — {avail}",
            f"The old appointment is cancelled. Now for the new one — {avail}",
        )

    async def start(self, text: str) -> str:
        """Enter the flow from the caller's opening utterance, prefilling
        every field the utterance already carries (specialty, city, type).
        Re-entry (second booking in one call) gets a fresh session but keeps
        the caller's identity and the last booking's result."""
        old = self.session
        s = self.session = BookingSession(
            caller_phone=old.caller_phone,
            patient_name=old.patient_name,
            registered=old.registered,
            last_result=old.last_result,
            lang=old.lang,
            members=old.members,
        )
        # After booking for a family member, ``old.patient_name`` is that
        # member's — but outside a booking's own steps the call always
        # addresses the MAIN account holder (owner requirement), so a second
        # "जी {name} जी" greeting must not carry the dependent's name over.
        # The whom-for question below re-establishes the member per booking.
        if s.registered and s.members:
            s.patient_name = s.members[0]["name"]
        s.state = "specialty"
        s.start_text = text
        s.appt_type = _detect_appt_type(text)
        # Reuse knowledge.py's keyword tables — same extraction the Q&A path
        # trusts, zero extra latency.
        import knowledge
        terms = knowledge.extract_search_terms(text) or {}
        s.specialty = terms.get("specialty")
        s.city = terms.get("city")

        if s.caller_phone and not self._identity_checked:
            self._identity_checked = True
            s.registered, name, s.members = await _lookup_caller(s.caller_phone)
            if s.registered:
                s.patient_name = name

        hello = self._t(
            f"जी{' ' + s.patient_name.split()[0] + ' जी' if s.patient_name else ''}, ज़रूर।",
            f"Sure{', ' + s.patient_name.split()[0] if s.patient_name else ''}!",
        )

        # Family account: any booking operation must first establish WHOM it
        # is for. The greeting stays addressed to the main account holder;
        # a member named in the opening utterance skips the question.
        if s.registered and len(s.members) > 1:
            member = self._match_member(text)
            if member is None:
                s.state = "member"
                return f"{hello} " + self._t(
                    f"यह appointment किसके लिए book करनी है — {self._member_names_spoken()}?",
                    f"Who is this appointment for — {self._member_names_spoken()}?",
                )
            self._set_member(member)

        return f"{hello} " + await self._after_identity(text)

    # ── family-member selection ───────────────────────────────────────────

    _SELF_WORDS: tuple = (
        "मेरे लिए", "mere liye", "मेरी अपनी", "अपने लिए", "apne liye",
        "myself", "for me", "खुद", "khud", "my own", "मेरा", "mera", "मेरी",
    )

    def _match_member(self, text: str) -> Optional[dict]:
        """A roster member the utterance points at — by name (either script)
        or by a self-reference ("मेरे लिए" → the main account holder)."""
        import knowledge
        named = knowledge.best_person_match(text, self.session.members, name_key="name")
        if named is not None:
            return named
        # Short given names (Uma, Asha) have consonant skeletons too short
        # for the generic matcher — fall back to a vowel-preserving literal
        # comparison, scoped to the small roster (never arbitrary text).
        from difflib import SequenceMatcher
        words = re.findall(r"[ऀ-ॿ]+|[A-Za-z]{2,}", text)
        for m in self.session.members:
            first = m["name"].split()[0].lower()
            if len(first) < 2:
                continue
            for w in words:
                wl = w.lower() if w.isascii() else knowledge.dev_word_to_latin(w)
                if wl == first or (
                    len(first) >= 3
                    and len(wl) >= 3
                    and SequenceMatcher(None, wl, first).ratio() >= 0.8
                ):
                    return m
        if _mentions_any(text, self._SELF_WORDS):
            return self.session.members[0]
        return None

    def _set_member(self, member: dict) -> None:
        self.session.member = member
        self.session.patient_name = member["name"]

    def _member_names_spoken(self) -> str:
        s = self.session
        firsts = [m["name"].split()[0] for m in s.members[:4]]
        if firsts:
            firsts[0] += " (आप)" if s.lang != "en" else " (you)"
        sep = " या " if s.lang != "en" else " or "
        if len(firsts) > 1:
            return ", ".join(firsts[:-1]) + sep + firsts[-1]
        return firsts[0] if firsts else ""

    async def _on_member(self, text: str) -> Optional[str]:
        s = self.session
        member = self._match_member(text)
        if member is None:
            if "?" in text or is_info_question(text) or _mentions_any(text, ("क्या", "kya")):
                return None  # question → LLM; the member ask stays pending
            # A fresh name not on the roster: book under that name (guest
            # path — attaches to this phone's account, exactly as before
            # family rosters existed).
            name = clean_person_name(await _extract("name", text) or "") or clean_person_name(text)
            if name is None:
                return self._t(
                    f"किसके लिए book करूँ — {self._member_names_spoken()}?",
                    f"Who should I book for — {self._member_names_spoken()}?",
                )
            s.member = None
            s.patient_name = name
        else:
            self._set_member(member)
        return await self._after_identity(s.start_text or text)

    async def _after_identity(self, text: str) -> str:
        """Specialty/doctor resolution once we know who the booking is for.

        ``text`` is the utterance that started the booking, so a specialty,
        city, or doctor it carried survives the member-question detour."""
        s = self.session
        import knowledge

        # Conversation memory: "उनके लिए book कर दो" / "मल्होत्रा Sir से" right
        # after discussing a doctor must not restart from "किस specialist?" —
        # that exact amnesia happened on a live call. A name mention selects
        # directly; a pronoun proposes the doctor in focus for a quick हाँ.
        if not s.specialty and self.recent_doctors:
            named = knowledge.best_person_match(text, self.recent_doctors)
            if named is not None:
                s.doctor = named
                s.specialty = named.get("specialty")
                return await self._after_doctor()
            if knowledge.has_pronoun_reference(text):
                focus = self.recent_doctors[0]
                s.doctor_candidate = focus
                s.specialty = focus.get("specialty")
                s.state = "confirm_doctor"
                return self._t(
                    f"{focus['full_name']} ({focus.get('specialty', '')}, "
                    f"{focus.get('city', '')}) के साथ — ठीक है? हाँ बोलिए तो आगे बढ़ती हूँ।",
                    f"With {focus['full_name']} ({focus.get('specialty', '')}, "
                    f"{focus.get('city', '')}) — is that right? Say yes to continue.",
                )

        # Sticky search context from earlier Q&A turns: a caller who just
        # asked about पेट रोग doctors in Kanpur and then says "book कर दो"
        # shouldn't be asked "किस specialist?" all over again.
        if not s.specialty and self.last_terms.get("specialty"):
            s.specialty = self.last_terms["specialty"]
        if not s.city and self.last_terms.get("city"):
            s.city = self.last_terms["city"]

        if not s.specialty:
            # Advance state so the NEXT caller utterance routes to
            # ``_on_specialty`` (which knows how to parse a specialty name),
            # not back to ``_on_member`` (which would treat "neurologist" as
            # a guest-name attempt and re-loop through this same prompt —
            # exactly the trap observed on call 8ca39b8a… on 2026-07-21).
            s.state = "specialty"
            return self._t(
                "किस specialist से appointment चाहिए — "
                "जैसे cardiologist, neurologist, dermatologist या कोई और?",
                "Which specialist would you like — for example a cardiologist, "
                "neurologist, dermatologist, or any other?",
            )
        return await self._find_doctors()

    async def _on_confirm_doctor(self, text: str) -> Optional[str]:
        """Resolve the proposed pronoun-referent doctor (हाँ / नहीं / a name)."""
        s = self.session
        import knowledge
        # "पहले Dr. निशा पटेल के बारे में बताइए" is a question about the
        # proposal, not an answer to it — a name inside an info question must
        # not silently select that doctor. LLM answers; proposal stays pending.
        if asks_about_candidate(text):
            return None
        named = knowledge.best_person_match(text, self.recent_doctors)
        if named is not None:
            s.doctor = named
            s.specialty = named.get("specialty")
            return await self._after_doctor()
        yn = await _yes_no(text)
        if yn == "yes":
            s.doctor = s.doctor_candidate
            return await self._after_doctor()
        if yn == "no":
            s.doctor_candidate = None
            s.specialty = None
            s.state = "specialty"
            return self._t("ठीक है — किस specialist से appointment चाहिए?",
                           "Alright — which specialist would you like?")
        if "?" in text or is_info_question(text) or _mentions_any(text, ("क्या", "kya", "कितन", "kitn")):
            return None  # question → LLM; proposal stays pending
        return self._t(f"{s.doctor_candidate['full_name']} के साथ book करूँ — हाँ या नहीं?",
                       f"Shall I book with {s.doctor_candidate['full_name']} — yes or no?")

    async def handle_turn(self, text: str) -> Optional[str]:
        """Dispatch to the current state's handler. A None return means "this
        turn isn't for me" — the caller detoured (question, chit-chat) — and
        the LLM answers it with full conversation context while the flow
        stays parked at the same step."""
        s = self.session
        # In the manage states "cancel" IS the operation being confirmed
        # ("yes, cancel it") — only treat it as an abort elsewhere.
        if s.state not in ("manage_pick", "manage_confirm") and _wants_cancel(text):
            s.state = "idle"
            return _CANCEL_MSG[s.lang]
        # "किस किस दिन उपलब्ध रहते हैं?" asked mid-flow is answered from the
        # availability we already fetched — never handed to the LLM, which has
        # no slot data and told a live caller it could not help while the flow
        # was standing on the answer.
        availability = await self._answer_availability_question(text)
        if availability is not None:
            return availability
        handler = getattr(self, f"_on_{s.state}", None)
        if handler is None:
            s.state = "idle"
            return _CANCEL_MSG[s.lang]
        return await handler(text)

    async def _answer_availability_question(self, text: str) -> Optional[str]:
        """Deterministic answer to "which days is the doctor available?" while
        a booking is in flight. None when the turn isn't that question, or
        when we're at a step where the answer isn't known yet.

        The days depend on the appointment type — OPD is a first-come token
        queue on session days, tele-consult is fixed slots — so at the
        appt_type step we say that plainly and re-ask instead of guessing.
        """
        s = self.session
        if not s.doctor:
            return None
        # An ANSWER that happens to carry a timing word is not a question:
        # "सोमवार को सुबह के समय" matches the timing vocabulary but names a
        # day and a time preference, and intercepting it would re-offer the
        # same days forever instead of booking Monday.
        if _match_weekday(text) is not None or _parse_time_pref(text) is not None:
            return None
        import knowledge
        if not knowledge.wants_fee_or_timing(text):
            return None
        if s.state == "appt_type":
            return self._t(
                "OPD के दिन और tele-consultation के दिन अलग-अलग होते हैं। "
                "आप hospital आकर OPD में मिलना चाहेंगे या video tele-consultation लेंगे?",
                "OPD days and tele-consultation days are different. Would you like "
                "an in-person OPD visit or a video tele-consultation?",
            )
        if s.state in ("opd_day", "day"):
            return await self._offer_availability()
        return None

    # ── per-state handlers ────────────────────────────────────────────────

    async def _on_specialty(self, text: str) -> Optional[str]:
        s = self.session
        import knowledge
        # A question about a doctor already in conversation ("मुझे Dr. निशा
        # पटेल के बारे में जानना है") must not become a silent selection —
        # same trap as the doctor-pick step. LLM answers; the ask stays open.
        if asks_about_candidate(text):
            return None
        # A doctor's name (either script) answers the question better than a
        # specialty — "मैं तो मल्होत्रा Sir के साथ appointment चाह रहा था"
        # was garbage-matched to a random specialty on a live call.
        named = knowledge.best_person_match(text, self.recent_doctors)
        if named is not None:
            s.doctor = named
            s.specialty = named.get("specialty")
            if s.appt_type is None:
                s.appt_type = _detect_appt_type(text)
            return await self._after_doctor()

        terms = knowledge.extract_search_terms(text) or {}
        s.specialty = terms.get("specialty")
        if not s.specialty:
            # The backend extractor fuzzy-matches aggressively; only accept
            # values that are real specialty slugs we know how to search.
            extracted = await _extract("specialty", text)
            if extracted and extracted.lower() in knowledge.VALID_SPECIALTIES:
                s.specialty = extracted.lower()
        s.city = s.city or terms.get("city")
        if s.appt_type is None:
            s.appt_type = _detect_appt_type(text)
        if not s.specialty:
            # Doctor-ish words = a failed attempt at answering us → re-ask.
            # Anything else (a question, chit-chat) → LLM, flow stays parked.
            if _mentions_any(text, ("डॉक्टर", "doctor", "specialist", "विशेषज्ञ", "दिखाना")):
                return self._t(
                    "माफ़ कीजिए, समझ नहीं पाई। कौन से specialist — "
                    "जैसे cardiologist, neurologist, dermatologist या कोई और?",
                    "Sorry, I didn't catch that. Which specialist — for example a "
                    "cardiologist, neurologist, dermatologist, or any other?",
                )
            return None
        return await self._find_doctors()

    async def _find_doctors(self) -> str:
        s = self.session
        data = await _post(
            "/api/aria/booking/search",
            {"specialty": s.specialty, "city": s.city},
        )
        if data is None:
            s.state = "idle"
            return _FAIL_MSG[s.lang]
        s.doctors = (data.get("doctors") or [])[:2]
        if not s.doctors:
            s.state = "idle"
            return self._t(
                f"माफ़ कीजिए, {s.specialty} के लिए अभी कोई doctor available नहीं मिले। "
                "हेल्पलाइन 8127248127 पर ज़रूर मदद मिल जाएगी।",
                f"Sorry, I couldn't find any available {s.specialty} doctors right now. "
                "Our helpline 8127248127 will be able to help.",
            )
        if len(s.doctors) == 1:
            s.doctor = s.doctors[0]
            return await self._after_doctor()
        s.state = "doctor"
        a, b = s.doctors[0], s.doctors[1]
        return self._t(
            f"{a['full_name']} ({a['city']}) और {b['full_name']} ({b['city']}) available हैं। "
            "किनसे appointment book करूँ?",
            f"{a['full_name']} ({a['city']}) and {b['full_name']} ({b['city']}) are available. "
            "Who should I book with?",
        )

    def _focused_candidate(self) -> Optional[dict]:
        """The offered doctor the conversation is focused on right now — the
        most recently discussed doctor, if they're one of the candidates.
        After "tell me about Dr. Nisha Patel" (parked to the LLM), a bare
        "हाँ" or "book with her" must mean HER, not option #1."""
        ids = {d.get("id") for d in self.session.doctors}
        return next((d for d in self.recent_doctors if d.get("id") in ids), None)

    async def _on_doctor(self, text: str) -> Optional[str]:
        s = self.session
        import knowledge
        # "First I want to know about Dr. दिशा पटेल" is a QUESTION, not a
        # pick — a live call read its "first" as the ordinal and replied
        # "Alright, Dr. Deepak Pandey…", confirming the WRONG doctor. Any
        # question about the candidates (profile, fees, timing) goes to the
        # LLM, grounded on these doctors via conversation memory; the pick
        # stays open. Checked before the city/specialty refinements so
        # "क्या Dr. पटेल Lucknow में भी बैठती हैं?" doesn't re-search either.
        if asks_about_candidate(text):
            return None
        # "जो Kanpur में available हो" — a city here is a search refinement,
        # not a pick (a live call offered Lucknow doctors to a Kanpur caller
        # because the city arrived one turn late). Re-search with it.
        city = _first_city(text, knowledge.CITY_KEYWORDS)
        if city and city != s.city:
            s.city = city
            return await self._find_doctors()
        # A different specialty mid-pick ("नहीं, skin doctor चाहिए") is also
        # a refinement — re-search instead of force-fitting a pick.
        terms = knowledge.extract_search_terms(text) or {}
        if terms.get("specialty") and terms["specialty"] != s.specialty:
            s.specialty = terms["specialty"]
            return await self._find_doctors()

        names = [d["full_name"] for d in s.doctors]
        tl = text.lower()

        # A spoken name is the strongest evidence — check it BEFORE ordinals
        # so "पहले Dr. निशा पटेल से book करो" follows the name, not the
        # adverb "पहले". Consonant-skeleton matching works across scripts
        # (STT writes "निशा पटेल"; the record says "Dr. Nisha Patel").
        picked = knowledge.best_person_match(text, s.doctors)

        # Ordinals next, parsed HERE: on a live call "दूसरे वाले" went to the
        # backend index extractor, came back as index 0, and the WRONG doctor
        # got booked. Explicit ordinal words are unambiguous — never delegate.
        if picked is None:
            if _mentions_any(text, _ORDINAL_SECOND) and len(s.doctors) > 1:
                picked = s.doctors[1]
            elif _mentions_any(text, _ORDINAL_FIRST):
                picked = s.doctors[0]

        # A pronoun ("उनसे book कर दो", "book with her") right after asking
        # about one of the candidates means THAT doctor — conversation focus
        # (recent_doctors, most-recently-discussed first) knows which one.
        if picked is None and knowledge.has_pronoun_reference(text):
            picked = self._focused_candidate()

        # Bare agreement ("हाँ", "ठीक है") → the doctor currently in focus
        # when the caller just asked about one, else the first (top-ranked)
        # option — said back by name so the caller hears who was chosen.
        if picked is None and await _yes_no(text) == "yes":
            picked = self._focused_candidate() or s.doctors[0]

        if picked is None:
            # A doctor-ish or picking-ish attempt → clarify; otherwise the
            # caller asked something else (e.g. "दोनों की fees?") → LLM.
            if _mentions_any(text, ("डॉक्टर", "doctor", "dr", "वाले", "wala", "नंबर")):
                return self._t(f"पहले वाले — {names[0]} — या दूसरे — {names[1]}?",
                               f"The first — {names[0]} — or the second — {names[1]}?")
            return None
        s.doctor = picked
        return await self._after_doctor()

    async def _after_doctor(self) -> str:
        s = self.session
        if s.appt_type is None:
            s.state = "appt_type"
            # "ठीक है, Dr. निशा पटेल।" sounded like Aria was ADDRESSING the
            # doctor — or booking on the doctor's behalf (owner feedback).
            # Say explicitly that this is an appointment WITH the doctor FOR
            # the patient (first name, when we know it).
            who_hi = f"{s.patient_name.split()[0]} जी के लिए " if s.patient_name else ""
            who_en = f" for {s.patient_name.split()[0]}" if s.patient_name else ""
            return self._t(
                f"ठीक है — {who_hi}{s.doctor['full_name']} के साथ appointment। "
                "आप hospital आकर OPD में मिलना चाहेंगे या video tele-consultation लेंगे?",
                f"Alright — an appointment with {s.doctor['full_name']}{who_en}. "
                "Would you like an in-person OPD visit or a video tele-consultation?",
            )
        return await self._offer_availability()

    async def _on_appt_type(self, text: str) -> str:
        s = self.session
        s.appt_type = _detect_appt_type(text)
        if s.appt_type is None:
            # "haan" alone doesn't disambiguate — re-ask with the two options.
            return self._t("OPD में hospital आकर, या video call पर tele-consultation?",
                           "OPD at the hospital, or a tele-consultation on video call?")
        return await self._offer_availability()

    async def _offer_availability(self) -> str:
        """OPD and tele-consult have different availability models: OPD is a
        first-come-first-serve token queue per session (no fixed times), tele
        is fixed slots. A live call read tele slot timings to an OPD caller —
        the branch point is here."""
        if self.session.appt_type == "opd":
            return await self._offer_opd_sessions()
        return await self._offer_days()

    # ── OPD: token/session path ───────────────────────────────────────────

    async def _offer_opd_sessions(self) -> str:
        """Summarise the doctor's bookable OPD sessions as days + a session
        window and say plainly that OPD is token-based FCFS."""
        s = self.session
        data = await _get(f"/api/doctors/{s.doctor['id']}/sessions", {})
        if data is None:
            s.state = "idle"
            return _FAIL_MSG[s.lang]
        s.opd_sessions = [
            x for x in (data.get("opd_sessions") or [])
            if not x.get("is_full") and x.get("tokens_remaining", 0) > 0
        ]
        if not s.opd_sessions:
            s.state = "idle"
            return self._t(
                f"{s.doctor['full_name']} की अगले दिनों में कोई OPD session खाली नहीं है। "
                "हेल्पलाइन 8127248127 पर आगे की जानकारी मिल जाएगी।",
                f"{s.doctor['full_name']} has no open OPD sessions in the coming days. "
                "Our helpline 8127248127 can tell you about later dates.",
            )

        day_names: list[str] = []
        for x in s.opd_sessions[:5]:
            hi = _HI_WEEKDAYS.get(x.get("weekday", ""), x.get("weekday", ""))
            if hi and hi not in day_names:
                day_names.append(hi)
        first = s.opd_sessions[0]
        window = f"{_fmt_time_hi(first['start_time'])} से {_fmt_time_hi(first['end_time'])} तक"
        s.state = "opd_day"
        day_names_en = list(dict.fromkeys(
            _EN_FULL_DAY.get(x.get("weekday", ""), x.get("weekday", ""))
            for x in s.opd_sessions[:5] if x.get("weekday")
        ))
        window_en = f"{first['start_time']} to {first['end_time']}"
        return self._t(
            f"{s.doctor['full_name']} की OPD {', '.join(day_names)} को लगती है, {window}। "
            "OPD token से चलती है — पहले आएँ, पहले पाएँ; कोई fix time slot नहीं होता। "
            "किस दिन का token बना दूँ?",
            f"{s.doctor['full_name']} holds OPD on {', '.join(day_names_en)}, {window_en}. "
            "OPD works on tokens — first come, first served; there are no fixed time slots. "
            "Which day should I get a token for?",
        )

    async def _on_opd_day(self, text: str) -> Optional[str]:
        s = self.session
        dates = sorted({x["session_date"] for x in s.opd_sessions})
        iso = None
        wd = _match_weekday(text)
        if wd is not None:
            iso = next((x["session_date"] for x in
                        sorted(s.opd_sessions, key=lambda x: x["session_date"])
                        if x.get("weekday") == wd), None)
        if iso is None:
            iso = await _extract("date", text, candidates=list(dates))
        if iso is None or iso not in dates:
            # Only treat it as a failed day-pick if the caller actually
            # talked about a day; otherwise hand the turn to the LLM ("I
            # love you" mid-flow was answered with "वो दिन available नहीं").
            if not (_mentions_any(text, _DAYISH_TOKENS) or _has_digit(text)):
                return None
            ordered = sorted(s.opd_sessions, key=lambda x: x["session_date"])
            names = list(dict.fromkeys(
                (_HI_WEEKDAYS.get(x.get("weekday", ""), x.get("weekday", ""))
                 if self.session.lang != "en" else x.get("weekday", ""))
                for x in ordered[:4]
            ))
            return self._t(
                f"वो दिन OPD में available नहीं है। {', '.join(names)} में से कौन सा दिन ठीक रहेगा?",
                f"That day has no OPD. Which of {', '.join(names)} works for you?",
            )
        day_sessions = [x for x in s.opd_sessions if x["session_date"] == iso]
        # Two sessions on one day (morning/evening): honour a spoken time
        # preference, else take the first.
        pref = _parse_time_pref(text)
        if pref is not None and len(day_sessions) > 1:
            def mins(x):
                return int(x["start_time"][:2]) * 60 + int(x["start_time"][3:5])
            s.chosen_session = min(day_sessions, key=lambda x: abs(mins(x) - pref))
        else:
            s.chosen_session = day_sessions[0]
        s.chosen_date = iso
        if s.patient_name is None:
            s.state = "name"
            return self._t("जी। और token किस नाम से बनाऊँ?",
                           "Sure. And whose name should the token be under?")
        return self._confirm_prompt()

    async def _offer_days(self) -> str:
        """Requirement: summarise availability as days + a time range —
        never read individual slots."""
        s = self.session
        data = await _get(
            "/api/aria/booking/available-dates",
            {"doctor_id": s.doctor["id"], "days": 7},
        )
        if data is None:
            s.state = "idle"
            return _FAIL_MSG[s.lang]
        s.dates = data.get("dates") or []
        if not s.dates:
            s.state = "idle"
            return self._t(
                f"{s.doctor['full_name']} के अगले 7 दिनों में slots नहीं हैं। "
                "हेल्पलाइन 8127248127 पर आगे की dates मिल जाएँगी।",
                f"{s.doctor['full_name']} has no slots in the next 7 days. "
                "Our helpline 8127248127 can check later dates.",
            )

        # Time range from the first available day's slots — sessions are
        # materialised from the same daily template, so one day's min–max is
        # an honest summary of the doctor's hours.
        first = s.dates[0]["date"]
        slot_data = await _get(
            "/api/aria/booking/slots", {"doctor_id": s.doctor["id"], "date": first}
        )
        rng = ""
        if slot_data and slot_data.get("slots"):
            starts = sorted(sl["start_time"] for sl in slot_data["slots"])
            ends = sorted(sl["end_time"] for sl in slot_data["slots"])
            s.time_range = f"{_fmt_time_hi(starts[0])} से {_fmt_time_hi(ends[-1])} तक"
            rng = f", {s.time_range}"

        day_names = []
        for d in s.dates[:4]:
            hi = _HI_WEEKDAYS.get(d["weekday"], d["weekday"])
            if hi not in day_names:
                day_names.append(hi)
        kind = "OPD" if s.appt_type == "opd" else "tele-consultation"
        s.state = "day"
        day_names_en = list(dict.fromkeys(
            _EN_FULL_DAY.get(d["weekday"], d["weekday"]) for d in s.dates[:4]
        ))
        return self._t(
            f"{s.doctor['full_name']} {kind} के लिए {', '.join(day_names)} को available हैं{rng}। "
            "कौन सा दिन और समय ठीक रहेगा?",
            f"{s.doctor['full_name']} is available for {kind} on {', '.join(day_names_en)}{rng}. "
            "Which day and time works for you?",
        )

    async def _on_day(self, text: str) -> Optional[str]:
        s = self.session
        iso = None
        wd = _match_weekday(text)
        if wd is not None:
            iso = next((d["date"] for d in s.dates if d.get("weekday") == wd), None)
        if iso is None:
            iso = await _extract("date", text, candidates=[d["date"] for d in s.dates])
        if iso is None or iso not in {d["date"] for d in s.dates}:
            if not (_mentions_any(text, _DAYISH_TOKENS) or _has_digit(text)):
                return None  # off-topic detour → LLM answers, flow stays here
            names = [(_HI_WEEKDAYS.get(d["weekday"], d["weekday"])
                      if self.session.lang != "en" else d["weekday"]) for d in s.dates[:3]]
            return self._t(
                f"वो दिन available नहीं है। {', '.join(dict.fromkeys(names))} में से कौन सा दिन ठीक रहेगा?",
                f"That day isn't available. Which of {', '.join(dict.fromkeys(names))} works?",
            )
        s.chosen_date = iso
        slot_data = await _get(
            "/api/aria/booking/slots", {"doctor_id": s.doctor["id"], "date": iso}
        )
        if not slot_data or not slot_data.get("slots"):
            s.chosen_date = None
            return self._t("उस दिन के slots अभी भर गए हैं। कोई और दिन बताइए?",
                           "That day's slots have just filled up. Another day?")
        s.slots = slot_data["slots"]

        # Same utterance often carries the time too ("मंगलवार 12 बजे") —
        # honour it and skip the extra question (simplicity constraint).
        if any(w in text.lower() or w in text for w in _ANY_TIME_WORDS):
            return self._match_slot(0)  # nearest to midnight = earliest slot
        pref = _parse_time_pref(text)
        if pref is not None:
            return self._match_slot(pref)
        s.state = "time"
        starts = sorted(sl["start_time"] for sl in s.slots)
        ends = sorted(sl["end_time"] for sl in s.slots)
        return self._t(
            f"उस दिन {_fmt_time_hi(starts[0])} से {_fmt_time_hi(ends[-1])} तक slots हैं। "
            "कौन सा समय ठीक रहेगा?",
            f"That day has slots from {starts[0]} to {ends[-1]}. What time suits you?",
        )

    async def _on_time(self, text: str) -> Optional[str]:
        # "जो भी available हो" — a live caller said exactly this and got a
        # re-ask; earliest open slot is the natural reading.
        if any(w in text.lower() or w in text for w in _ANY_TIME_WORDS):
            return self._match_slot(0)
        pref = _parse_time_pref(text)
        if pref is None:
            if not (_mentions_any(text, _TIMEISH_TOKENS) or _has_digit(text)):
                return None  # off-topic detour → LLM answers, flow stays here
            return self._t(
                "समय समझ नहीं पाई — जैसे बोलिए, 11 बजे या दोपहर 2 बजे, या बोलिए 'कोई भी'।",
                "I didn't catch the time — say for example 11 o'clock or 2 pm, or say 'any'.",
            )
        return self._match_slot(pref)

    def _match_slot(self, pref_minutes: int) -> str:
        """Nearest open slot to the asked time; state the actual slot time
        back so the caller confirms a real slot, never an assumption."""
        s = self.session

        def mins(sl):
            return int(sl["start_time"][:2]) * 60 + int(sl["start_time"][3:5])

        s.chosen_slot = min(s.slots, key=lambda sl: abs(mins(sl) - pref_minutes))
        if s.patient_name is None:
            s.state = "name"
            return self._t("जी। और appointment किस नाम से book करूँ?",
                           "Sure. And whose name should the appointment be under?")
        return self._confirm_prompt()

    async def _on_name(self, text: str) -> str:
        """Capture the patient's name, refusing sentence blobs.

        A live call stored the entire utterance ("Appointment प्रशांत कुमार
        पाल के नाम से Book करिए") as the patient's name, which then poisoned
        the registered-caller greeting on every later call — so an
        unparseable name re-asks instead of falling back to raw text.
        """
        s = self.session
        if "?" in text or _mentions_any(text, ("क्या", "kya", "क्यों", "kyon")):
            return None  # a question, not a name → LLM answers; step stays open
        name = clean_person_name(await _extract("name", text) or "") or clean_person_name(text)
        if name is None:
            s.name_retries += 1
            if s.name_retries >= 3:
                s.state = "idle"
                return self._t(
                    "माफ़ कीजिए, नाम समझ नहीं पा रही हूँ। हेल्पलाइन 8127248127 पर booking हो जाएगी।",
                    "Sorry, I couldn't catch the name. Our helpline 8127248127 can complete the booking.",
                )
            return self._t(
                "माफ़ कीजिए, नाम साफ़ नहीं समझ पाई। सिर्फ अपना नाम बोलिए — जैसे, राहुल शर्मा।",
                "Sorry, I didn't get the name clearly. Please say just the name — for example, Rahul Sharma.",
            )
        s.patient_name = name
        return self._confirm_prompt()

    def _spoken_day(self) -> str:
        d = datetime.strptime(self.session.chosen_date, "%Y-%m-%d")
        if self.session.lang == "en":
            return d.strftime("%A %d %B")
        return f"{_HI_WEEKDAYS.get(d.strftime('%a'), '')} {d.day} तारीख़"

    def _confirm_prompt(self) -> str:
        s = self.session
        s.state = "confirm"
        if s.appt_type == "opd":
            window = (f"{_fmt_time_hi(s.chosen_session['start_time'])} से "
                      f"{_fmt_time_hi(s.chosen_session['end_time'])} तक")
            return self._t(
                f"तो मैं {s.doctor['full_name']} के साथ {self._spoken_day()} की "
                f"OPD का token {s.patient_name} जी के नाम बना दूँ? Session {window} "
                "चलेगा, बारी token number से आएगी। आपकी details Saral के "
                "system में save होंगी — हाँ बोलिए तो confirm करती हूँ।",
                f"So shall I get an OPD token with {s.doctor['full_name']} on "
                f"{self._spoken_day()} under the name {s.patient_name}? The session runs "
                f"{s.chosen_session['start_time']} to {s.chosen_session['end_time']}, and your turn "
                "comes by token number. Your details will be saved with Saral — say yes to confirm.",
            )
        return self._t(
            f"तो मैं {s.doctor['full_name']} के साथ {self._spoken_day()}, "
            f"{_fmt_time_hi(s.chosen_slot['start_time'])} की tele-consultation "
            f"{s.patient_name} जी के नाम book कर दूँ? आपकी details Saral के "
            "system में save होंगी — हाँ बोलिए तो confirm करती हूँ।",
            f"So shall I book a tele-consultation with {s.doctor['full_name']} on "
            f"{self._spoken_day()} at {s.chosen_slot['start_time']} under the name "
            f"{s.patient_name}? Your details will be saved with Saral — say yes to confirm.",
        )

    async def _on_confirm(self, text: str) -> Optional[str]:
        s = self.session
        yn = await _yes_no(text)
        if yn == "no":
            s.state = "idle"
            return _CANCEL_MSG[s.lang]
        if yn != "yes":
            # A question at the confirm step ("fees कितनी है?") goes to the
            # LLM with full context; the confirm stays pending for the next
            # हाँ/नहीं. Short non-answers get the explicit re-ask.
            if "?" in text or _mentions_any(text, ("क्या", "kya", "कैसे", "kaise", "कितन", "kitn")):
                return None
            return self._t("Confirm करने के लिए हाँ बोलिए, या cancel करने के लिए नहीं।",
                           "Say yes to confirm, or no to cancel.")

        phone_digits = "".join(ch for ch in (s.caller_phone or "") if ch.isdigit())[-10:]
        if len(phone_digits) != 10:
            s.state = "idle"
            return _FAIL_MSG[s.lang]
        # The spoken "हाँ" to the save-details question IS the consent capture
        # (informed, per-booking); the portal stamps the policy version.
        if s.appt_type == "opd":
            return await self._book_opd_token(phone_digits)
        return await self._book_tele_slot(phone_digits)

    async def _book_opd_token(self, phone_digits: str) -> str:
        """OPD = FCFS token queue: the result is a token number + queue
        position + ETA, never a fixed time."""
        s = self.session
        data, status = await _post_full(
            "/api/voice/booking/opd",
            {
                "session_id": s.chosen_session["id"],
                "patient_name": s.patient_name,
                "patient_phone": phone_digits,
                # Family-member pick — the backend re-validates the id
                # against this phone's roster before booking.
                "patient_id": (s.member or {}).get("id"),
                "chief_complaint": f"Aria voice booking — {s.specialty or 'OPD'}",
            },
            headers={"X-Voice-Ingest-Secret": os.getenv("VOICE_INGEST_SECRET", "")},
        )
        if status in (200, 201) and data:
            token = data["token_number"]
            qpos = data.get("queue_position") or token
            eta = data.get("estimated_visit_time") or ""
            eta_hm = eta[11:16] if len(eta) >= 16 else ""
            eta_part = f", अनुमानित समय करीब {_fmt_time_hi(eta_hm)}" if eta_hm else ""
            s.state = "done"
            s.last_result = {
                "type": "opd", "doctor": s.doctor["full_name"],
                "when": self._spoken_day(), "token": token,
            }
            return self._t(
                f"बधाई हो! {s.doctor['full_name']} के साथ {self._spoken_day()} की OPD का "
                f"token number {token} बन गया। कतार में आपका स्थान {qpos}{eta_part}। "
                "कृपया 15 मिनट पहले पहुँचिए। और किसी चीज़ में मदद करूँ?",
                f"Done! Your OPD token with {s.doctor['full_name']} on {self._spoken_day()} is "
                f"number {token}, queue position {qpos}. Please arrive 15 minutes early. "
                "Anything else I can help with?",
            )
        if status == 409:
            # Speak the guard's ACTUAL reason — a live call hit the
            # active-bookings cap and was told "session भर गया", which reads
            # as a system fault instead of a policy.
            detail = str((data or {}).get("detail") or "").lower()
            if "upcoming appointment" in detail or "already have" in detail:
                s.state = "idle"
                return self._t(
                    "माफ़ कीजिए, आपकी पहले से कई appointments book हैं, इसलिए नई "
                    "booking नहीं हो सकती। आप बोल सकते हैं — cancel my appointment — "
                    "या हेल्पलाइन 8127248127 पर बात कर सकते हैं।",
                    "Sorry, you already have several booked appointments, so I can't book a new "
                    "one. You can say — cancel my appointment — or call our helpline 8127248127.",
                )
            s.opd_sessions = [x for x in s.opd_sessions if x is not s.chosen_session]
            if s.opd_sessions:
                s.state = "opd_day"
                if "overlap" in detail:
                    return self._t(
                        "माफ़ कीजिए, उसी समय आपकी एक और appointment पहले से है। कोई और दिन बताइए?",
                        "Sorry, you already have another appointment at that time. Another day?",
                    )
                return self._t("माफ़ कीजिए, वह session अभी भर गया है। कोई और दिन बताइए?",
                               "Sorry, that session just filled up. Another day?")
        s.state = "idle"
        return _FAIL_MSG[s.lang]

    async def _book_tele_slot(self, phone_digits: str) -> str:
        s = self.session
        result = await _post(
            "/api/aria/booking/confirm",
            {
                "doctor_id": s.doctor["id"],
                "slot_id": s.chosen_slot["id"],
                "chief_complaint": f"Aria voice booking — {s.specialty or 'consultation'}",
                "patient_name": s.patient_name,
                "patient_phone": phone_digits,
                # Family-member pick — ownership re-validated server-side.
                "patient_id": (s.member or {}).get("id"),
                "appt_type": "teleconsult",
                "language": "hi",
                "consent_given": True,
            },
        )
        if result and result.get("success"):
            ref = result.get("booking_reference")
            s.state = "done"
            s.last_result = {
                "type": "tele", "doctor": s.doctor["full_name"],
                "when": f"{self._spoken_day()}, {_fmt_time_hi(s.chosen_slot['start_time'])}",
                "ref": ref or "—",
            }
            ref_part = self._t(f" आपका booking reference है {ref}।" if ref else "",
                               f" Your booking reference is {ref}." if ref else "")
            return self._t(
                f"बधाई हो, tele-consultation confirm हो गई!{ref_part} और किसी चीज़ में मदद करूँ?",
                f"Done — your tele-consultation is confirmed!{ref_part} Anything else?",
            )
        # Slot taken / overlapping booking — a live call dead-ended here and
        # then restarted from specialty. Stay on this doctor+day instead.
        logger.warning(f"booking confirm failed: {str((result or {}).get('message'))[:120]}")
        s.slots = [x for x in s.slots if x is not s.chosen_slot]
        if s.slots:
            s.state = "time"
            return self._t(
                "माफ़ कीजिए, वह समय book नहीं हो पाया — शायद उसी समय आपकी कोई और "
                "booking है। उस दिन और slots हैं — कोई और समय बताइए, या बोलिए 'कोई भी'।",
                "Sorry, that time couldn't be booked — you may already have a booking then. "
                "There are more slots that day — say another time, or say 'any'.",
            )
        s.state = "idle"
        return _FAIL_MSG[s.lang]
