"""
Fast, local-only grounding for Aria's responses: knowledge-base lookup plus
doctor search, both designed to finish in low milliseconds so they fit
inside the existing single LLM turn rather than adding a second round-trip
(e.g. LLM function-calling would double our already-too-high latency).

Knowledge base: reads regency_knowledge.md from this same directory by
default (a local copy of the same content the Saral-healthcare platform's
own Aria chat uses, backend/app/aria/retriever.py) -- so this project has no
filesystem dependency on that other repo for KB facts specifically.
REGENCY_KNOWLEDGE_PATH can still point elsewhere if needed. The
trigger-phrase matching step is ported from that file's logic; its BM25
fallback is replaced here with simple term-overlap scoring since the corpus
is the same ~20-33 hand-curated chunks (BM25 is overkill at that scale, and
this avoids adding a new dependency).

Doctor search: the specialty/city keyword extraction is ported verbatim
from backend/app/aria/doctor_lookup.py (extract_search_terms) since it's
pure Python with no DB dependency. The actual doctor data still comes live
from that platform's own POST /api/aria/booking/search endpoint (a plain
DB query, no LLM involved) rather than duplicating its database models
and connection here.
"""

import asyncio
import os
import re
from functools import lru_cache
from pathlib import Path
from typing import Optional

import aiohttp
from loguru import logger

# Single source of truth: the portal's own KB file, one directory up in the
# same monorepo (``backend/knowledge_base/regency_knowledge.md``). The earlier
# standalone repo kept a local copy that could silently drift; now both the web
# Aria-Chat and the phone Aria-Voice read the exact same 33 chunks.
# ``REGENCY_KNOWLEDGE_PATH`` still overrides for ad-hoc testing.
KNOWLEDGE_PATH = os.getenv(
    "REGENCY_KNOWLEDGE_PATH",
    str(Path(__file__).parents[1] / "backend" / "knowledge_base" / "regency_knowledge.md"),
)
def _booking_search_url() -> str:
    """Resolved per call, not at import — import order vs load_dotenv made
    the captured value environment-dependent (host vs container)."""
    return os.getenv(
        "ARIA_BOOKING_SEARCH_URL",
        "http://localhost:8000/api/aria/booking/search",
    )
MAX_TOTAL_CONTEXT_CHARS = 2200  # combined cap across all returned chunks
MAX_CHUNKS_RETURNED = 3
HTTP_TIMEOUT_SECS = 1.5  # never let a slow/dead sibling service stall a turn

_CHUNK_RE = re.compile(
    r"---\s*\n"
    r"CHUNK_ID:\s*(?P<chunk_id>[^\n]+)\n"
    r"INTENT:\s*(?P<intent>[^\n]+)\n"
    r"KEYWORDS:\s*(?P<keywords>[^\n]+)\n"
    r"TRIGGERS:\s*(?P<triggers>[^\n]+)\n"
    r"LANG_ALIASES:\s*(?P<lang_aliases>[^\n]+)\n"
    r"---\s*\n"
    r"(?P<body>.*?)(?=\n---\s*\nCHUNK_ID:|\Z)",
    re.DOTALL,
)


# Common Hindi/English connectives, excluded from term-overlap scoring.
# Found via a live call: "चाहिए" (need/want) alone was enough to tie an
# unrelated cardiologist question to the Emergency chunk's "मदद चाहिए"
# alias, since plain set-intersection (no IDF weighting, unlike real BM25)
# treats a generic word that appears in nearly every chunk the same as a
# specific one. Doesn't affect trigger-phrase matching or doctor-search
# keyword extraction -- both use separate fields/logic.
STOPWORDS = frozenset(
    {
        "में", "है", "के", "का", "की", "को", "से", "हैं", "जो", "थी", "था",
        "हो", "पर", "भी", "ही", "यह", "वह", "और", "या", "नहीं", "तो", "कि",
        "लिए", "साथ", "तक", "चाहिए", "हूँ", "हूं",
        "the", "a", "an", "is", "are", "to", "of", "in", "for", "and", "or",
        "that", "this", "please", "hello", "hi", "help", "want", "need",
        "with", "i", "you", "me", "my", "your",
    }
)


class _Chunk:
    __slots__ = ("chunk_id", "triggers", "body", "terms")

    def __init__(self, chunk_id: str, triggers: list[str], keywords: str, lang_aliases: str, body: str):
        self.chunk_id = chunk_id
        self.triggers = triggers
        self.body = body
        # Include keywords + Hindi/Hinglish aliases in the scored text, same
        # as upstream retriever.py, so a Hindi-only query can still match an
        # English-bodied chunk without a translation step.
        self.terms = set((body + " " + keywords + " " + lang_aliases).lower().split()) - STOPWORDS


def _parse_triggers(raw: str) -> list[str]:
    return [p.strip().strip('"').strip("'").lower() for p in raw.split(",") if p.strip()]


@lru_cache(maxsize=1)
def _load_chunks() -> list[_Chunk]:
    path = Path(KNOWLEDGE_PATH)
    if not path.is_file():
        logger.warning(f"Knowledge base not found at {path} -- KB grounding disabled")
        return []
    raw = path.read_text(encoding="utf-8")
    chunks = [
        _Chunk(
            chunk_id=m.group("chunk_id").strip(),
            triggers=_parse_triggers(m.group("triggers")),
            keywords=m.group("keywords"),
            lang_aliases=m.group("lang_aliases"),
            body=m.group("body").strip(),
        )
        for m in _CHUNK_RE.finditer(raw)
    ]
    logger.info(f"Loaded {len(chunks)} knowledge chunks from {path}")
    return chunks


def _join_chunks(chunks: list[_Chunk]) -> str:
    """Combines chunk bodies up to a total char budget, not a per-chunk one
    -- a single caller question often genuinely needs more than one chunk
    (e.g. "tell me about Kanpur" spans 5 separate Kanpur facility chunks),
    and returning only ever the single best match was silently dropping
    real KB content. The cap is on the total, not unbounded, since every
    extra char here is an extra token the LLM call has to process, and
    that's directly in tension with the separate latency work."""
    parts, total = [], 0
    for chunk in chunks:
        remaining = MAX_TOTAL_CONTEXT_CHARS - total
        if remaining <= 0:
            break
        piece = chunk.body[:remaining]
        parts.append(piece)
        total += len(piece)
    return "\n\n---\n\n".join(parts)


def _trigger_matches(trig: str, query_lower: str) -> bool:
    """Substring match for real trigger phrases; word-boundary match for
    short (≤3 char) triggers — the consent chunk's "no"/"yes" triggers were
    matching inside "know"/"eyes" and a replay of "First I want to know
    about Dr. …" spoke web-chat consent copy into a phone call."""
    if len(trig) > 3:
        return trig in query_lower
    padded = f" {query_lower} "
    return any(
        f"{lhs}{trig}{rhs}" in padded for lhs in " (,.!?\n" for rhs in " (,.!?\n"
    )


def retrieve_knowledge(query: str, skip_fuzzy: bool = False) -> Optional[str]:
    """Sub-millisecond lookup: all trigger-phrase matches, or else the
    top-scoring term-overlap matches (plural, see _join_chunks). ``skip_fuzzy``
    lets a caller that already has a more precise signal (e.g. a confirmed
    doctor-search intent, see get_grounding) skip the fuzzy step -- a real
    call showed it matching an unrelated chunk just because both happened to
    mention "Kanpur", with no actual topical overlap (term-overlap has no
    IDF weighting, unlike real BM25, so a single shared entity word can
    outweigh the rest of the query)."""
    chunks = _load_chunks()
    if not chunks:
        return None

    query_lower = query.lower().strip()
    trigger_hits = [
        c for c in chunks
        if any(_trigger_matches(trig, query_lower) for trig in c.triggers)
    ]
    if trigger_hits:
        return _join_chunks(trigger_hits)

    if skip_fuzzy:
        return None

    query_terms = set(query_lower.split())
    if not query_terms:
        return None
    scored = [(len(query_terms & c.terms), c) for c in chunks]
    scored = [(score, c) for score, c in scored if score >= 2]
    if not scored:
        return None
    scored.sort(key=lambda sc: sc[0], reverse=True)
    return _join_chunks([c for _, c in scored[:MAX_CHUNKS_RETURNED]])


# ---------------------------------------------------------------------------
# Doctor search -- specialty/city keyword tables ported verbatim from
# Saral-healthcare/backend/app/aria/doctor_lookup.py (pure Python there,
# no DB dependency, so safe to copy rather than import across repos/venvs).
# ---------------------------------------------------------------------------

SPECIALTY_KEYWORDS: dict[str, str] = {
    # Cardiology
    "cardio": "cardiology", "heart": "cardiology", "chest pain": "cardiology",
    "angioplasty": "cardiology", "bypass": "cardiology", "pacemaker": "cardiology",
    # Neurology
    "neurology": "neurology", "neuro": "neurology", "stroke": "neurology",
    "epilepsy": "neurology", "headache": "neurology", "migraine": "neurology",
    # Neurosurgery
    "neurosurg": "neurosurgery", "brain surgery": "neurosurgery",
    "spine surgery": "neurosurgery",
    # Orthopedics
    "ortho": "orthopedics", "bone": "orthopedics", "joint": "orthopedics",
    "knee": "orthopedics", "hip": "orthopedics", "fracture": "orthopedics",
    "back pain": "orthopedics", "spine": "orthopedics",
    # Gastroenterology
    "gastro": "gastroenterology", "stomach": "gastroenterology",
    "liver": "gastroenterology", "acidity": "gastroenterology",
    "endoscop": "gastroenterology",
    # Pulmonology
    "lung": "pulmonology", "asthma": "pulmonology", "breath": "pulmonology",
    "pulmo": "pulmonology", "cough": "pulmonology",
    # Endocrinology
    "diabet": "endocrinology", "thyroid": "endocrinology",
    "hormone": "endocrinology", "endocrin": "endocrinology",
    # Nephrology
    "kidney": "nephrology", "dialysis": "nephrology", "renal": "nephrology",
    "nephro": "nephrology",
    # Urology
    "urolog": "urology", "prostate": "urology", "bladder": "urology",
    "stone": "urology",
    # Oncology
    "cancer": "oncology", "oncolog": "oncology", "tumor": "oncology",
    "tumour": "oncology", "chemo": "oncology",
    # Gynecology
    "gyne": "gynecology", "pregnan": "gynecology", "delivery": "gynecology",
    "obstet": "gynecology", "menstr": "gynecology", "ivf": "gynecology",
    "fertility": "gynecology",
    # Pediatrics
    "pediatr": "pediatrics", "paediatr": "pediatrics", "child": "pediatrics",
    "baby": "pediatrics", "newborn": "pediatrics", "kid": "pediatrics",
    # Dermatology
    "skin": "dermatology", "derma": "dermatology", "acne": "dermatology",
    "rash": "dermatology", "eczema": "dermatology",
    # ENT
    "ent": "ent", "ear": "ent", "nose": "ent", "throat": "ent",
    "sinus": "ent", "hearing": "ent",
    # Ophthalmology
    "eye": "ophthalmology", "ophthal": "ophthalmology", "vision": "ophthalmology",
    "cataract": "ophthalmology", "retina": "ophthalmology",
    # Dentistry
    "tooth": "dentistry", "dental": "dentistry", "dentist": "dentistry",
    # Rheumatology
    "arthrit": "rheumatology", "rheuma": "rheumatology", "joint pain": "rheumatology",
    # Plastic surgery
    "plastic surg": "plastic-surgery", "cosmetic": "plastic-surgery",
    "reconstruct": "plastic-surgery", "cosmetic surg": "plastic-surgery",
    # General medicine
    "general phys": "general-medicine", "general medic": "general-medicine",
    "fever": "general-medicine", "physician": "general-medicine",
    "family doctor": "general-medicine", "family physician": "general-medicine",
    # Emergency
    "emergency": "emergency", "trauma": "emergency", "casualty": "emergency",
}

SPECIALTY_KEYWORDS_HI: dict[str, str] = {
    # Cardiology
    "हृदय रोग": "cardiology", "हृदय": "cardiology",
    "दिल का दौरा": "cardiology", "दिल": "cardiology",
    "हार्ट": "cardiology", "कार्डियो": "cardiology",
    "सीने में दर्द": "cardiology",
    "कार्डियोलॉजी": "cardiology", "कार्डियोलॉजिस्ट": "cardiology",
    "हृदय रोग विशेषज्ञ": "cardiology", "दिल के डॉक्टर": "cardiology",
    # Neurology
    "तंत्रिका": "neurology", "मस्तिष्क": "neurology",
    "दिमाग": "neurology", "नस": "neurology",
    "सिरदर्द": "neurology", "माइग्रेन": "neurology",
    "मिर्गी": "neurology", "स्ट्रोक": "neurology",
    "न्यूरो": "neurology", "न्यूरोलॉजी": "neurology",
    "न्यूरोलॉजिस्ट": "neurology",
    # Neurosurgery
    "न्यूरो सर्जरी": "neurosurgery", "ब्रेन सर्जरी": "neurosurgery",
    "न्यूरोसर्जरी": "neurosurgery", "न्यूरोसर्जन": "neurosurgery",
    "न्यूरो सर्जन": "neurosurgery", "दिमाग के सर्जन": "neurosurgery",
    # Orthopedics
    "हड्डी रोग": "orthopedics", "हड्डी": "orthopedics",
    "जोड़ों का दर्द": "orthopedics", "जोड़": "orthopedics",
    "घुटना": "orthopedics", "कूल्हा": "orthopedics",
    "कमर दर्द": "orthopedics", "पीठ दर्द": "orthopedics",
    "फ्रैक्चर": "orthopedics", "रीढ़": "orthopedics",
    "ऑर्थो": "orthopedics", "आर्थो": "orthopedics",
    "ऑर्थोपेडिक": "orthopedics", "ऑर्थोपेडिक्स": "orthopedics",
    "ऑर्थोपेडिस्ट": "orthopedics", "आर्थोपेडिक": "orthopedics",
    "हड्डी विशेषज्ञ": "orthopedics", "हड्डी के डॉक्टर": "orthopedics",
    # Gastroenterology
    "पेट रोग": "gastroenterology", "पेट": "gastroenterology",
    "लिवर": "gastroenterology", "जिगर": "gastroenterology",
    "गैस्ट्रो": "gastroenterology", "एसिडिटी": "gastroenterology",
    "गैस्ट्रोएंटेरोलॉजी": "gastroenterology",
    "गैस्ट्रोएंटेरोलॉजिस्ट": "gastroenterology",
    "जठरांत्र": "gastroenterology", "पेट के डॉक्टर": "gastroenterology",
    # Pulmonology
    "फेफड़े": "pulmonology", "फेफड़ा": "pulmonology",
    "दमा": "pulmonology", "अस्थमा": "pulmonology",
    "सांस": "pulmonology", "श्वास": "pulmonology",
    "खांसी": "pulmonology", "खाँसी": "pulmonology",
    "पल्मोनोलॉजी": "pulmonology", "पल्मोनोलॉजिस्ट": "pulmonology",
    "छाती विशेषज्ञ": "pulmonology", "छाती के डॉक्टर": "pulmonology",
    # Endocrinology
    "मधुमेह": "endocrinology", "डायबिटीज": "endocrinology",
    "शुगर": "endocrinology", "थायरॉइड": "endocrinology",
    "थायराइड": "endocrinology", "हार्मोन": "endocrinology",
    "एंडोक्राइनोलॉजी": "endocrinology",
    "एंडोक्राइनोलॉजिस्ट": "endocrinology",
    # Nephrology
    "किडनी रोग": "nephrology", "किडनी": "nephrology",
    "गुर्दे": "nephrology", "गुर्दा": "nephrology",
    "डायलिसिस": "nephrology", "नेफ्रो": "nephrology",
    "नेफ्रोलॉजी": "nephrology", "नेफ्रोलॉजिस्ट": "nephrology",
    "किडनी विशेषज्ञ": "nephrology", "किडनी के डॉक्टर": "nephrology",
    # Urology
    "मूत्र रोग": "urology", "मूत्र": "urology",
    "पथरी": "urology", "प्रोस्टेट": "urology",
    "यूरोलॉजी": "urology",
    "यूरोलॉजिस्ट": "urology", "मूत्र रोग विशेषज्ञ": "urology",
    # Oncology
    "कैंसर": "oncology", "ट्यूमर": "oncology",
    "ऑन्कोलॉजी": "oncology", "कीमोथेरेपी": "oncology",
    "कीमो": "oncology",
    "ऑन्कोलॉजिस्ट": "oncology", "कैंसर विशेषज्ञ": "oncology",
    "कैंसर के डॉक्टर": "oncology",
    # Gynecology
    "स्त्री रोग": "gynecology", "स्त्री": "gynecology",
    "महिला रोग": "gynecology", "महिला": "gynecology",
    "स्त्री विशेषज्ञ": "gynecology",
    "स्त्री रोग विशेषज्ञ": "gynecology",
    "महिला रोग विशेषज्ञ": "gynecology",
    "गायनेकोलॉजी": "gynecology", "गायनी": "gynecology",
    "गायनेकोलॉजिस्ट": "gynecology",
    "ज़नाना": "gynecology", "जनाना": "gynecology",
    "गर्भावस्था": "gynecology", "गर्भ": "gynecology",
    "प्रसूति": "gynecology", "प्रसव": "gynecology",
    "आईवीएफ": "gynecology", "बांझपन": "gynecology",
    # Pediatrics
    "बाल रोग": "pediatrics", "बच्चे": "pediatrics",
    "बच्चा": "pediatrics", "बच्चों": "pediatrics",
    "शिशु": "pediatrics", "नवजात": "pediatrics",
    "बाल विशेषज्ञ": "pediatrics",
    "बाल रोग विशेषज्ञ": "pediatrics", "बाल रोग डॉक्टर": "pediatrics",
    "पीडियाट्रिशियन": "pediatrics", "पीडियाट्रिक्स": "pediatrics",
    # Dermatology
    "त्वचा रोग": "dermatology", "त्वचा": "dermatology",
    "चर्म रोग": "dermatology", "स्किन": "dermatology",
    "डर्मा": "dermatology", "मुहांसे": "dermatology",
    "डर्मेटोलॉजी": "dermatology", "डर्मेटोलॉजिस्ट": "dermatology",
    "त्वचा विशेषज्ञ": "dermatology", "स्किन डॉक्टर": "dermatology",
    # ENT
    "कान नाक गला": "ent", "ईएनटी": "ent",
    "कान": "ent", "नाक": "ent", "गला": "ent",
    "नाक कान गला": "ent", "ईएनटी विशेषज्ञ": "ent",
    "ईएनटी डॉक्टर": "ent",
    # Ophthalmology
    "नेत्र रोग": "ophthalmology", "नेत्र": "ophthalmology",
    "आँख": "ophthalmology", "आंख": "ophthalmology",
    "मोतियाबिंद": "ophthalmology", "रेटिना": "ophthalmology",
    "ऑप्थैलमोलॉजिस्ट": "ophthalmology",
    "नेत्र विशेषज्ञ": "ophthalmology",
    "आँख का डॉक्टर": "ophthalmology", "आंख का डॉक्टर": "ophthalmology",
    # Dentistry
    "दंत रोग": "dentistry", "दंत": "dentistry",
    "दांत": "dentistry", "दाँत": "dentistry",
    "डेंटिस्ट": "dentistry", "डेंटल": "dentistry",
    "दांत का डॉक्टर": "dentistry", "दाँत का डॉक्टर": "dentistry",
    # Rheumatology
    "गठिया": "rheumatology", "अर्थराइटिस": "rheumatology",
    "रूमेटोलॉजी": "rheumatology",
    "रूमेटोलॉजिस्ट": "rheumatology", "गठिया विशेषज्ञ": "rheumatology",
    # Plastic surgery
    "प्लास्टिक सर्जरी": "plastic-surgery", "कॉस्मेटिक": "plastic-surgery",
    "प्लास्टिक सर्जन": "plastic-surgery",
    "कॉस्मेटिक सर्जन": "plastic-surgery",
    # General medicine
    "सामान्य चिकित्सक": "general-medicine", "फिजिशियन": "general-medicine",
    "फिजीशियन": "general-medicine", "जनरल फिजिशियन": "general-medicine",
    "बुखार": "general-medicine",
    "जनरल डॉक्टर": "general-medicine", "फैमिली डॉक्टर": "general-medicine",
    # Emergency
    "आपातकालीन": "emergency", "इमरजेंसी": "emergency",
    "आपात": "emergency",
}

#: Every specialty slug we can legitimately search for — used to reject
#: garbage from the fuzzy backend specialty extractor (a live call turned
#: "मैं तो मल्होत्रा Sir के साथ appointment चाह रहा था" into some random
#: specialty and offered two unrelated doctors).
VALID_SPECIALTIES: frozenset = frozenset(SPECIALTY_KEYWORDS.values()) | frozenset(
    SPECIALTY_KEYWORDS_HI.values()
)

CITY_KEYWORDS: dict[str, str] = {
    "kanpur": "Kanpur", "कानपुर": "Kanpur",
    "lucknow": "Lucknow", "लखनऊ": "Lucknow",
    "gorakhpur": "Gorakhpur", "गोरखपुर": "Gorakhpur",
}

# Genuinely doctor/clinical-visit specific -- not reliable on their own
# unless paired with a specialty (see extract_search_terms below).
DOCTOR_SPECIFIC_KEYWORDS: tuple = (
    "doctor", "specialist", "consultant", "physician", "expert",
    "appointment", "consult",
    "डॉक्टर", "विशेषज्ञ", "अपॉइंटमेंट", "ओपीडी", "कंसल्ट",
)

# Generic search/listing verbs -- could just as easily describe a facility
# or hospital-list question as a doctor search, so on their own (city, no
# specialty) they're not a reliable signal. A real call asked "Saral के
# कौन कौन से अस्पताल Kanpur में उपलब्ध हैं" (which Saral hospitals are in
# Kanpur) and "कौन" + city alone misfired as a doctor search, which then
# suppressed KB lookup entirely (see retrieve_knowledge's skip_fuzzy) and
# silently dropped the real facility-list answer that was sitting right
# there in the knowledge base.
DOCTOR_GENERIC_KEYWORDS: tuple = DOCTOR_SPECIFIC_KEYWORDS + (
    "best", "find", "show", "list", "recommend", "available", "who",
    "book", "need", "want", "looking", "search", "any", "near", "top",
    "बेस्ट", "दिखाओ", "बताओ", "बुक", "चाहिए", "ढूंढ", "खोज", "मदद",
    "सहायता", "मिलना", "सूची", "उपलब्ध", "कौन",
)

DOCTOR_SUFFIX_HINTS: tuple = (
    # English profession suffixes
    "ologist", "iatrist", "ician", "surgeon",
    "pedist",  # orthopedist
    "dentist",  # dentist (as a whole word, not just "tist" which is too generic)
    # Devanagari profession suffixes — expanded 2026-07-21 so bare Hindi
    # utterances like "पल्मोनोलॉजिस्ट" or "प्लास्टिक सर्जन" pass the
    # extract_search_terms gate (previously they fell through to the LLM
    # extractor, adding a full round-trip of latency per turn).
    "लॉजिस्ट",  # डर्मेटोलॉजिस्ट / पल्मोनोलॉजिस्ट / नेफ्रोलॉजिस्ट / …
    "सर्जन",   # प्लास्टिक सर्जन / न्यूरो सर्जन / कॉस्मेटिक सर्जन
    "शियन",   # पीडियाट्रिशियन
    "डेंटिस्ट",  # डेंटिस्ट (bare Hindi form)
)

# Fee / timing questions ("Vijay Reddy की fees और slot timing?") name a doctor
# without a specialty keyword, so extract_search_terms finds nothing, no
# grounding is injected, and the prompt-honest model answers "I don't have
# that" even though the data exists. These keywords route such questions into
# a name-based doctor search + a live availability summary.
FEE_TIMING_KEYWORDS: tuple = (
    "fee", "fees", "फीस", "charge", "charges", "शुल्क", "cost", "price",
    "कितना", "कितनी", "kitna", "kitni", "timing", "timings", "टाइमिंग",
    "टाइम", "समय", "कब", "kab", "kab tak", "hours", "available कब",
    # WHICH-DAY availability. A live caller asked "Dr. किस किस दिन उपलब्ध
    # रहते हैं" — none of the words above match, so the live availability
    # lookup never ran, the turn fell through to the markdown KB (which has
    # no per-doctor availability) and Aria answered "मैं उपलब्धता के बारे में
    # जानकारी नहीं दे सकती" while the real data sat behind
    # /api/aria/booking/available-dates. Phrases, not the bare word
    # "available" — that already lives in the SEARCH vocabulary above and
    # would turn every "कौन से doctor available हैं" into a timing lookup.
    "किस दिन", "किन दिन", "कौन से दिन", "कौन कौन से दिन", "किस किस दिन",
    "उपलब्ध रहते", "उपलब्ध रहती", "उपलब्ध हैं", "उपलब्ध है",
    "kis din", "kaun se din", "which day", "which days", "what days",
    "din available", "दिन available",
)

#: Words that appear around a doctor's name in speech but are never part of
#: it — filtered before the name goes into the ILIKE query. "first"/"second"
#: matter: "First I want to know about Dr. X" must not ILIKE for "First".
_NAME_QUERY_STOPWORDS: frozenset = frozenset(
    "dr doctor sir madam ji ki ka ke fees fee aur and or slot slots timing "
    "time kya hai h main mai mujhe about tell me the of want know please "
    "unke unki charges opd consultation first second one two details "
    "information experience rating "
    # The hospital's own name is not a doctor's name. "Saral Healthcare के
    # बारे में जानकारी चाहिए" ran a doctor search for "Saral Healthcare",
    # which found nobody AND set skip_fuzzy, so the KB answer that does exist
    # was suppressed and the caller got nothing.
    "saral regency healthcare health care hospital hospitals".split()
)

#: "Tell me about Dr. X" questions — no fee/timing keyword, but the caller
#: still wants the doctor's profile facts (fee, rating, experience,
#: availability). On a live call this shape got zero grounding and the
#: prompt-honest model answered "I don't have that" / picked a wrong doctor.
#: "What kind of doctor is this / what do they treat?" — the most basic
#: question there is about a doctor, and it matched nothing here, so the turn
#: got NO grounding and Aria answered "मैं डॉक्टरों के विशेषीकरण के बारे में
#: जानकारी नहीं दे सकती". A live caller asked it three times in one call
#: (they had been offered a neurologist after asking for a urologist) and
#: gave up: "मैं appointment book करके क्या करूँगा जब मुझे पता ही नहीं होगा
#: वो किस चीज़ का इलाज करते हैं". Kept separate from the general
#: DOCTOR_INFO_KEYWORDS because these phrases, unlike "बारे में", are on
#: their own proof that the DOCTORS are the subject — see _asks_about_doctors.
DOCTOR_SPECIALITY_KEYWORDS: tuple = (
    "इलाज करते", "इलाज करती", "इलाज करत", "क्या इलाज",
    "किस चीज के", "किस चीज़ के", "किस चीज का", "किस चीज़ का",
    "किस type के", "किस तरह के", "कैसे doctor", "कैसे डॉक्टर",
    "किस field", "किस विभाग", "कौन से specialist", "किस specialist",
    "specialist हैं", "विशेषज्ञता", "स्पेशलिस्ट हैं",
    "what do they treat", "what does he treat", "what does she treat",
    "what kind of doctor", "what type of doctor", "which specialty",
    "which speciality", "what is his specialty", "what is her specialty",
    "specialise", "specialize", "specialist in", "expert in",
)

#: Words that name a doctor as the subject of the sentence.
_DOCTOR_WORDS: tuple = (
    "doctor", "dr.", "dr ", "डॉक्टर", "डाक्टर", "विशेषज्ञ", "specialist",
    "सर", "मैडम", "madam",
)

DOCTOR_INFO_KEYWORDS: tuple = (
    "बारे में", "जानना", "जानकारी", "बताइए उनके", "want to know",
    "know about", "tell me about", "details", "kaun hain", "कौन हैं",
    "बारे मे", "baare me", "bare me", "jankari", "janna",
) + DOCTOR_SPECIALITY_KEYWORDS


def _asks_about_doctors(text: str) -> bool:
    """True when the DOCTORS are plainly the subject of the question.

    ``wants_doctor_info`` is deliberately loose — "बारे में" alone counts —
    which is right for grounding on a doctor already in focus, but far too
    loose to justify pushing doctor rows at a turn that named nobody:
    "Saral Healthcare के बारे में जानकारी चाहिए" is a KB question, and
    answering it with two doctors' fees would be a regression.
    """
    t = text.lower()
    return any(w in t or w in text for w in _DOCTOR_WORDS) or any(
        w in t or w in text for w in DOCTOR_SPECIALITY_KEYWORDS
    )


def wants_fee_or_timing(text: str) -> bool:
    t = text.lower()
    return any(kw in t or kw in text for kw in FEE_TIMING_KEYWORDS)


def wants_doctor_info(text: str) -> bool:
    """True for profile-style questions about a doctor (about/details/who)."""
    t = text.lower()
    return any(kw in t or kw in text for kw in DOCTOR_INFO_KEYWORDS)


# ── Devanagari ↔ Latin name matching ────────────────────────────────────────
# STT writes doctor names as the caller speaks them — "मल्होत्रा" — while the
# database stores "Dr. Mahesh Malhotra". Consonant skeletons survive the
# script change almost perfectly for Indian names (मल्होत्रा → mlhtr,
# malhotra → mlhtr), so we match on those instead of attempting full
# transliteration.

_DEV_CONSONANTS = {
    "क": "k", "ख": "kh", "ग": "g", "घ": "gh", "ङ": "n",
    "च": "ch", "छ": "chh", "ज": "j", "झ": "jh", "ञ": "n",
    "ट": "t", "ठ": "th", "ड": "d", "ढ": "dh", "ण": "n",
    "त": "t", "थ": "th", "द": "d", "ध": "dh", "न": "n",
    "प": "p", "फ": "ph", "ब": "b", "भ": "bh", "म": "m",
    "य": "y", "र": "r", "ल": "l", "व": "v", "श": "s",
    "ष": "s", "स": "s", "ह": "h", "ज़": "z", "फ़": "f",
    "ड़": "r", "ढ़": "rh", "क़": "q", "ग़": "g",
}


#: Vowel signs + independent vowels for the *full* transliteration used by
#: short-name matching (see dev_word_to_latin). The skeleton matcher drops
#: vowels on purpose, but that leaves names like Uma ("m") and Asha ("s")
#: with skeletons too short to ever match — family-roster picks need better.
_DEV_VOWELS = {
    "अ": "a", "आ": "a", "इ": "i", "ई": "i", "उ": "u", "ऊ": "u",
    "ए": "e", "ऐ": "ai", "ओ": "o", "औ": "o", "ऋ": "ri",
    "ा": "a", "ि": "i", "ी": "i", "ु": "u", "ू": "u",
    "े": "e", "ै": "ai", "ो": "o", "ौ": "o", "ं": "n", "ँ": "n",
}


def dev_word_to_latin(word: str) -> str:
    """Rough vowel-preserving transliteration of one Devanagari word
    (आशा → "asa", उमा → "uma") — close enough for fuzzy comparison against
    a Latin-script roster name; not a display transliteration."""
    out = []
    for ch in word:
        if ch in _DEV_CONSONANTS:
            out.append(_DEV_CONSONANTS[ch])
        elif ch in _DEV_VOWELS:
            out.append(_DEV_VOWELS[ch])
    return "".join(out)


#: Vowels that carry a consonant sound. The skeleton drops vowels by design,
#: but ऋ is really the syllable "ri" — dropping it left "ऋतु" as the 1-char
#: skeleton "t", which the >=2 length filter then discarded entirely, so a
#: live caller's "डॉक्टर ऋतु वाजपेयी" scored ZERO against "Dr. Ritu Bajpai".
_DEV_VOWEL_CONSONANTS = {"ऋ": "r"}


def _skeleton(word: str) -> str:
    """Consonant skeleton of one word, from either script."""
    out = []
    for ch in word:
        if ch in _DEV_CONSONANTS:
            out.append(_DEV_CONSONANTS[ch])
        elif ch in _DEV_VOWEL_CONSONANTS:
            out.append(_DEV_VOWEL_CONSONANTS[ch])
        elif ch.isascii() and ch.isalpha() and ch.lower() not in "aeiou":
            out.append(ch.lower())
    # sh/h noise differs between scripts ("mahesh"→mhsh vs महेश→mhs) — drop
    # h entirely; it carries no discriminating power in these names.
    # व/ब likewise: Bajpai and Vajpayee are the same surname, and the STT
    # picks either spelling ("वाजपेयी" → vjpy never matched the roster's
    # "Bajpai" → bjp). Folded to one symbol on BOTH sides — the text and the
    # candidate name both come through here — so this only adds recall.
    # Names that differ solely by व/ब are still separated by the rest of the
    # skeleton, and best_person_match takes the highest-scoring candidate.
    return "".join(out).replace("h", "").replace("v", "b")


#: Booking-conversation words whose consonant skeletons collide with real
#: names — "करना"/"karo" → krn/kr ≈ "Kiran", "Kanpur" → knpr ≈ "Kapoor" (a
#: live replay silently picked the wrong family member off the CITY word) —
#: never name evidence.
_NAME_MATCH_STOPWORDS: frozenset = frozenset(
    "करना करनी करने करो करूँ करवा karna karni karo kariye book booking "
    "appointment doctor sir madam डॉक्टर अपॉइंटमेंट बुक जी "
    "kanpur lucknow gorakhpur कानपुर लखनऊ गोरखपुर".split()
)


def _name_match_score(text: str, full_name: str, threshold: float = 0.75) -> int:
    """How many distinct words of ``full_name`` appear in ``text`` (consonant-
    skeleton match, either script). 0 = no match."""
    from difflib import SequenceMatcher

    name_parts = [
        _skeleton(p) for p in full_name.replace("Dr.", "").split() if len(p) > 2
    ]
    name_parts = [p for p in name_parts if len(p) >= 2]
    if not name_parts:
        return 0
    text_skeletons = [
        sk
        for w in re.findall(r"[ऀ-ॿ]+|[A-Za-z]{3,}", text)
        if w.lower() not in _NAME_MATCH_STOPWORDS
        and w not in _NAME_MATCH_STOPWORDS
        and len(sk := _skeleton(w)) >= 2
    ]
    return sum(
        1
        for part in name_parts
        if any(
            # Fuzzy matching only for skeletons long enough to be distinctive;
            # 2-char skeletons (लक → lk) must match exactly or not at all.
            sk == part
            or (
                len(sk) >= 3
                and len(part) >= 3
                and SequenceMatcher(None, sk, part).ratio() >= threshold
            )
            for sk in text_skeletons
        )
    )


def match_person_name(text: str, full_name: str, threshold: float = 0.75) -> bool:
    """True when any word in ``text`` is plausibly a word of ``full_name``,
    across scripts (मल्होत्रा ≈ Malhotra)."""
    return _name_match_score(text, full_name, threshold) > 0


def best_person_match(
    text: str, candidates: Optional[list[dict]], name_key: str = "full_name"
) -> Optional[dict]:
    """The candidate whose name matches ``text`` on the MOST words, or None.

    Any-word matching alone picks the wrong person when candidates share a
    surname: a live call asked for "Dr. Kiran Pandey" and the first Pandey in
    memory — Dr. Alka Pandey — was selected and confirmed back. Requiring the
    best score makes the given name decide; ties keep the earlier candidate
    (most recently in focus), matching the old behaviour for bare surnames.
    """
    best, best_score = None, 0
    for c in candidates or []:
        score = _name_match_score(text, c.get(name_key) or "")
        if score > best_score:
            best, best_score = c, score
    return best


#: Pronoun-ish references to the person just discussed ("उनके लिए book कर
#: दो", "वह कब available हैं?"). Only consulted when the sentence already
#: passed a fee/timing or booking-intent gate, so the common words (वह/वो)
#: can't fire on arbitrary chatter.
PRONOUN_REFERENCE_WORDS: tuple = (
    "उनके", "उनका", "उनकी", "उनसे", "इनके", "इनसे", "उन्हीं", "इन्हीं",
    "unke", "unka", "unki", "unse", "inke", "inse", "same doctor", "उसी",
    "वह", "वो", "woh", "voh", "unhe", "उन्हें",
)


#: English pronouns ("book with her") need word boundaries — as substrings
#: they'd fire on "there", "other", "the". The Hindi/Hinglish words above
#: stay on plain substring; they're distinctive enough.
_EN_PRONOUN_RE = re.compile(r"\b(?:she|he|her|him|them)\b", re.IGNORECASE)


def has_pronoun_reference(text: str) -> bool:
    t = text.lower()
    if any(w in t or w in text for w in PRONOUN_REFERENCE_WORDS):
        return True
    return bool(_EN_PRONOUN_RE.search(text))


def extract_name_query(text: str) -> Optional[str]:
    """Latin-script name tokens from an utterance ("Vijay Reddy Sir की fees"
    → "Vijay Reddy"). STT writes doctor names in Latin script, matching the
    English ``full_name`` column the search endpoint ILIKEs against."""
    words = re.findall(r"[A-Za-z]{3,}", text)
    kept = [w for w in words if w.lower() not in _NAME_QUERY_STOPWORDS]
    return " ".join(kept[:2]) if kept else None

# "Connect me / transfer me / let me talk to X" requests. Aria cannot transfer
# a live call (human transfer is explicitly out of scope this phase), but on a
# real call the LLM — seeing a doctor list in grounding — offered to "connect"
# and "transfer to the main line": a commitment the system can't honour. When
# this intent fires we inject a corrective capability note (see
# get_grounding_detailed) so the model states the real alternatives instead.
CONNECT_INTENT_KEYWORDS: tuple = (
    "connect", "transfer", "put me through", "talk to", "speak to",
    "speak with", "call kara", "line de",
    # "बात करा/करवा दो" is the causative — "get me talking TO someone" — and
    # "बात करनी है" names a person in a real connect request. The bare stem
    # "बात कर" used to be here too and matched ANY sentence about speaking:
    # a live caller said "मैं हिंदी में बात करूँगा" ("I'll speak in Hindi")
    # and was told twice, in Hindi, that the call could not be transferred,
    # which derailed the whole call. The stem is gone; the remaining forms
    # are gated by the language-request check in detect_connect_intent.
    "कनेक्ट", "ट्रांसफर", "बात करा", "बात करव", "बात करन",
    "मिलाओ", "मिला द", "मिलवा", "जोड़ द", "लाइन द",
)

#: Injected verbatim as a system note when connect-intent fires. The helpline
#: number is a real KB fact (regency_knowledge.md, 24×7 helpline) — the note
#: must never contain anything the KB can't back.
CONNECT_CAPABILITY_NOTE = (
    "The caller asked to be connected or transferred to someone. CAPABILITY "
    "LIMITS for this turn:\n"
    "- You CANNOT transfer this call or connect the caller to any doctor, "
    "department, or person. Do not claim, offer, or agree to do so.\n"
    "- Politely say a direct transfer is not possible from this line.\n"
    "- Offer the real alternatives: the 24x7 helpline 8127248127 for direct "
    "assistance, or booking an OPD / tele-consultation appointment with the "
    "right doctor."
)


def detect_connect_intent(message: str) -> bool:
    """True when the caller is asking to be connected/transferred to a person."""
    if not message or not message.strip():
        return False
    # "मैं हिंदी में बात करना चाहता हूँ" / "can you speak to me in Hindi" are
    # about the LANGUAGE, not about reaching a person — but they contain the
    # very verbs a connect request uses ("बात करन", "speak to"). Asking for a
    # language is never asking for a transfer, so it wins outright.
    import booking_flow  # local: booking_flow imports this module

    if booking_flow.detect_language_request(message) is not None:
        return False
    t = message.lower()
    return any(kw in t for kw in CONNECT_INTENT_KEYWORDS) or any(
        kw in message for kw in CONNECT_INTENT_KEYWORDS
    )


def _first_match(text_lower: str, table: dict[str, str]) -> Optional[str]:
    # Word-boundary matcher — script-aware so both classes of live traps
    # observed on 2026-07-21 are blocked without breaking the medical-
    # prefix design the Latin table relies on:
    #
    #   • Latin table entries like "cardio", "neuro", "ortho" are Greek
    #     prefixes meant to match the full form ("cardiologist", "neurology",
    #     "orthopedics"), so the keyword must START at a word boundary but
    #     may continue into the word. This is what caught "cardio" inside
    #     "cardiologist" for years. What we ADD is the start-boundary
    #     check itself — before this fix "urolog" (substring of
    #     ne-UROLOG-ist) sorted ahead of "neuro" by length and routed
    #     "neurologist" callers into the Urology flow.
    #
    #   • Devanagari table entries like "कान" (ear → ENT) are full words,
    #     not prefixes — they must be flanked by boundaries on BOTH sides,
    #     or "कान" matches inside "कानपुर" (Kanpur, a city name) and tags
    #     every Kanpur-mentioning Hindi utterance as ENT intent.
    #
    #   • Very short (≤3-char) Latin keys like "ear", "eye", "ent", "hip"
    #     keep the original both-sides rule so "hip" doesn't match
    #     "hippocampus" or "ent" match "gentle" — the same guard the
    #     pre-fix code had, just expressed in the same shape as the new
    #     boundary check.
    def _is_word_char(c: str) -> bool:
        return c.isalnum() or c == "_"

    def _is_devanagari(s: str) -> bool:
        return any("ऀ" <= ch <= "ॿ" for ch in s)

    for kw in sorted(table.keys(), key=len, reverse=True):
        require_end_boundary = _is_devanagari(kw) or len(kw) <= 3
        start = text_lower.find(kw)
        while start != -1:
            before = text_lower[start - 1] if start > 0 else " "
            if not _is_word_char(before):
                if not require_end_boundary:
                    return table[kw]
                end = start + len(kw)
                after = text_lower[end] if end < len(text_lower) else " "
                if not _is_word_char(after):
                    return table[kw]
            start = text_lower.find(kw, start + 1)
    return None


def extract_search_terms(message: str) -> Optional[dict]:
    """Detect doctor-search intent. Returns {"specialty"?, "city"?} or None."""
    if not message or not message.strip():
        return None
    t = message.lower()

    specialty = _first_match(t, SPECIALTY_KEYWORDS) or _first_match(message, SPECIALTY_KEYWORDS_HI)
    city = _first_match(t, CITY_KEYWORDS) or _first_match(message, CITY_KEYWORDS)
    has_profession_suffix = any(sfx in t for sfx in DOCTOR_SUFFIX_HINTS)

    if specialty:
        # Mentioning a specialty (cardiology, neurology, ...) is already a
        # specific, reliable signal -- a generic verb alongside it is fine.
        has_generic_verb = any(kw in t for kw in DOCTOR_GENERIC_KEYWORDS) or any(
            kw in message for kw in DOCTOR_GENERIC_KEYWORDS
        )
        if has_generic_verb or has_profession_suffix:
            out = {"specialty": specialty}
            if city:
                out["city"] = city
            return out
        return None

    if city:
        # No specialty -- city alone + a generic verb ("कौन", "available",
        # "best", ...) isn't reliable, since the same words fit a plain
        # facility/hospital question just as well. Require something that
        # specifically implies a doctor/clinical visit instead.
        has_specific_verb = any(kw in t for kw in DOCTOR_SPECIFIC_KEYWORDS) or any(
            kw in message for kw in DOCTOR_SPECIFIC_KEYWORDS
        )
        if has_specific_verb or has_profession_suffix:
            return {"city": city}
        return None

    return None


async def search_doctors(
    specialty: Optional[str], city: Optional[str], query: Optional[str] = None
) -> tuple[Optional[str], list[dict]]:
    """Calls the Saral-healthcare platform's own doctor-search endpoint
    (a plain DB query, no LLM). Returns ``(prompt_text, raw_doctor_dicts)`` —
    the raw rows let callers fetch per-doctor availability for timing
    questions. ``query`` name-matches ``full_name`` (ILIKE)."""
    payload = {"specialty": specialty, "city": city, "query": query}
    try:
        async with aiohttp.ClientSession() as session:
            async with session.post(
                _booking_search_url(),
                json=payload,
                timeout=aiohttp.ClientTimeout(total=HTTP_TIMEOUT_SECS),
            ) as resp:
                if resp.status != 200:
                    logger.warning(f"Doctor search returned HTTP {resp.status}")
                    return None, []
                data = await resp.json()
    except Exception as e:
        logger.warning(f"Doctor search failed (sibling service down?): {e}")
        return None, []

    doctors = data.get("doctors", [])
    if not doctors:
        return None, []
    # Cap the LLM-visible list to 3 doctors + a tail note about the rest
    # (call 2473ab3b… on 2026-07-21: a "list all neurologists" turn returned
    # 4 doctors with fees + ratings + experience each, and the LLM
    # enumerated the whole list — the caller sat through ~40s of TTS,
    # said "Hello" thinking the bot was stuck, and hung up).
    # The tail note is a directive to Aria (not a fact) so it survives the
    # SYSTEM_PROMPT's "never invent facts" rule while telling the model to
    # stop enumerating and offer more on request. The full row list still
    # flows back to callers via ``doctor_rows`` for pronoun resolution and
    # per-doctor availability follow-ups — no data is lost, only the
    # spoken-in-one-breath count is capped.
    top = doctors[:3]
    extra = max(0, len(doctors) - len(top))
    header = "Available doctors matching the request:\n" + "\n".join(
        _doctor_fact_line(d) for d in top
    )
    if extra:
        header += (
            f"\nNote to Aria: {extra} more doctor(s) also match. "
            "Name at most 2 doctors this turn (hospital + city only, "
            "not fees or ratings unless asked), then invite the caller "
            "to hear more or pick one to book."
        )
    return header, doctors[:4]


def _doctor_fact_line(d: dict) -> str:
    """One spoken-fact bullet for a doctor row — fee, rating AND experience,
    so "fees / rating / experience कितना है" questions are all answerable
    (a live call apologised for missing data that was sitting in the DB)."""
    line = (
        f"- {d['full_name']} ({d.get('specialty', '')}, {d.get('hospital', '')}, "
        f"{d.get('city', '')}), consultation fee ₹{d.get('consultation_fee', '—')}, "
        f"rating {d.get('rating', '—')}"
    )
    if d.get("experience_years"):
        line += f", {d['experience_years']} years experience"
    return line


async def _doctor_availability_summary(doctor: dict) -> Optional[str]:
    """Live availability facts for one doctor, phrased so the LLM states the
    OPD model correctly: OPD = token queue (no fixed times), tele = slots."""
    base = os.getenv("PORTAL_BASE_URL", "http://localhost:8000").rstrip("/")
    try:
        async with aiohttp.ClientSession() as session:
            async with session.get(
                f"{base}/api/doctors/{doctor['id']}/sessions",
                timeout=aiohttp.ClientTimeout(total=HTTP_TIMEOUT_SECS),
            ) as resp:
                if resp.status != 200:
                    return None
                data = await resp.json()
    except Exception as e:
        logger.warning(f"availability lookup failed: {e}")
        return None

    parts = []
    opd = [
        x for x in (data.get("opd_sessions") or [])
        if not x.get("is_full") and x.get("tokens_remaining", 0) > 0
    ]
    if opd:
        days = list(dict.fromkeys(x.get("weekday", "") for x in opd[:6]))
        first = opd[0]
        parts.append(
            f"OPD (token-based queue, first-come-first-serve, NO fixed "
            f"appointment times): {', '.join(d for d in days if d)} — session "
            f"{first['start_time']} to {first['end_time']}"
        )
    tele = data.get("teleconsult_days") or []
    if tele:
        parts.append(
            f"tele-consultation slots available on {len(tele)} of the coming days"
        )
    if not parts:
        return None
    return f"{doctor['full_name']} availability: " + "; ".join(parts) + "."


async def _availability_parts(rows: list[dict], limit: int = 3) -> list[str]:
    """Availability summaries for up to ``limit`` doctors, fetched
    concurrently — "वहाँ कब कब बैठते हैं" asks about the whole list, and a
    live call could only answer for the first doctor."""
    summaries = await asyncio.gather(
        *(_doctor_availability_summary(d) for d in rows[:limit]),
        return_exceptions=True,
    )
    return [s for s in summaries if isinstance(s, str)]


async def get_grounding_detailed(
    user_text: str,
    recent_doctors: Optional[list[dict]] = None,
    last_terms: Optional[dict] = None,
) -> tuple[Optional[str], str, list[dict], dict]:
    """Like :func:`get_grounding` but also returns *which* sources contributed
    and the raw doctor rows that fed the facts.

    Returns ``(grounding_text_or_None, source, doctor_rows, used_terms)``.
    The source label is logged against each caller turn for the Command
    Centre; the doctor rows feed the call's conversation memory so later
    pronoun references ("वह कब available हैं?", "उनके लिए book कर दो") resolve
    to the doctor actually being discussed. Without that memory, a live
    call's pronoun timing question got no grounding and the LLM invented
    hours.

    ``last_terms`` is the caller's remembered specialty/city from earlier
    search turns; a refinement turn that states only ONE of them ("मैं Kanpur
    में रहता हूँ — doctors के fees बताओ" right after asking for पेट रोग
    विशेषज्ञ) inherits the missing half instead of searching city-wide across
    every specialty. ``used_terms`` feeds that memory back to the caller.
    """
    parts = []
    used_kb = False
    used_doctor = False
    doctor_rows: list[dict] = []

    # Capability note first, so it frames how any doctor list that follows may
    # be used (inform + offer booking — never "connect you").
    if detect_connect_intent(user_text):
        parts.append(CONNECT_CAPABILITY_NOTE)

    search_terms = extract_search_terms(user_text)
    # Sticky search context: fill only the MISSING half from earlier turns,
    # and only when this turn already shows search intent — never resurrect
    # a search on an unrelated turn.
    if search_terms and last_terms:
        for key in ("specialty", "city"):
            if not search_terms.get(key) and last_terms.get(key):
                search_terms[key] = last_terms[key]
    fee_timing = wants_fee_or_timing(user_text)
    doctor_info = wants_doctor_info(user_text)
    # Fee/timing/profile questions usually name the doctor instead of a
    # specialty — fall back to a name-based search so the facts exist.
    name_query = (
        extract_name_query(user_text)
        if ((fee_timing or doctor_info) and not search_terms)
        else None
    )

    doctor_parts: list[str] = []
    if search_terms or name_query:
        doctor_hit, doctor_rows = await search_doctors(
            specialty=(search_terms or {}).get("specialty"),
            city=(search_terms or {}).get("city"),
            query=name_query,
        )
        if doctor_hit:
            doctor_parts.append(doctor_hit)
            used_doctor = True
            if fee_timing and doctor_rows:
                doctor_parts.extend(await _availability_parts(doctor_rows))

    # Conversation-memory fallback: a fee/timing/profile question that names
    # nobody ("वह कब available हैं?") or names them in Devanagari ("Dr. दिशा
    # पटेल के बारे में") refers to a doctor from earlier turns — ground on
    # THAT doctor instead of leaving the LLM to improvise or refuse.
    if not used_doctor and (fee_timing or doctor_info) and recent_doctors:
        focus = best_person_match(user_text, recent_doctors) or (
            recent_doctors[0] if has_pronoun_reference(user_text) else None
        )
        if focus is None and len(recent_doctors) == 1:
            focus = recent_doctors[0]
        if focus is not None:
            doctor_rows = [focus]
            used_doctor = True
            doctor_parts.append(_doctor_fact_line(focus))
            doctor_parts.extend(await _availability_parts([focus], limit=1))
        elif doctor_info and _asks_about_doctors(user_text):
            # A profile question about the doctors just offered, naming none
            # of them: "ये किस चीज के Dr. हैं?" after two candidates were read
            # out. There is no single focus to pick — and picking one at
            # random would answer about the wrong doctor — so ground on the
            # ones actually on the table. Before this the turn got NO facts
            # and Aria said she could not share doctors' specialities, which
            # on a live call was the answer to "what do they even treat?"
            # asked three times in a row.
            doctor_rows = recent_doctors[:2]
            used_doctor = True
            doctor_parts.extend(_doctor_fact_line(d) for d in doctor_rows)

    # KB after the doctor sources are known: once a doctor source grounded
    # the turn, fuzzy KB matching only adds noise — a live replay of "First I
    # want to know about Dr. दिशा पटेल" pulled the web-chat consent chunk
    # into a spoken reply. Trigger-phrase hits still always apply.
    kb_hit = retrieve_knowledge(
        user_text, skip_fuzzy=used_doctor or bool(search_terms or name_query)
    )
    if kb_hit:
        parts.append(kb_hit)
        used_kb = True
    parts.extend(doctor_parts)

    if used_kb and used_doctor:
        source = "both"
    elif used_kb:
        source = "kb"
    elif used_doctor:
        source = "doctor_search"
    else:
        source = "none"

    return (
        ("\n\n---\n\n".join(parts) if parts else None),
        source,
        doctor_rows,
        (search_terms if used_doctor and search_terms else {}),
    )


async def get_grounding(user_text: str) -> Optional[str]:
    """Single entry point for one-off grounding lookups. Combines the
    sub-millisecond KB lookup with, only when the message looks like a
    doctor search, a live doctor-availability check (~25-150ms localhost)."""
    grounding, _, _, _ = await get_grounding_detailed(user_text)
    return grounding
