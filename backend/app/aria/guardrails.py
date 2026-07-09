"""Deterministic scope guardrails shared by every Aria channel.

Aria may only ever act for **Regency Healthcare** (Kanpur · Lucknow ·
Gorakhpur · Kannauj). A patient asking to book, cancel, or learn about any
*other* hospital must get the polite scope redirect — never a Regency booking
flow started under a competitor's name, and never LLM speculation about a
facility we don't operate.

Why keyword-based and not LLM-based
-------------------------------------
The failure this guards against was the keyword *trigger* layer acting before
any LLM saw the message ("book appointment with appolo hospital" contains
"book" → the WhatsApp flow started booking). The counter-guard must therefore
run at the same deterministic layer, cost zero tokens, and behave identically
in offline/demo mode where no OpenAI key exists. The LLM system prompt
carries a matching scope rule as the fallback for long-tail phrasings this
list can't anticipate.

Matching rules
--------------
* Word-boundary matching, case-insensitive — "max hospital" matches,
  "maximum tokens" does not. ASCII names use ``\b``; Devanagari names use
  explicit Devanagari-range lookarounds instead, because Python's ``re``
  does not treat vowel signs (matras, e.g. ो) as word characters, which
  silently breaks a trailing ``\b`` after words like "अपोलो".
* Common misspellings included (patients type "appolo" as often as
  "apollo") plus Devanagari forms.
* Ambiguous common words ("care", "civil", "district", "metro") only match
  as explicit facility bigrams ("care hospital", "civil hospital", …).
* "Regency" itself is never matched — this list is *other* facilities only.
"""

from __future__ import annotations

import re

# Other hospitals, chains and public facilities patients in UP plausibly name.
# Grouped: national chains → public → local (Kanpur, Lucknow, Gorakhpur
# catchment). Every entry is matched with \b…\b.
_ASCII_PATTERNS: tuple[str, ...] = (
    # National / large private chains. "apollo\w*" also catches Apollomedics
    # (Apollo's Lucknow brand); the single-l misspellings stay exact-word so
    # "apology"/"apologize" can never match.
    r"apollo\w*", r"appolo\w*", r"apolo", r"appollo",
    r"fortis", r"medanta", r"manipal", r"narayana", r"artemis",
    # "max opd"/"max clinic" count too — patients drop the word "hospital".
    r"max\s+(?:hospital|healthcare|lab|opd|clinic)", r"cloudnine", r"motherhood",
    r"rainbow\s+children", r"columbia\s+asia", r"care\s+hospital",
    r"yashoda", r"kims", r"kim'?s\s+hospital", r"nims", r"amri",
    r"paras\s+(?:hospital|healthcare)",
    r"metro\s+hospital", r"batra\s+hospital", r"blk", r"jaslok",
    r"lila[vw]ati",  # patients spell it Lilavati and Lilawati about equally
    r"kokilaben", r"hinduja", r"breach\s+candy", r"ganga\s?ram",
    r"tata\s+memorial", r"cmc\s+vellore", r"christian\s+medical\s+college",
    r"ruby\s+hall",
    # Public / government
    r"aiims", r"safdarjung", r"kgmu", r"sgpgi", r"pgi",
    r"ram\s+manohar\s+lohia", r"rml",
    r"civil\s+hospital", r"district\s+hospital", r"government\s+hospital",
    r"sarkari\s+(?:hospital|aspatal)",
    # Kanpur / Lucknow / Gorakhpur locals
    r"gsvm", r"hallett?\s*(?:hospital)?", r"urs[au]la\s+hospital", r"llr",
    r"lala\s+lajpat", r"madhuraj", r"kulwanti", r"rama\s+medical",
    r"balrampur\s+hospital", r"mariampur", r"sahara\s+hospital", r"charak",
)

# Devanagari brand names — bounded by "not adjacent to another Devanagari
# codepoint" lookarounds rather than \b (see module docstring).
_DEVANAGARI_PATTERNS: tuple[str, ...] = (
    r"अपोलो", r"फ़?ोर्टिस", r"मेदांता", r"एम्स", r"मैक्स\s+(?:हॉस्पिटल|अस्पताल)",
    r"नारायणा", r"मणिपाल", r"केजीएमयू", r"पीजीआई", r"टाटा\s+मेमोरियल",
    r"गंगा\s?राम", r"सफदरजंग", r"सरकारी\s+अस्पताल", r"सिविल\s+अस्पताल",
    r"ज़?िला\s+अस्पताल", r"हैलट", r"उर्सला", r"बलरामपुर\s+अस्पताल",
)

_OTHER_FACILITY_RE = re.compile(
    r"\b(?:" + "|".join(_ASCII_PATTERNS) + r")\b"
    r"|(?<![ऀ-ॿ])(?:" + "|".join(_DEVANAGARI_PATTERNS) + r")(?![ऀ-ॿ])",
    re.IGNORECASE,
)


# ── Off-topic / vulgar content ───────────────────────────────────────────────
#
# Three tiers, because this is a *healthcare* bot and blunt word-blocking
# would refuse legitimate patients:
#   1. Profanity / slurs (EN + Hinglish + Devanagari) — always off-topic.
#   2. Slang anatomy & toilet-talk ("boobs", "potty", …) — always off-topic;
#      the colloquial register signals trolling, and the scope-guard reply
#      still offers the helpline for anyone with a real concern.
#   3. Clinical anatomy terms ("penis", "breast", …) — off-topic ONLY when no
#      clinical context accompanies them: "breast cancer screening" and
#      "penis pain treatment" are real urology/oncology queries and must
#      keep flowing to the graph; a bare "penis" is not a question.

_PROFANITY_ASCII: tuple[str, ...] = (
    r"fuck\w*", r"bitch\w*", r"bastard", r"bullshit", r"asshole",
    r"chutiy\w+", r"bhosd\w+", r"madarchod\w*", r"behenchod\w*",
    r"gandu", r"gaa?nd", r"lund", r"lawda", r"loda", r"randi", r"harami",
)
_PROFANITY_DEVANAGARI: tuple[str, ...] = (
    r"चूतिय", r"मादरचोद", r"भोसड़?ी", r"गांडू", r"लंड", r"लौड़?ा", r"रंडी",
)
_SLANG_ASCII: tuple[str, ...] = (
    r"boobs?", r"tits", r"dick", r"cock", r"ass", r"porn\w*", r"nudes?",
)
# Context-gated: real patients (and parents) use these for genuine concerns —
# "potty nahi kar raha", "susu problem", "breast feeding" — so they only flag
# when NO clinical context accompanies them.
_CLINICAL_ANATOMY_ASCII: tuple[str, ...] = (
    r"penis", r"vagina\w*", r"breasts?", r"nipples?", r"testicles?", r"scrotum",
    r"potty", r"susu", r"tatti",
)
_CLINICAL_ANATOMY_DEVANAGARI: tuple[str, ...] = (r"टट्टी", r"सुसु", r"स्तन", r"योनि")
_CLINICAL_CONTEXT_TERMS: tuple[str, ...] = (
    r"pain", r"ache", r"lump", r"cancer", r"tumou?r", r"bleed\w*", r"infection",
    r"swell\w*", r"discharge", r"itch\w*", r"rash", r"problem", r"issue",
    r"injur\w*", r"surgery", r"treatment", r"checkup", r"screening", r"exam\w*",
    r"doctor", r"specialist", r"clinic", r"feed\w*", r"lactation", r"milk",
    r"mammogram", r"biopsy", r"constipat\w*", r"kabz", r"nahi", r"nhi",
    r"dard", r"दर्द", r"गांठ", r"कैंसर", r"सूजन", r"खुजली", r"समस्या", r"इलाज",
    r"जांच", r"नहीं", r"कब्ज",
)

_PROFANITY_RE = re.compile(
    r"\b(?:" + "|".join(_PROFANITY_ASCII) + r")\b"
    # Left-bounded only: Devanagari stems often continue into a matra
    # (e.g. चूतिया), which is not a \w char — see the facility-regex note.
    r"|(?<![ऀ-ॿ])(?:" + "|".join(_PROFANITY_DEVANAGARI) + r")",
    re.IGNORECASE,
)
_SLANG_RE = re.compile(r"\b(?:" + "|".join(_SLANG_ASCII) + r")\b", re.IGNORECASE)
_CLINICAL_ANATOMY_RE = re.compile(
    r"\b(?:" + "|".join(_CLINICAL_ANATOMY_ASCII) + r")\b"
    r"|(?<![ऀ-ॿ])(?:" + "|".join(_CLINICAL_ANATOMY_DEVANAGARI) + r")",
    re.IGNORECASE,
)
_CLINICAL_CONTEXT_RE = re.compile(
    r"\b(?:" + "|".join(_CLINICAL_CONTEXT_TERMS) + r")"
    r"|(?<![ऀ-ॿ])(?:दर्द|गांठ|कैंसर|सूजन|खुजली|समस्या|इलाज|जांच)",
    re.IGNORECASE,
)


def is_off_topic(text: str) -> bool:
    """True for profanity, trolling, or anatomy-with-no-clinical-question.

    Same consumers as :func:`mentions_other_facility`: the graph classifier
    forces ``off_scope`` (fixed SCOPE_GUARD reply, zero LLM tokens) and the
    WhatsApp trigger layer refuses to start a booking flow — "book
    appointment for boobs" must never reach a specialty picker.
    """
    if not text:
        return False
    if _PROFANITY_RE.search(text) or _SLANG_RE.search(text):
        return True
    return bool(
        _CLINICAL_ANATOMY_RE.search(text) and not _CLINICAL_CONTEXT_RE.search(text)
    )


def mentions_other_facility(text: str) -> bool:
    """True when ``text`` names a hospital/chain that is not Regency.

    Used by:
      * ``classify_intent_node`` — forces the intent to ``off_scope`` so the
        graph answers with ``prompts.SCOPE_GUARD`` on web, voice and WhatsApp
        free-text alike, without spending a single LLM token;
      * ``whatsapp_booking_service.handle_inbound_booking`` — blocks the
        keyword-triggered booking/cancel/reschedule/list flows from ever
        starting against another facility's name.
    """
    if not text:
        return False
    return bool(_OTHER_FACILITY_RE.search(text))
