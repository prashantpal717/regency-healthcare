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
_TIMEOUT_SECS = 5.0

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

EMERGENCY_REPLY = (
    "यह emergency हो सकती है — कृपया तुरंत हमारी 24x7 emergency helpline "
    "9228052805 पर call करें, या नज़दीकी Regency emergency में पहुँचें। "
    "देर मत कीजिए।"
)


def detect_emergency(text: str) -> bool:
    """True for red-flag medical phrases that must preempt every other path."""
    if not text:
        return False
    t = text.lower()
    return any(kw in t or kw in text for kw in EMERGENCY_KEYWORDS)


# "Did the caller even try to answer the question we asked?" — when they
# clearly didn't (no slot-relevant tokens), the state machine hands the turn
# to the LLM (which sees the whole conversation) instead of parroting its
# re-ask; the flow stays where it was so the next on-topic reply resumes it.
_DAYISH_TOKENS: tuple = (
    "सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार",
    "somvar", "mangal", "budh", "guru", "shukra", "shani", "ravivar",
    "monday", "tuesday", "wednesday", "thursday", "friday", "saturday",
    "sunday", "कल", "परसों", "parso", "तारीख", "tarikh", "दिन", "din",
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
    patient_name: Optional[str] = None
    registered: bool = False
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


async def _extract(fld: str, text: str, candidates: list[str] | None = None) -> Optional[str]:
    """Portal's Hindi/English field extractor (same one the web voice flow uses)."""
    data = await _post(
        "/api/aria/booking/extract",
        {"field": fld, "text": text, "locale": "hi", "candidates": candidates},
    )
    if data and data.get("value") and float(data.get("confidence") or 0) >= 0.5:
        return str(data["value"])
    return None


async def _lookup_caller(phone: str) -> tuple[bool, Optional[str]]:
    secret = os.getenv("VOICE_INGEST_SECRET", "")
    if not (phone and secret):
        return False, None
    data = await _get(
        "/api/voice/patient-lookup", {"phone": phone},
        headers={"X-Voice-Ingest-Secret": secret},
    )
    if not data:
        return False, None
    # A previously-stored garbage name ("Appointment ...") must not become
    # the greeting; treat it as unregistered so the flow asks properly.
    first = clean_person_name(data.get("first_name") or "")
    return (bool(data.get("registered")) and first is not None), first


_FAIL_MSG = "माफ़ कीजिए, अभी booking system से संपर्क नहीं हो पा रहा। आप हेल्पलाइन 9228052805 पर call कर सकते हैं।"
_CANCEL_MSG = "ठीक है, booking रोक दी। और किसी चीज़ में मदद करूँ?"


class BookingFlow:
    """Drives one call's booking conversation. See module docstring."""

    def __init__(self, caller_phone: Optional[str]):
        self.session = BookingSession(caller_phone=caller_phone)
        self._identity_checked = False
        #: Doctors discussed earlier in THIS call (set by the pipeline
        #: processor each turn, most-recent first). Lets "उनके लिए book कर
        #: दो" and "मल्होत्रा Sir के साथ" resolve without re-asking.
        self.recent_doctors: list[dict] = []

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
        if is_status_query(text):
            if self.session.last_result:
                return self._status_reply()
            if self.session.active:
                return self._progress_reply()
            return None  # nothing booked, nothing in flight → let the LLM say so
        if self.session.active:
            return await self.handle_turn(text)
        if detect_booking_intent(text):
            return await self.start(text)
        return None

    def _status_reply(self) -> str:
        r = self.session.last_result
        if r.get("type") == "opd":
            return (f"जी हाँ, आपकी OPD booking confirm है — token number {r['token']}, "
                    f"{r['doctor']} के साथ {r['when']}। और किसी चीज़ में मदद करूँ?")
        return (f"जी हाँ, आपकी appointment confirm है — reference {r['ref']}, "
                f"{r['doctor']} के साथ {r['when']}। और किसी चीज़ में मदद करूँ?")

    def _progress_reply(self) -> str:
        """Honest mid-flow answer to "is it booked?" — nothing is booked until
        the confirm step succeeds, so say where we actually are."""
        s = self.session
        doctor = s.doctor["full_name"] if s.doctor else "doctor"
        step_prompt = {
            "specialty": "किस specialist से appointment चाहिए?",
            "doctor": "किन doctor से book करूँ?",
            "appt_type": "OPD में आएँगे या tele-consultation लेंगे?",
            "opd_day": "किस दिन का token बना दूँ?",
            "day": "कौन सा दिन ठीक रहेगा?",
            "time": "कौन सा समय ठीक रहेगा?",
            "name": "किस नाम से book करूँ?",
            "confirm": "हाँ बोलिए तो confirm कर दूँ।",
        }.get(s.state, "")
        return (f"अभी नहीं — {doctor} के साथ booking अभी पूरी नहीं हुई है। "
                f"{step_prompt}")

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
        )
        s.state = "specialty"
        s.appt_type = _detect_appt_type(text)
        # Reuse knowledge.py's keyword tables — same extraction the Q&A path
        # trusts, zero extra latency.
        import knowledge
        terms = knowledge.extract_search_terms(text) or {}
        s.specialty = terms.get("specialty")
        s.city = terms.get("city")

        if s.caller_phone and not self._identity_checked:
            self._identity_checked = True
            s.registered, name = await _lookup_caller(s.caller_phone)
            if s.registered:
                s.patient_name = name

        hello = f"जी{' ' + s.patient_name + ' जी' if s.patient_name else ''}, ज़रूर।"

        # Conversation memory: "उनके लिए book कर दो" / "मल्होत्रा Sir से" right
        # after discussing a doctor must not restart from "किस specialist?" —
        # that exact amnesia happened on a live call. A name mention selects
        # directly; a pronoun proposes the doctor in focus for a quick हाँ.
        if not s.specialty and self.recent_doctors:
            named = next(
                (d for d in self.recent_doctors
                 if knowledge.match_person_name(text, d["full_name"])),
                None,
            )
            if named is not None:
                s.doctor = named
                s.specialty = named.get("specialty")
                return f"{hello} " + await self._after_doctor()
            if knowledge.has_pronoun_reference(text):
                focus = self.recent_doctors[0]
                s.doctor_candidate = focus
                s.specialty = focus.get("specialty")
                s.state = "confirm_doctor"
                return (f"{hello} {focus['full_name']} ({focus.get('specialty', '')}, "
                        f"{focus.get('city', '')}) के साथ — ठीक है? हाँ बोलिए तो आगे बढ़ती हूँ।")

        if not s.specialty:
            return f"{hello} किस specialist से appointment चाहिए — जैसे cardiologist, orthopedic?"
        return f"{hello} " + await self._find_doctors()

    async def _on_confirm_doctor(self, text: str) -> Optional[str]:
        """Resolve the proposed pronoun-referent doctor (हाँ / नहीं / a name)."""
        s = self.session
        import knowledge
        named = next(
            (d for d in self.recent_doctors
             if knowledge.match_person_name(text, d["full_name"])),
            None,
        )
        if named is not None:
            s.doctor = named
            s.specialty = named.get("specialty")
            return await self._after_doctor()
        yn = await _extract("yes_no", text)
        if yn == "yes":
            s.doctor = s.doctor_candidate
            return await self._after_doctor()
        if yn == "no":
            s.doctor_candidate = None
            s.specialty = None
            s.state = "specialty"
            return "ठीक है — किस specialist से appointment चाहिए?"
        if "?" in text or _mentions_any(text, ("क्या", "kya", "कितन", "kitn")):
            return None  # question → LLM; proposal stays pending
        return f"{s.doctor_candidate['full_name']} के साथ book करूँ — हाँ या नहीं?"

    async def handle_turn(self, text: str) -> Optional[str]:
        """Dispatch to the current state's handler. A None return means "this
        turn isn't for me" — the caller detoured (question, chit-chat) — and
        the LLM answers it with full conversation context while the flow
        stays parked at the same step."""
        s = self.session
        if _wants_cancel(text):
            s.state = "idle"
            return _CANCEL_MSG
        handler = getattr(self, f"_on_{s.state}", None)
        if handler is None:
            s.state = "idle"
            return _CANCEL_MSG
        return await handler(text)

    # ── per-state handlers ────────────────────────────────────────────────

    async def _on_specialty(self, text: str) -> Optional[str]:
        s = self.session
        import knowledge
        # A doctor's name (either script) answers the question better than a
        # specialty — "मैं तो मल्होत्रा Sir के साथ appointment चाह रहा था"
        # was garbage-matched to a random specialty on a live call.
        named = next(
            (d for d in self.recent_doctors
             if knowledge.match_person_name(text, d["full_name"])),
            None,
        )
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
                return "माफ़ कीजिए, समझ नहीं पाई। कौन से specialist — जैसे cardiologist, dermatologist?"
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
            return _FAIL_MSG
        s.doctors = (data.get("doctors") or [])[:2]
        if not s.doctors:
            s.state = "idle"
            return (f"माफ़ कीजिए, {s.specialty} के लिए अभी कोई doctor available नहीं मिले। "
                    "हेल्पलाइन 9228052805 पर ज़रूर मदद मिल जाएगी।")
        if len(s.doctors) == 1:
            s.doctor = s.doctors[0]
            return await self._after_doctor()
        s.state = "doctor"
        a, b = s.doctors[0], s.doctors[1]
        return (f"{a['full_name']} ({a['city']}) और {b['full_name']} ({b['city']}) available हैं। "
                "किनसे appointment book करूँ?")

    async def _on_doctor(self, text: str) -> Optional[str]:
        s = self.session
        # "जो Kanpur में available हो" — a city here is a search refinement,
        # not a pick (a live call offered Lucknow doctors to a Kanpur caller
        # because the city arrived one turn late). Re-search with it.
        import knowledge
        city = _first_city(text, knowledge.CITY_KEYWORDS)
        if city and city != s.city:
            s.city = city
            return await self._find_doctors()

        names = [d["full_name"] for d in s.doctors]
        tl = text.lower()
        picked = None

        # Ordinals first, parsed HERE: on a live call "दूसरे वाले Dr. निशा
        # पटेल" went to the backend index extractor, came back as index 0,
        # and the WRONG doctor got booked. Explicit ordinal words are
        # unambiguous — never delegate them.
        if _mentions_any(text, _ORDINAL_SECOND) and len(s.doctors) > 1:
            picked = s.doctors[1]
        elif _mentions_any(text, _ORDINAL_FIRST):
            picked = s.doctors[0]

        # Name mention — consonant-skeleton matching works across scripts
        # (STT writes "निशा पटेल"; the record says "Dr. Nisha Patel").
        if picked is None:
            for d in s.doctors:
                if knowledge.match_person_name(text, d["full_name"]):
                    picked = d
                    break

        # Bare agreement ("हाँ", "ठीक है") → the first (top-ranked) option,
        # said back by name so the caller hears exactly who was chosen.
        if picked is None and await _extract("yes_no", text) == "yes":
            picked = s.doctors[0]

        if picked is None:
            # A doctor-ish or picking-ish attempt → clarify; otherwise the
            # caller asked something else (e.g. "दोनों की fees?") → LLM.
            if _mentions_any(text, ("डॉक्टर", "doctor", "dr", "वाले", "wala", "नंबर")):
                return f"पहले वाले — {names[0]} — या दूसरे — {names[1]}?"
            return None
        s.doctor = picked
        return await self._after_doctor()

    async def _after_doctor(self) -> str:
        s = self.session
        if s.appt_type is None:
            s.state = "appt_type"
            return (f"ठीक है, {s.doctor['full_name']}। आप hospital आकर OPD में मिलना चाहेंगे "
                    "या video tele-consultation लेंगे?")
        return await self._offer_availability()

    async def _on_appt_type(self, text: str) -> str:
        s = self.session
        s.appt_type = _detect_appt_type(text)
        if s.appt_type is None:
            # "haan" alone doesn't disambiguate — re-ask with the two options.
            return "OPD में hospital आकर, या video call पर tele-consultation?"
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
            return _FAIL_MSG
        s.opd_sessions = [
            x for x in (data.get("opd_sessions") or [])
            if not x.get("is_full") and x.get("tokens_remaining", 0) > 0
        ]
        if not s.opd_sessions:
            s.state = "idle"
            return (f"{s.doctor['full_name']} की अगले दिनों में कोई OPD session खाली नहीं है। "
                    "हेल्पलाइन 9228052805 पर आगे की जानकारी मिल जाएगी।")

        day_names: list[str] = []
        for x in s.opd_sessions[:5]:
            hi = _HI_WEEKDAYS.get(x.get("weekday", ""), x.get("weekday", ""))
            if hi and hi not in day_names:
                day_names.append(hi)
        first = s.opd_sessions[0]
        window = f"{_fmt_time_hi(first['start_time'])} से {_fmt_time_hi(first['end_time'])} तक"
        s.state = "opd_day"
        return (f"{s.doctor['full_name']} की OPD {', '.join(day_names)} को लगती है, {window}। "
                "OPD token से चलती है — पहले आएँ, पहले पाएँ; कोई fix time slot नहीं होता। "
                "किस दिन का token बना दूँ?")

    async def _on_opd_day(self, text: str) -> Optional[str]:
        s = self.session
        dates = sorted({x["session_date"] for x in s.opd_sessions})
        iso = await _extract("date", text, candidates=list(dates))
        if iso is None or iso not in dates:
            # Only treat it as a failed day-pick if the caller actually
            # talked about a day; otherwise hand the turn to the LLM ("I
            # love you" mid-flow was answered with "वो दिन available नहीं").
            if not (_mentions_any(text, _DAYISH_TOKENS) or _has_digit(text)):
                return None
            ordered = sorted(s.opd_sessions, key=lambda x: x["session_date"])
            names = list(dict.fromkeys(
                _HI_WEEKDAYS.get(x.get("weekday", ""), x.get("weekday", ""))
                for x in ordered[:4]
            ))
            return f"वो दिन OPD में available नहीं है। {', '.join(names)} में से कौन सा दिन ठीक रहेगा?"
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
            return "जी। और token किस नाम से बनाऊँ?"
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
            return _FAIL_MSG
        s.dates = data.get("dates") or []
        if not s.dates:
            s.state = "idle"
            return (f"{s.doctor['full_name']} के अगले 7 दिनों में slots नहीं हैं। "
                    "हेल्पलाइन 9228052805 पर आगे की dates मिल जाएँगी।")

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
        return (f"{s.doctor['full_name']} {kind} के लिए {', '.join(day_names)} को available हैं{rng}। "
                "कौन सा दिन और समय ठीक रहेगा?")

    async def _on_day(self, text: str) -> Optional[str]:
        s = self.session
        iso = await _extract("date", text, candidates=[d["date"] for d in s.dates])
        if iso is None or iso not in {d["date"] for d in s.dates}:
            if not (_mentions_any(text, _DAYISH_TOKENS) or _has_digit(text)):
                return None  # off-topic detour → LLM answers, flow stays here
            names = [_HI_WEEKDAYS.get(d["weekday"], d["weekday"]) for d in s.dates[:3]]
            return f"वो दिन available नहीं है। {', '.join(dict.fromkeys(names))} में से कौन सा दिन ठीक रहेगा?"
        s.chosen_date = iso
        slot_data = await _get(
            "/api/aria/booking/slots", {"doctor_id": s.doctor["id"], "date": iso}
        )
        if not slot_data or not slot_data.get("slots"):
            s.chosen_date = None
            return "उस दिन के slots अभी भर गए हैं। कोई और दिन बताइए?"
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
        return (f"उस दिन {_fmt_time_hi(starts[0])} से {_fmt_time_hi(ends[-1])} तक slots हैं। "
                "कौन सा समय ठीक रहेगा?")

    async def _on_time(self, text: str) -> Optional[str]:
        # "जो भी available हो" — a live caller said exactly this and got a
        # re-ask; earliest open slot is the natural reading.
        if any(w in text.lower() or w in text for w in _ANY_TIME_WORDS):
            return self._match_slot(0)
        pref = _parse_time_pref(text)
        if pref is None:
            if not (_mentions_any(text, _TIMEISH_TOKENS) or _has_digit(text)):
                return None  # off-topic detour → LLM answers, flow stays here
            return "समय समझ नहीं पाई — जैसे बोलिए, 11 बजे या दोपहर 2 बजे, या बोलिए 'कोई भी'।"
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
            return "जी। और appointment किस नाम से book करूँ?"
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
                return ("माफ़ कीजिए, नाम समझ नहीं पा रही हूँ। हेल्पलाइन 9228052805 "
                        "पर booking हो जाएगी।")
            return "माफ़ कीजिए, नाम साफ़ नहीं समझ पाई। सिर्फ अपना नाम बोलिए — जैसे, राहुल शर्मा।"
        s.patient_name = name
        return self._confirm_prompt()

    def _spoken_day(self) -> str:
        d = datetime.strptime(self.session.chosen_date, "%Y-%m-%d")
        return f"{_HI_WEEKDAYS.get(d.strftime('%a'), '')} {d.day} तारीख़"

    def _confirm_prompt(self) -> str:
        s = self.session
        s.state = "confirm"
        if s.appt_type == "opd":
            window = (f"{_fmt_time_hi(s.chosen_session['start_time'])} से "
                      f"{_fmt_time_hi(s.chosen_session['end_time'])} तक")
            return (f"तो मैं {s.doctor['full_name']} के साथ {self._spoken_day()} की "
                    f"OPD का token {s.patient_name} जी के नाम बना दूँ? Session {window} "
                    "चलेगा, बारी token number से आएगी। आपकी details Regency के "
                    "system में save होंगी — हाँ बोलिए तो confirm करती हूँ।")
        return (f"तो मैं {s.doctor['full_name']} के साथ {self._spoken_day()}, "
                f"{_fmt_time_hi(s.chosen_slot['start_time'])} की tele-consultation "
                f"{s.patient_name} जी के नाम book कर दूँ? आपकी details Regency के "
                "system में save होंगी — हाँ बोलिए तो confirm करती हूँ।")

    async def _on_confirm(self, text: str) -> Optional[str]:
        s = self.session
        yn = await _extract("yes_no", text)
        if yn == "no":
            s.state = "idle"
            return _CANCEL_MSG
        if yn != "yes":
            # A question at the confirm step ("fees कितनी है?") goes to the
            # LLM with full context; the confirm stays pending for the next
            # हाँ/नहीं. Short non-answers get the explicit re-ask.
            if "?" in text or _mentions_any(text, ("क्या", "kya", "कैसे", "kaise", "कितन", "kitn")):
                return None
            return "Confirm करने के लिए हाँ बोलिए, या cancel करने के लिए नहीं।"

        phone_digits = "".join(ch for ch in (s.caller_phone or "") if ch.isdigit())[-10:]
        if len(phone_digits) != 10:
            s.state = "idle"
            return _FAIL_MSG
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
            return (f"बधाई हो! {s.doctor['full_name']} के साथ {self._spoken_day()} की OPD का "
                    f"token number {token} बन गया। कतार में आपका स्थान {qpos}{eta_part}। "
                    "कृपया 15 मिनट पहले पहुँचिए। और किसी चीज़ में मदद करूँ?")
        if status == 409:
            # Speak the guard's ACTUAL reason — a live call hit the
            # active-bookings cap and was told "session भर गया", which reads
            # as a system fault instead of a policy.
            detail = str((data or {}).get("detail") or "").lower()
            if "upcoming appointment" in detail or "already have" in detail:
                s.state = "idle"
                return ("माफ़ कीजिए, आपकी पहले से कई appointments book हैं, इसलिए नई "
                        "booking नहीं हो सकती। हेल्पलाइन 9228052805 पर पुरानी booking "
                        "cancel करवा कर दोबारा try कर सकते हैं।")
            s.opd_sessions = [x for x in s.opd_sessions if x is not s.chosen_session]
            if s.opd_sessions:
                s.state = "opd_day"
                if "overlap" in detail:
                    return ("माफ़ कीजिए, उसी समय आपकी एक और appointment पहले से है। "
                            "कोई और दिन बताइए?")
                return ("माफ़ कीजिए, वह session अभी भर गया है। कोई और दिन बताइए?")
        s.state = "idle"
        return _FAIL_MSG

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
            ref_part = f" आपका booking reference है {ref}।" if ref else ""
            return (f"बधाई हो, tele-consultation confirm हो गई!{ref_part} "
                    "और किसी चीज़ में मदद करूँ?")
        # Slot taken / overlapping booking — a live call dead-ended here and
        # then restarted from specialty. Stay on this doctor+day instead.
        logger.warning(f"booking confirm failed: {str((result or {}).get('message'))[:120]}")
        s.slots = [x for x in s.slots if x is not s.chosen_slot]
        if s.slots:
            s.state = "time"
            return ("माफ़ कीजिए, वह समय book नहीं हो पाया — शायद उसी समय आपकी कोई और "
                    "booking है। उस दिन और slots हैं — कोई और समय बताइए, या बोलिए 'कोई भी'।")
        s.state = "idle"
        return _FAIL_MSG
