"""Voice-driven booking slot extractors.

Each function takes a raw utterance (the STT output of one patient
voice turn) and returns the canonical value the booking pipeline
expects, plus a confidence score.

Devanagari tokenization gotcha
------------------------------
Python's ``re.findall(r"\\w+", text)`` splits Devanagari conjuncts
(``हाँ`` → ``ह``) on the linux build we ship — the chandrabindu and
several other matras don't match ``\\w`` under the default locale.
**Always use** :func:`_tokenize` below for tokenization — it splits on
whitespace and strips trailing ASCII punctuation, preserving conjuncts
intact.

Why slot extraction lives here and not in ``aria/nodes.py``
-----------------------------------------------------------
The conversational booking state machine lives on the frontend in
``useVoiceBooking``. The backend's job is to be a stateless extractor:
"given this raw text and the field I'm trying to fill, what's the
canonical value?" Keeping the state machine on the client means each
turn is a quick HTTP round-trip and we don't need a session-state
table for in-flight bookings.

What each extractor does
------------------------
* :func:`extract_specialty` — fuzzy-matches against the ``specialties``
  catalogue (English + Hindi names + common synonyms like "heart" →
  "Cardiology").
* :func:`extract_city`     — matches against the unique set of
  ``hospitals.city`` values, both English and Hindi forms.
* :func:`extract_date`     — parses "today", "tomorrow", "Monday",
  "कल", "सोमवार", and DD/MM/YYYY into ISO ``YYYY-MM-DD``. Times are
  not handled here — slots are picked from the API list.
* :func:`extract_phone`    — collects digits 0-9 from English words
  ("nine", "eight" …), Hindi words ("नौ", "आठ" …), Devanagari numerals
  (०-९), or already-numeric input. Returns the 10-digit Indian mobile
  number or ``None``.
* :func:`extract_name`     — strips filler phrases ("my name is X",
  "I am X", "मेरा नाम X है") and returns the residual.
* :func:`extract_yes_no`   — yes / haan / ji / OK / right / "हाँ" /
  "जी" / "बिलकुल" etc.
* :func:`extract_index`    — "1" / "first" / "next" / "एक" / "पहला" /
  "दूसरा" → "0" / "1" / "2".
* :func:`extract_complaint` — pass-through with light filler trim.

Heuristics + fuzzy matching
---------------------------
We use :func:`difflib.SequenceMatcher` for fuzzy matching against
small catalogues (specialties have 23 rows, cities 3-5). It's good
enough and keeps the dependency list small. No external NLP libraries.
"""

from __future__ import annotations

import re
from datetime import date, datetime, timedelta
from difflib import SequenceMatcher
from typing import Optional

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.hospital import Hospital
from app.models.specialty import Specialty

log = structlog.get_logger()


# ── Tokenizer (Devanagari-safe) ───────────────────────────────────────


# The danda "।"/"॥" matter: Sarvam STT ends Hindi sentences with "।", and a
# live caller's "हां।" failed yes-detection (token kept the danda), looping
# the voicebot's confirm step on "हाँ या नहीं?".
_PUNCT = ".,;:!?\"'()[]{}—-–।॥…"


def _tokenize(text: str) -> list[str]:
    """Split on whitespace and strip trailing punctuation.

    Replacement for ``re.findall(r"\\w+", text)`` which breaks Devanagari
    conjuncts on at least one of the Python builds we run. Returns
    lowercased tokens.
    """
    out: list[str] = []
    for raw in text.split():
        cleaned = raw.strip(_PUNCT).lower()
        if cleaned:
            out.append(cleaned)
    return out


# ── Specialty extraction ──────────────────────────────────────────────


# Common informal → canonical specialty mappings. Resolved BEFORE the
# fuzzy-match step so "heart doctor" matches "Cardiology" instead of
# silently picking the closest specialty by edit distance.
SPECIALTY_SYNONYMS: dict[str, str] = {
    # English
    "heart":         "cardiology",
    "heart doctor":  "cardiology",
    "brain":         "neurology",
    "brain doctor":  "neurology",
    "bones":         "orthopedics",
    "bone":          "orthopedics",
    "bone doctor":   "orthopedics",
    "ortho":         "orthopedics",
    "lung":          "pulmonology",
    "lungs":         "pulmonology",
    "chest":         "pulmonology",
    "stomach":       "gastroenterology",
    "gut":           "gastroenterology",
    "digestive":     "gastroenterology",
    "diabetes":      "endocrinology",
    "thyroid":       "endocrinology",
    "kidney":        "nephrology",
    "kidneys":       "nephrology",
    "skin":          "dermatology",
    "child":         "pediatrics",
    "children":      "pediatrics",
    "kids":          "pediatrics",
    "baby":          "pediatrics",
    "women":         "gynecology",
    "pregnancy":     "obstetrics & gynecology",
    "eye":           "ophthalmology",
    "eyes":          "ophthalmology",
    "ent":           "ent",
    "ear":           "ent",
    "throat":        "ent",
    "cancer":        "oncology",
    "tumor":         "oncology",
    # Hindi (transliterated + Devanagari)
    "दिल":           "cardiology",
    "हृदय":          "cardiology",
    "हृदय रोग":      "cardiology",
    "दिमाग":         "neurology",
    "मस्तिष्क":      "neurology",
    "हड्डी":         "orthopedics",
    "हड्डियाँ":      "orthopedics",
    "फेफड़े":        "pulmonology",
    "फेफड़ा":        "pulmonology",
    "पेट":           "gastroenterology",
    "मधुमेह":        "endocrinology",
    "डायबिटीज":      "endocrinology",
    "गुर्दा":        "nephrology",
    "किडनी":         "nephrology",
    "त्वचा":         "dermatology",
    "बच्चा":         "pediatrics",
    "बच्चे":         "pediatrics",
    "महिला":         "gynecology",
    "आँख":           "ophthalmology",
    "आंख":           "ophthalmology",
    "कान":           "ent",
    "गला":           "ent",
    "कैंसर":         "oncology",
}


async def extract_specialty(
    text: str, locale: str, db: AsyncSession
) -> tuple[Optional[str], float, list[str]]:
    """Resolve a specialty name from a free-form utterance.

    Returns ``(canonical_name, confidence, alternatives)``. The canonical
    name is the English ``Specialty.name_en`` because that's what
    ``ariaApi.bookingSearch`` expects regardless of UI locale.

    Strategy:
      1. Strip the utterance to lowercase.
      2. Check the synonym dictionary FIRST — short tokens like "heart"
         get a direct mapping instead of fuzzy-matching to whichever
         specialty starts with H.
      3. Fall back to fuzzy match against ``name_en`` + ``name_hi``
         using :class:`difflib.SequenceMatcher`. Pick the best match
         if ratio >= 0.6.
    """
    cleaned = text.strip().lower()
    if not cleaned:
        return None, 0.0, []

    # Step 1: synonym dictionary
    for kw, canonical in SPECIALTY_SYNONYMS.items():
        if kw in cleaned:
            row = (
                await db.execute(
                    select(Specialty).where(
                        Specialty.name_en.ilike(canonical),
                    )
                )
            ).scalars().first()
            if row:
                return row.name_en, 0.95, []

    # Step 2: fuzzy match against the catalogue.
    rows = (await db.execute(select(Specialty))).scalars().all()
    scored: list[tuple[float, str]] = []
    for row in rows:
        candidates = [row.name_en.lower(), row.name_hi.lower()]
        best = max(SequenceMatcher(None, cleaned, c).ratio() for c in candidates)
        scored.append((best, row.name_en))
    scored.sort(reverse=True)
    if scored and scored[0][0] >= 0.6:
        top = scored[0][1]
        alternatives = [name for r, name in scored[1:4] if r >= 0.4]
        return top, scored[0][0], alternatives
    return None, scored[0][0] if scored else 0.0, [s[1] for s in scored[:3]]


# ── City extraction ───────────────────────────────────────────────────


# Hindi names → English canonical names for the cities Regency serves.
CITY_HINDI_MAP: dict[str, str] = {
    "कानपुर":   "Kanpur",
    "लखनऊ":    "Lucknow",
    "गोरखपुर":  "Gorakhpur",
}


async def extract_city(
    text: str, locale: str, db: AsyncSession
) -> tuple[Optional[str], float, list[str]]:
    """Resolve a city name from a free-form utterance.

    Returns ``(canonical_city, confidence, alternatives)``. Uses the
    unique set of ``Hospital.city`` values as the catalogue (so we
    don't need a separate cities table).
    """
    cleaned = text.strip()
    lower = cleaned.lower()
    if not cleaned:
        return None, 0.0, []

    # Direct Hindi mapping.
    for hi, en in CITY_HINDI_MAP.items():
        if hi in cleaned:
            return en, 0.98, []

    # Catalogue of canonical cities (unique by ``Hospital.city``).
    rows = (await db.execute(select(Hospital.city).distinct())).scalars().all()
    cities = [c for c in rows if c]

    # Exact substring match wins.
    for c in cities:
        if c.lower() in lower:
            return c, 0.95, []

    # Fuzzy match.
    scored = sorted(
        [(SequenceMatcher(None, lower, c.lower()).ratio(), c) for c in cities],
        reverse=True,
    )
    if scored and scored[0][0] >= 0.6:
        return scored[0][1], scored[0][0], [c for _, c in scored[1:4]]
    return None, scored[0][0] if scored else 0.0, [c for _, c in scored[:3]]


# ── Date extraction ───────────────────────────────────────────────────


WEEKDAYS_EN = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
WEEKDAYS_HI = ["सोमवार", "मंगलवार", "बुधवार", "गुरुवार", "शुक्रवार", "शनिवार", "रविवार"]

# Direct day-offset keywords.
DAY_OFFSETS = {
    "today":           0, "आज":     0,
    "tomorrow":        1, "कल":     1,    # NB: "कल" can also mean "yesterday"
                                            # but in a booking context the
                                            # forward-looking sense always wins.
    "day after tomorrow": 2, "परसों": 2,
}


def extract_date(text: str, locale: str) -> tuple[Optional[str], float, list[str]]:
    """Parse a date utterance into ISO ``YYYY-MM-DD``.

    Strategy (first match wins):
      1. Direct keyword: today / tomorrow / day after tomorrow / आज / कल /
         परसों.
      2. Weekday name (English or Hindi) — resolves to the NEXT occurrence
         of that weekday, never today (booking always wants a future slot).
      3. Numeric date in ``DD/MM/YYYY`` or ``DD-MM-YYYY``.
      4. Numeric date in ``DD MONTH`` (with English month name).
    """
    cleaned = text.strip().lower()
    if not cleaned:
        return None, 0.0, []
    today = date.today()

    # 1. Keyword
    for kw, offset in DAY_OFFSETS.items():
        if kw in cleaned:
            return (today + timedelta(days=offset)).isoformat(), 0.95, []

    # 2. Weekday
    weekdays = [(w, i) for i, w in enumerate(WEEKDAYS_EN)] + [(w, i) for i, w in enumerate(WEEKDAYS_HI)]
    for w, idx in weekdays:
        if w in cleaned:
            delta = (idx - today.weekday()) % 7
            if delta == 0:
                delta = 7        # never "today" — caller asked for a future slot
            return (today + timedelta(days=delta)).isoformat(), 0.9, []

    # 3. DD/MM/YYYY or DD-MM-YYYY
    m = re.search(r"\b(\d{1,2})[/\-\.](\d{1,2})(?:[/\-\.](\d{2,4}))?\b", cleaned)
    if m:
        try:
            d, mo, y = int(m.group(1)), int(m.group(2)), m.group(3)
            year = today.year if y is None else (int(y) if len(y) == 4 else 2000 + int(y))
            parsed = date(year, mo, d)
            if parsed < today:
                # The user probably meant next year (booking is forward-looking).
                parsed = date(year + 1, mo, d)
            return parsed.isoformat(), 0.85, []
        except ValueError:
            pass

    # 4. "23 may" / "23rd may"
    m = re.search(
        r"\b(\d{1,2})(?:st|nd|rd|th)?\s+"
        r"(jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|jun(?:e)?|"
        r"jul(?:y)?|aug(?:ust)?|sep(?:tember)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?)\b",
        cleaned,
    )
    if m:
        d = int(m.group(1))
        month_token = m.group(2)[:3]
        months = {"jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
                  "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12}
        mo = months.get(month_token)
        if mo:
            try:
                parsed = date(today.year, mo, d)
                if parsed < today:
                    parsed = date(today.year + 1, mo, d)
                return parsed.isoformat(), 0.85, []
            except ValueError:
                pass
    return None, 0.0, []


# ── Phone extraction ─────────────────────────────────────────────────


# Word → digit mappings. Both English (one/two…) and Hindi (एक/दो…)
# plus colloquial English ("oh" for zero).
DIGIT_WORDS_EN = {
    "zero": "0", "oh": "0", "o": "0",
    "one": "1", "two": "2", "three": "3", "four": "4",
    "five": "5", "six": "6", "seven": "7", "eight": "8", "nine": "9",
    # Double / triple are common in phone-number dictation in India.
    "double": "__double__",   # special marker — handled in post-processing
    "triple": "__triple__",
}
DIGIT_WORDS_HI = {
    "शून्य": "0", "जीरो": "0",
    "एक": "1", "दो": "2", "तीन": "3", "चार": "4",
    "पाँच": "5", "पांच": "5", "छह": "6", "छ": "6",
    "सात": "7", "आठ": "8", "नौ": "9",
}
# Devanagari numerals.
DEV_NUMERALS = str.maketrans("०१२३४५६७८९", "0123456789")


def extract_phone(text: str, locale: str) -> tuple[Optional[str], float, list[str]]:
    """Pull a 10-digit Indian mobile number from a free-form utterance.

    Accepts any mix of:
      - raw digits ("9876543210"),
      - English number words ("nine eight seven six…"),
      - Hindi number words ("नौ आठ सात…"),
      - Devanagari numerals ("९८७६५४३२१०"),
      - "double 9" / "triple 8" colloquialisms,
      - filler ("my number is …", "मेरा नंबर …", commas, spaces).

    Returns the 10-digit string if exactly 10 digits found, else
    ``None`` with the count we did find in ``alternatives`` so the
    caller can decide whether to read back ("I heard 9 digits, can you
    repeat?") or hard-fail.
    """
    if not text:
        return None, 0.0, []

    # 1. Normalise Devanagari numerals to Arabic.
    normalised = text.translate(DEV_NUMERALS)

    # 2. Token-walk for word digits with double/triple handling.
    tokens = _tokenize(normalised)
    digits: list[str] = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        # Direct digit characters.
        if tok.isdigit():
            digits.extend(list(tok))
            i += 1
            continue
        # English word digits.
        if tok in DIGIT_WORDS_EN:
            mapped = DIGIT_WORDS_EN[tok]
            if mapped == "__double__" and i + 1 < len(tokens) and tokens[i + 1] in DIGIT_WORDS_EN:
                nxt = DIGIT_WORDS_EN[tokens[i + 1]]
                if nxt.isdigit():
                    digits.extend([nxt, nxt])
                    i += 2
                    continue
            elif mapped == "__triple__" and i + 1 < len(tokens) and tokens[i + 1] in DIGIT_WORDS_EN:
                nxt = DIGIT_WORDS_EN[tokens[i + 1]]
                if nxt.isdigit():
                    digits.extend([nxt, nxt, nxt])
                    i += 2
                    continue
            elif mapped.isdigit():
                digits.append(mapped)
                i += 1
                continue
        # Hindi word digits.
        if tok in DIGIT_WORDS_HI:
            digits.append(DIGIT_WORDS_HI[tok])
            i += 1
            continue
        i += 1

    raw = "".join(digits)
    # Trim a leading "91" / "+91" country code if it slipped in.
    if len(raw) == 12 and raw.startswith("91"):
        raw = raw[2:]
    if len(raw) == 11 and raw.startswith("0"):
        raw = raw[1:]

    if len(raw) == 10 and raw[0] in "6789":
        return raw, 0.95, []
    # Not a valid 10-digit Indian mobile. Surface how many digits we
    # captured so the UI can say "I heard 9 digits, try again."
    return None, 0.0, [str(len(raw))]


def extract_otp(text: str, locale: str) -> tuple[Optional[str], float, list[str]]:
    """Pull a 4-digit OTP from a spoken utterance (Phase 3 — voice identity).

    Same digit-walk as :func:`extract_phone` (raw digits, English/Hindi
    number words, Devanagari numerals, "double"/"triple" colloquialisms) —
    just a different target length and no leading-digit constraint (an OTP
    can start with 0, a phone number can't).
    """
    if not text:
        return None, 0.0, []

    normalised = text.translate(DEV_NUMERALS)
    tokens = _tokenize(normalised)
    digits: list[str] = []
    i = 0
    while i < len(tokens):
        tok = tokens[i]
        if tok.isdigit():
            digits.extend(list(tok))
            i += 1
            continue
        if tok in DIGIT_WORDS_EN:
            mapped = DIGIT_WORDS_EN[tok]
            if mapped == "__double__" and i + 1 < len(tokens) and tokens[i + 1] in DIGIT_WORDS_EN:
                nxt = DIGIT_WORDS_EN[tokens[i + 1]]
                if nxt.isdigit():
                    digits.extend([nxt, nxt])
                    i += 2
                    continue
            elif mapped == "__triple__" and i + 1 < len(tokens) and tokens[i + 1] in DIGIT_WORDS_EN:
                nxt = DIGIT_WORDS_EN[tokens[i + 1]]
                if nxt.isdigit():
                    digits.extend([nxt, nxt, nxt])
                    i += 2
                    continue
            elif mapped.isdigit():
                digits.append(mapped)
                i += 1
                continue
        if tok in DIGIT_WORDS_HI:
            digits.append(DIGIT_WORDS_HI[tok])
            i += 1
            continue
        i += 1

    raw = "".join(digits)
    if len(raw) == 4:
        return raw, 0.95, []
    # Surface how many digits we caught so the UI can read back "I heard
    # 3 digits, please say all 4" instead of a bare retry.
    return None, 0.0, [str(len(raw))]


# ── Name extraction ──────────────────────────────────────────────────


# Phrases to strip off the start of a name utterance.
NAME_PREFIXES = [
    "my name is",
    "this is",
    "i am",
    "i'm",
    "मेरा नाम",
    "मेरा नाम है",
    "मैं हूँ",
    "नाम",
]


def extract_name(text: str, locale: str) -> tuple[Optional[str], float, list[str]]:
    """Strip filler phrases from a name utterance and return the residual.

    No validation against a name catalogue — names are open-set. The
    confidence is always either 0.0 (empty input) or 0.7 (we got
    *something* back). The UI should ALWAYS verbally read the name
    back for confirmation regardless.
    """
    cleaned = text.strip()
    if not cleaned:
        return None, 0.0, []
    lower = cleaned.lower()
    for prefix in NAME_PREFIXES:
        if lower.startswith(prefix):
            cleaned = cleaned[len(prefix):].strip(" ,.:-")
            break
    # Drop trailing "है" / "hai" / Hindi sentence-end particles.
    cleaned = re.sub(r"\s+(है|hai|hai\.)$", "", cleaned, flags=re.IGNORECASE).strip()
    if not cleaned or len(cleaned) > 80:
        return None, 0.0, []
    return cleaned.title(), 0.7, []


# ── Yes / No extraction ──────────────────────────────────────────────


YES_TOKENS = {
    "yes", "yeah", "yep", "yup", "ok", "okay", "sure", "confirm", "confirmed",
    "right", "correct", "haan", "han", "ji", "ji haan",
    "हाँ", "हां", "जी", "जी हाँ", "बिल्कुल", "ठीक", "ठीक है", "सही",
}
NO_TOKENS = {
    "no", "nope", "nah", "cancel", "wrong", "incorrect", "stop",
    "nahi", "nahin", "mat", "नहीं", "ना", "नहीँ", "गलत", "रहने दो",
}


def extract_yes_no(text: str, locale: str) -> tuple[Optional[str], float, list[str]]:
    """Detect yes / no in a free-form utterance.

    Returns ``"yes"`` / ``"no"`` / ``None``. Yes/no detection is
    intentionally a separate function (rather than a generic intent
    classifier call) because it's hot-path — every confirmation step
    in voice booking goes through it — and we want it to be
    deterministic + cheap.
    """
    if not text:
        return None, 0.0, []
    lower = text.strip().lower()
    tokens = set(_tokenize(lower))
    if tokens & YES_TOKENS:
        return "yes", 0.9, []
    if tokens & NO_TOKENS:
        return "no", 0.9, []
    # Substring fallback for multi-word phrases.
    for token in YES_TOKENS:
        if " " in token and token in lower:
            return "yes", 0.85, []
    for token in NO_TOKENS:
        if " " in token and token in lower:
            return "no", 0.85, []
    return None, 0.0, []


# ── Index extraction (pick-from-list) ────────────────────────────────


INDEX_WORDS = {
    "first": 0, "1st": 0, "one": 0, "एक": 0, "पहला": 0, "पहली": 0,
    "second": 1, "2nd": 1, "two": 1, "दो": 1, "दूसरा": 1, "दूसरी": 1,
    "third": 2, "3rd": 2, "three": 2, "तीन": 2, "तीसरा": 2, "तीसरी": 2,
    "fourth": 3, "4th": 3, "four": 3, "चार": 3, "चौथा": 3,
    "fifth": 4, "5th": 4, "five": 4, "पाँच": 4, "पांच": 4, "पाँचवाँ": 4,
}


def extract_index(text: str, locale: str) -> tuple[Optional[str], float, list[str]]:
    """Resolve "first" / "1" / "एक" / "next" → ``"0"`` etc.

    Returns the string form of a 0-based index so the caller can use
    it as ``candidates[int(value)]``. "next" / "अगला" specially
    resolves to ``"+1"`` so the caller can advance their cursor
    (the cursor lives on the frontend; the backend is stateless).
    """
    if not text:
        return None, 0.0, []
    lower = text.strip().lower()
    if lower in {"next", "skip", "अगला", "आगे"}:
        return "+1", 0.9, []
    if lower in {"previous", "back", "पीछे", "पहले"}:
        return "-1", 0.9, []
    # Direct digit ("1" / "2" — patients often just say the number).
    m = re.search(r"\b(\d+)\b", lower)
    if m:
        n = int(m.group(1))
        if 1 <= n <= 20:
            return str(n - 1), 0.95, []
    # Word form.
    tokens = _tokenize(lower)
    for tok in tokens:
        if tok in INDEX_WORDS:
            return str(INDEX_WORDS[tok]), 0.9, []
    return None, 0.0, []


# ── Complaint extraction (chief complaint) ───────────────────────────


COMPLAINT_PREFIXES = [
    "my problem is",
    "i have",
    "i am having",
    "मुझे",
    "मेरी समस्या",
    "समस्या",
    "the reason is",
    "reason is",
]


def extract_complaint(text: str, locale: str) -> tuple[Optional[str], float, list[str]]:
    """Light-touch trim of a chief-complaint utterance.

    The chief complaint is open-set free text by design — doctors
    expect to read what the patient said in their own words. We strip
    the most common filler prefixes and length-cap to 500 chars to
    match the booking schema constraint.
    """
    cleaned = text.strip()
    if not cleaned:
        return None, 0.0, []
    lower = cleaned.lower()
    for prefix in COMPLAINT_PREFIXES:
        if lower.startswith(prefix):
            cleaned = cleaned[len(prefix):].strip(" ,.:-")
            break
    cleaned = cleaned[:500]
    if len(cleaned) < 2:
        return None, 0.0, []
    return cleaned, 0.7, []


# ── Public dispatcher ────────────────────────────────────────────────


async def extract(
    field: str,
    text: str,
    locale: str,
    db: AsyncSession,
    candidates: Optional[list[str]] = None,
) -> dict:
    """Single entry point — dispatches to the right extractor by field.

    Returns a dict matching :class:`BookingExtractResponse` so the
    router can pass it through with ``response.model_validate(...)``.
    Wraps each extractor so a typo in the field name surfaces as a
    structured 400, not a 500.
    """
    log.info("booking_voice_extract", field=field, locale=locale, text_len=len(text))

    if field == "specialty":
        v, conf, alts = await extract_specialty(text, locale, db)
    elif field == "city":
        v, conf, alts = await extract_city(text, locale, db)
    elif field == "date":
        v, conf, alts = extract_date(text, locale)
    elif field == "phone":
        v, conf, alts = extract_phone(text, locale)
    elif field == "otp":
        v, conf, alts = extract_otp(text, locale)
    elif field == "name":
        v, conf, alts = extract_name(text, locale)
    elif field == "complaint":
        v, conf, alts = extract_complaint(text, locale)
    elif field == "yes_no":
        v, conf, alts = extract_yes_no(text, locale)
    elif field == "index":
        v, conf, alts = extract_index(text, locale)
        # When a closed-set list of candidates is provided, also try a
        # fuzzy name match — "Dr. Sharma" / "doctor sharma" should
        # resolve to whichever candidate's name contains "sharma".
        if v is None and candidates:
            lower = text.strip().lower()
            for i, c in enumerate(candidates):
                if c.lower() in lower or lower in c.lower():
                    v, conf = str(i), 0.85
                    break
    else:
        raise ValueError(f"Unknown voice booking field: {field!r}")

    return {
        "field": field,
        "value": v,
        "confidence": conf,
        "alternatives": alts,
        "message": None,
    }
