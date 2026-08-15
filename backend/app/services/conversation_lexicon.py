"""Shared EN / HI / Hinglish lexicon + deterministic conversation scoring.

The offline-first tier behind every conversational analytics pipeline: it
always produces a complete result, with zero setup, zero cost, zero network,
and no model of any kind. A local LLM (Ollama) is layered on top as a *quality
upgrade* by the callers, never as a prerequisite.

Why a separate module
---------------------
``voice_analytics_service`` already carries its own ``_EMERGENCY`` /
``_CLINICAL`` word lists for the Aria-Voice pipeline. WhatsApp needs the same
vocabulary, and copy-pasting it would guarantee the two channels' definitions
of "distress" drift apart — at which point the two dashboards quietly disagree
about the same patient. This module is the canonical home for that vocabulary.

Scope note: the Aria-Voice pipeline has **not** been repointed at this module.
It is working, shipped code, and rewiring it is outside the WhatsApp Phase 7
task boundary (root ``CLAUDE.md`` rule #1). Voice adoption is a deliberate
follow-up; until then this module is the source of truth for WhatsApp only,
and the voice lists are its seed.

Why frustration is scored separately from sentiment
---------------------------------------------------
A patient can be negative about their *health* ("मुझे बहुत दर्द हो रहा है" — I'm
in a lot of pain) while perfectly satisfied with the bot. Escalation must key
on frustration with the *service*, not on clinical distress; collapsing the two
would page the front desk for every unwell patient and train staff to ignore
the alert. :func:`score_text` therefore returns both, and callers escalate on
frustration while merely reporting sentiment.

Hinglish is first-class, not an afterthought: Kanpur/Lucknow/Gorakhpur contacts
routinely type romanised Hindi ("theek nahi", "bakwas"), which a pure
English lexicon scores as neutral and a pure Devanagari one misses entirely.
"""

from __future__ import annotations

import re
import unicodedata
from dataclasses import dataclass, field

# ── Lexicons ─────────────────────────────────────────────────────────────────
#
# Matched as substrings against a normalised (lowercased, punctuation-stripped)
# form, so short entries must stay distinctive enough not to fire inside longer
# unrelated words.

POSITIVE = (
    # English
    "thank", "thanks", "great", "good", "excellent", "helpful", "perfect",
    "appreciate", "wonderful", "nice", "awesome", "satisfied", "resolved",
    # Devanagari
    "धन्यवाद", "शुक्रिया", "बढ़िया", "अच्छा", "बहुत अच्छा", "ठीक है", "सही",
    # Hinglish
    "dhanyavad", "shukriya", "badhiya", "accha", "achha", "theek hai", "sahi",
)

NEGATIVE = (
    # English
    "bad", "worst", "poor", "terrible", "awful", "useless", "wrong",
    "problem", "issue", "complaint", "unhappy", "disappointed", "rude",
    "delay", "delayed", "waiting", "not working", "doesn't work", "cancel",
    # Devanagari
    "खराब", "बुरा", "गलत", "समस्या", "शिकायत", "देरी", "इंतज़ार", "काम नहीं",
    # Hinglish
    "kharab", "bura", "galat", "samasya", "shikayat", "deri", "intezaar",
    "kaam nahi", "theek nahi", "nahi ho raha",
)

FRUSTRATION = (
    # English — dissatisfaction with the *service*, not with one's health
    "useless", "ridiculous", "nonsense", "fed up", "frustrated", "annoyed",
    "again and again", "third time", "still waiting", "no response",
    "not listening", "stupid", "worst service", "pathetic", "waste of time",
    # Devanagari
    "बकवास", "बेकार", "परेशान", "तंग", "बार बार", "कोई जवाब नहीं", "फालतू",
    # Hinglish
    "bakwas", "bekar", "pareshan", "tang", "baar baar", "faltu",
    "koi jawab nahi", "time waste",
)

ESCALATION_REQUEST = (
    # Explicit asks for a human — the strongest containment-failure signal
    # there is, and free to detect.
    "agent", "human", "representative", "manager", "supervisor",
    "talk to someone", "speak to someone", "real person", "call me",
    "customer care", "helpline",
    "इंसान", "व्यक्ति", "प्रतिनिधि", "मैनेजर", "बात करनी है", "फोन करो",
    "insaan", "aadmi", "baat karni hai", "phone karo", "call karo",
)

EMERGENCY = (
    "emergency", "ambulance", "accident", "bleeding", "unconscious",
    "chest pain", "breathing", "urgent", "critical",
    "इमरजेंसी", "एम्बुलेंस", "दुर्घटना", "खून", "बेहोश", "सीने में दर्द",
    "साँस नहीं", "तुरंत",
    "emergency hai", "ambulance chahiye", "saans nahi",
)

CLINICAL_DISTRESS = (
    # Negative about one's *health*. Deliberately NOT counted as frustration —
    # see the module docstring.
    "pain", "hurts", "fever", "vomit", "dizzy", "weak", "suffering",
    "दर्द", "बुखार", "उल्टी", "चक्कर", "कमज़ोर", "तकलीफ",
    "dard", "bukhar", "ulti", "chakkar", "kamzor", "takleef",
)

# Bot replies that admit a miss. Used to classify a turn as a fallback without
# needing the graph's own signal — a safety net for paths that never set one.
FALLBACK_MARKERS = (
    "i don't have", "i do not have", "i'm not sure", "i am not sure",
    "cannot help", "can't help", "unable to", "please contact",
    "मुझे नहीं पता", "मैं मदद नहीं कर", "संपर्क करें", "जानकारी नहीं",
)


# ── Normalisation ────────────────────────────────────────────────────────────

_PUNCT_RE = re.compile(r"[^\w\sऀ-ॿ]+", re.UNICODE)
_WS_RE = re.compile(r"\s+")


def normalise(text: str) -> str:
    """Lowercase, strip punctuation, collapse whitespace. Devanagari-safe.

    Unicode NFKC first so visually-identical Devanagari sequences compare
    equal; the character-class keeps the Devanagari block (U+0900–U+097F)
    alongside ``\\w`` so Hindi text survives punctuation stripping intact.
    """
    if not text:
        return ""
    folded = unicodedata.normalize("NFKC", text).lower()
    return _WS_RE.sub(" ", _PUNCT_RE.sub(" ", folded)).strip()


def _hits(haystack: str, needles: tuple[str, ...]) -> int:
    """Count how many distinct lexicon entries appear in ``haystack``."""
    return sum(1 for n in needles if n in haystack)


# ── Scoring ──────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class TextScore:
    """Deterministic score for one piece of text.

    ``sentiment_score`` is −1.0 … +1.0. ``frustration_score`` is 0.0 … 1.0 and
    measures dissatisfaction with the *service* only.
    """

    sentiment: str = "neutral"
    sentiment_score: float = 0.0
    frustration_score: float = 0.0
    is_emergency: bool = False
    is_clinical_distress: bool = False
    wants_human: bool = False
    matched: tuple[str, ...] = field(default_factory=tuple)


def score_text(text: str) -> TextScore:
    """Score one message deterministically. Never raises; empty text → neutral.

    Frustration outranks plain negativity when labelling: a contact who is
    *frustrated* is an escalation candidate, while one who is merely negative
    (often about their health) is not.
    """
    norm = normalise(text)
    if not norm:
        return TextScore()

    pos = _hits(norm, POSITIVE)
    neg = _hits(norm, NEGATIVE)
    fru = _hits(norm, FRUSTRATION)
    emergency = _hits(norm, EMERGENCY) > 0
    clinical = _hits(norm, CLINICAL_DISTRESS) > 0
    wants_human = _hits(norm, ESCALATION_REQUEST) > 0

    # Typographic anger: SHOUTING and "?????" are strong frustration signals
    # that carry no vocabulary at all, so no lexicon would ever catch them.
    letters = [c for c in text if c.isalpha()]
    shouting = len(letters) >= 8 and sum(c.isupper() for c in letters) / len(letters) > 0.7
    repeated_punct = bool(re.search(r"[?!]{3,}", text))

    frustration = min(
        1.0,
        0.34 * fru + (0.2 if shouting else 0.0) + (0.15 if repeated_punct else 0.0)
        + (0.25 if wants_human else 0.0),
    )

    # Clinical distress must not drag service sentiment negative on its own —
    # it is reported as its own flag instead.
    raw = pos - neg - fru
    denominator = max(1, pos + neg + fru)
    sentiment_score = max(-1.0, min(1.0, raw / denominator))

    if frustration >= 0.5:
        label = "frustrated"
    elif sentiment_score <= -0.25:
        label = "negative"
    elif sentiment_score >= 0.25:
        label = "positive"
    else:
        label = "neutral"

    matched: list[str] = []
    if emergency:
        matched.append("emergency")
    if clinical:
        matched.append("clinical_distress")
    if wants_human:
        matched.append("wants_human")
    if shouting:
        matched.append("shouting")

    return TextScore(
        sentiment=label,
        sentiment_score=round(sentiment_score, 3),
        frustration_score=round(frustration, 3),
        is_emergency=emergency,
        is_clinical_distress=clinical,
        wants_human=wants_human,
        matched=tuple(matched),
    )


def looks_like_fallback(reply_text: str) -> bool:
    """True when a bot reply reads as an admission that it could not answer."""
    return _hits(normalise(reply_text), FALLBACK_MARKERS) > 0


def detect_repetition(messages: list[str]) -> int:
    """Count how many inbound messages repeat an earlier one near-verbatim.

    A contact rephrasing the same question is the clearest behavioural signal
    that the bot is not landing — and unlike sentiment it needs no vocabulary
    at all, so it works identically in every language the channel serves.
    """
    seen: set[str] = set()
    repeats = 0
    for raw in messages:
        norm = normalise(raw)
        if len(norm) < 8:  # "ok"/"haan" repeat harmlessly; ignore them
            continue
        if norm in seen:
            repeats += 1
        seen.add(norm)
    return repeats
