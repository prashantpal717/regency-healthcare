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

BOOKING_INTENT_KEYWORDS: tuple = (
    "book", "booking", "appointment", "बुक", "बुकिंग", "अपॉइंटमेंट",
    "अपॉइण्टमेंट", "appointment lena", "milna hai", "दिखाना है", "दिखाना चाह",
)

CANCEL_KEYWORDS: tuple = (
    "cancel", "रहने दो", "रहने द", "छोड़ो", "छोड़ द", "मत करो", "नहीं करना",
    "रुक जाओ", "बाद में", "band karo", "बंद करो",
)

_TELE_HINTS = ("tele", "टेली", "video", "वीडियो", "online", "ऑनलाइन", "phone par", "फोन पर")
_OPD_HINTS = ("opd", "ओपीडी", "clinic", "क्लिनिक", "hospital", "अस्पताल", "आकर", "visit")


def _base_url() -> str:
    return os.getenv("PORTAL_BASE_URL", "http://localhost:8000").rstrip("/")


def detect_booking_intent(text: str) -> bool:
    """True when the caller wants to book an appointment."""
    if not text:
        return False
    t = text.lower()
    return any(kw in t for kw in BOOKING_INTENT_KEYWORDS) or any(
        kw in text for kw in BOOKING_INTENT_KEYWORDS
    )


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
    state: str = "idle"  # specialty→doctor→appt_type→day→time→name→confirm→done
    specialty: Optional[str] = None
    city: Optional[str] = None
    doctors: list[dict] = field(default_factory=list)
    doctor: Optional[dict] = None
    appt_type: Optional[str] = None
    dates: list[dict] = field(default_factory=list)      # available-dates rows
    chosen_date: Optional[str] = None                    # YYYY-MM-DD
    slots: list[dict] = field(default_factory=list)      # slot rows for chosen day
    chosen_slot: Optional[dict] = None
    patient_name: Optional[str] = None
    registered: bool = False
    time_range: Optional[str] = None                     # spoken "11 से 2 बजे"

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


async def _post(path: str, payload: dict) -> Optional[dict]:
    try:
        async with aiohttp.ClientSession() as s:
            async with s.post(
                f"{_base_url()}{path}", json=payload,
                timeout=aiohttp.ClientTimeout(total=_TIMEOUT_SECS),
            ) as r:
                return await r.json() if r.status == 200 else None
    except Exception as e:
        logger.warning(f"booking POST {path} failed: {e}")
        return None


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
    return bool(data.get("registered")), data.get("first_name")


_FAIL_MSG = "माफ़ कीजिए, अभी booking system से संपर्क नहीं हो पा रहा। आप हेल्पलाइन 9228052805 पर call कर सकते हैं।"
_CANCEL_MSG = "ठीक है, booking रोक दी। और किसी चीज़ में मदद करूँ?"


class BookingFlow:
    """Drives one call's booking conversation. See module docstring."""

    def __init__(self, caller_phone: Optional[str]):
        self.session = BookingSession(caller_phone=caller_phone)

    @property
    def active(self) -> bool:
        return self.session.active

    async def start(self, text: str) -> str:
        """Enter the flow from the caller's opening utterance, prefilling
        every field the utterance already carries (specialty, city, type)."""
        s = self.session
        s.state = "specialty"
        s.appt_type = _detect_appt_type(text)
        # Reuse knowledge.py's keyword tables — same extraction the Q&A path
        # trusts, zero extra latency.
        import knowledge
        terms = knowledge.extract_search_terms(text) or {}
        s.specialty = terms.get("specialty")
        s.city = terms.get("city")

        if s.caller_phone:
            s.registered, name = await _lookup_caller(s.caller_phone)
            if s.registered:
                s.patient_name = name

        hello = f"जी{' ' + s.patient_name + ' जी' if s.patient_name else ''}, ज़रूर।"
        if not s.specialty:
            return f"{hello} किस specialist से appointment चाहिए — जैसे cardiologist, orthopedic?"
        return f"{hello} " + await self._find_doctors()

    async def handle_turn(self, text: str) -> str:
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

    async def _on_specialty(self, text: str) -> str:
        s = self.session
        import knowledge
        terms = knowledge.extract_search_terms(text) or {}
        s.specialty = terms.get("specialty") or await _extract("specialty", text)
        s.city = s.city or terms.get("city")
        if s.appt_type is None:
            s.appt_type = _detect_appt_type(text)
        if not s.specialty:
            return "माफ़ कीजिए, समझ नहीं पाई। कौन से specialist — जैसे cardiologist, dermatologist?"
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

    async def _on_doctor(self, text: str) -> str:
        s = self.session
        names = [d["full_name"] for d in s.doctors]
        tl = text.lower()
        picked = None

        # Name mention wins — it's the least ambiguous signal.
        for d in s.doctors:
            parts = [p for p in d["full_name"].lower().replace("dr.", "").split() if len(p) > 2]
            if any(p in tl for p in parts):
                picked = d
                break

        # Ordinal/index ("पहले वाले", "second") — but only when the utterance
        # actually carries an ordinal cue. The extract endpoint over-matches
        # bare agreement ("हाँ, कर दो" → index 1), which silently picked the
        # wrong doctor on a dry run, so gate it on an explicit cue.
        if picked is None and any(
            cue in tl or cue in text
            for cue in ("पहल", "पहला", "दूसर", "first", "second", "1", "2", "एक", "दो नंबर")
        ):
            idx = await _extract("index", text, candidates=names)
            if idx is not None and idx.isdigit() and int(idx) < len(s.doctors):
                picked = s.doctors[int(idx)]

        # Bare agreement ("हाँ", "ठीक है") → the first (top-ranked) option,
        # said back by name so the caller hears exactly who was chosen.
        if picked is None and await _extract("yes_no", text) == "yes":
            picked = s.doctors[0]

        if picked is None:
            return f"पहले वाले — {names[0]} — या दूसरे — {names[1]}?"
        s.doctor = picked
        return await self._after_doctor()

    async def _after_doctor(self) -> str:
        s = self.session
        if s.appt_type is None:
            s.state = "appt_type"
            return (f"ठीक है, {s.doctor['full_name']}। आप hospital आकर OPD में मिलना चाहेंगे "
                    "या video tele-consultation लेंगे?")
        return await self._offer_days()

    async def _on_appt_type(self, text: str) -> str:
        s = self.session
        s.appt_type = _detect_appt_type(text)
        if s.appt_type is None:
            yn = await _extract("yes_no", text)
            # "haan" alone doesn't disambiguate — re-ask with the two options.
            _ = yn
            return "OPD में hospital आकर, या video call पर tele-consultation?"
        return await self._offer_days()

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

    async def _on_day(self, text: str) -> str:
        s = self.session
        iso = await _extract("date", text, candidates=[d["date"] for d in s.dates])
        if iso is None or iso not in {d["date"] for d in s.dates}:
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
        pref = _parse_time_pref(text)
        if pref is not None:
            return self._match_slot(pref)
        s.state = "time"
        starts = sorted(sl["start_time"] for sl in s.slots)
        ends = sorted(sl["end_time"] for sl in s.slots)
        return (f"उस दिन {_fmt_time_hi(starts[0])} से {_fmt_time_hi(ends[-1])} तक slots हैं। "
                "कौन सा समय ठीक रहेगा?")

    async def _on_time(self, text: str) -> str:
        pref = _parse_time_pref(text)
        if pref is None:
            return "समय समझ नहीं पाई — जैसे बोलिए, 11 बजे या दोपहर 2 बजे?"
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
        s = self.session
        name = await _extract("name", text)
        s.patient_name = name or text.strip()[:80]
        return self._confirm_prompt()

    def _confirm_prompt(self) -> str:
        s = self.session
        d = datetime.strptime(s.chosen_date, "%Y-%m-%d")
        weekday = _HI_WEEKDAYS.get(d.strftime("%a"), "")
        kind = "OPD" if s.appt_type == "opd" else "tele-consultation"
        s.state = "confirm"
        return (f"तो मैं {s.doctor['full_name']} के साथ {weekday} {d.day} तारीख़, "
                f"{_fmt_time_hi(s.chosen_slot['start_time'])} की {kind} appointment "
                f"{s.patient_name} जी के नाम book कर दूँ? आपकी details Regency के "
                "system में save होंगी — हाँ बोलिए तो confirm करती हूँ।")

    async def _on_confirm(self, text: str) -> str:
        s = self.session
        yn = await _extract("yes_no", text)
        if yn == "no":
            s.state = "idle"
            return _CANCEL_MSG
        if yn != "yes":
            return "Confirm करने के लिए हाँ बोलिए, या cancel करने के लिए नहीं।"

        phone_digits = "".join(ch for ch in (s.caller_phone or "") if ch.isdigit())[-10:]
        if len(phone_digits) != 10:
            s.state = "idle"
            return _FAIL_MSG
        # The spoken "हाँ" to the save-details question IS the consent capture
        # (informed, per-booking); the portal stamps the policy version.
        result = await _post(
            "/api/aria/booking/confirm",
            {
                "doctor_id": s.doctor["id"],
                "slot_id": s.chosen_slot["id"],
                "chief_complaint": f"Aria voice booking — {s.specialty or 'consultation'}",
                "patient_name": s.patient_name,
                "patient_phone": phone_digits,
                "appt_type": s.appt_type or "opd",
                "language": "hi",
                "consent_given": True,
            },
        )
        s.state = "done"
        if not result or not result.get("success"):
            msg = (result or {}).get("message") or ""
            logger.warning(f"booking confirm failed: {msg[:120]}")
            return ("माफ़ कीजिए, यह slot अभी book नहीं हो पाया। "
                    "हेल्पलाइन 9228052805 पर तुरंत booking हो जाएगी।")
        ref = result.get("booking_reference")
        ref_part = f" आपका booking reference है {ref}।" if ref else ""
        return (f"बधाई हो, appointment confirm हो गई!{ref_part} "
                "और किसी चीज़ में मदद करूँ?")
