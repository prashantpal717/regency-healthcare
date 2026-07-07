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
    r"max\s+(?:hospital|healthcare|lab)", r"cloudnine", r"motherhood",
    r"rainbow\s+children", r"columbia\s+asia", r"care\s+hospital",
    r"yashoda", r"kims", r"kim'?s\s+hospital", r"nims", r"amri",
    r"paras\s+(?:hospital|healthcare)",
    r"metro\s+hospital", r"batra\s+hospital", r"blk", r"jaslok", r"lilavati",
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
