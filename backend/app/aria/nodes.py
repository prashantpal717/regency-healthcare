"""Pure-function LangGraph nodes for the Aria conversation graph.

Each node takes the current ``AriaConversationState`` and returns a partial
state dictionary. Nodes must remain side-effect-free apart from optional
OpenAI calls — no FastAPI imports, no DB writes, no HTTP requests beyond
the OpenAI SDK.

Token discipline
----------------
* ``classify_intent_node``      — single OpenAI call, ``max_tokens=5``.
* ``generate_response_node``    — single OpenAI call, ``max_tokens=200``.
* ``detect_language_node``      — zero LLM tokens (``langdetect``).
* ``consent_node`` / ``parse_consent_node`` — zero LLM tokens.
* ``scope_guard_node`` / ``emergency_node`` — zero LLM tokens.
* ``retrieve_context_node``     — zero LLM tokens (BM25 only).
"""

from __future__ import annotations

import re
from functools import lru_cache
from typing import Optional

from langchain_core.messages import AIMessage, HumanMessage

from app.ai.openai_params import chat_output_kwargs
from app.aria import prompts, retriever
from app.aria.state import AriaConversationState
from app.config import settings


# ── OpenAI client singleton ────────────────────────────────────────────────


@lru_cache(maxsize=1)
def _openai_client():
    """Return a cached OpenAI client, or ``None`` when no key is configured.

    Cached so we don't construct a new HTTP session on every node call. The
    None branch lets the service fall back to deterministic stub responses
    so the rest of the platform stays runnable in pure dev mode.
    """
    if not settings.OPENAI_API_KEY:
        return None
    try:
        from openai import OpenAI  # local import keeps cold-start fast
        return OpenAI(api_key=settings.OPENAI_API_KEY)
    except Exception:
        return None


# ── PII detection ─────────────────────────────────────────────────────────


# Indian phone number — 10 digits, optional +91 / 0 prefix, optional spaces.
_PHONE_RE = re.compile(r"(?:\+?91[-\s]?)?[6-9]\d{9}")
# Naive "name" heuristic — sentences with "my name is" / "i am" capture.
_NAME_RE = re.compile(
    r"(?:my name is|i am|mera naam|i'm|naam hai)\s+([A-Za-zऀ-ॿ]{2,})",
    re.IGNORECASE,
)


def _contains_pii(text: str) -> bool:
    """Best-effort PII detector — phone OR name pattern."""
    return bool(_PHONE_RE.search(text) or _NAME_RE.search(text))


def _last_user_message(state: AriaConversationState) -> str:
    """Return the text of the most recent ``HumanMessage`` in state."""
    for msg in reversed(state.get("messages", [])):
        if isinstance(msg, HumanMessage):
            return msg.content or ""
    return ""


# ── Nodes ──────────────────────────────────────────────────────────────────


def detect_language_node(state: AriaConversationState) -> dict:
    """Detect language of the user's last message.

    Detection waterfall (most-reliable first):
      1. **Script range scan** — count code points in each Indic script
         block (Devanagari, Tamil, Telugu, Bengali, Gurmukhi/Marathi).
         Wins instantly when any non-Latin character is present, since
         a Devanagari letter is a 100% reliable signal for Hindi/Marathi.
      2. **Hinglish keyword scan** — short Latin-script messages like
         "kaise ho", "doctor chahiye" never trigger ``langdetect``'s
         min-length threshold, so we look for common Hindi-in-Latin
         tokens explicitly.
      3. **langdetect fallback** — only for ≥ 12-char Latin messages
         where the script and Hinglish passes both fail.
      4. **Client hint** — body's ``language`` field as last resort.

    This avoids ``langdetect``'s well-known instability on short inputs
    (it can flip a 3-word Hindi sentence to "ca" or "no" — both Latin
    languages that share letter frequency with English).
    """
    # Explicit lock — the caller (WhatsApp per-conversation language
    # persistence) has already resolved the language for the whole
    # conversation, so we must NOT re-detect off a single message (a Hindi
    # user typing one English word must keep getting Hindi). Web/voice never
    # set this, so their per-turn detection is unchanged.
    if state.get("language_locked"):
        lang = state.get("language", "en")
        return {"language": lang if lang in _SUPPORTED_LANGS else "en"}

    text = _last_user_message(state).strip()
    return {"language": detect_language(text, state.get("language", "en"))}


# Common Hinglish (Hindi typed in Latin script) tokens. We require the
# token to appear as a whole word (padded with spaces / punctuation) so
# "hai" doesn't false-match "Shaikh", "kaise" doesn't match "casein", etc.
_HINGLISH_TOKENS: set[str] = {
    "hai", "haan", "nahi", "nahin", "kya", "kaise", "kahan", "kab",
    "kyun", "kyon", "kaun", "konsa", "kitna", "kitne", "mujhe", "muje",
    "humein", "hume", "aap", "tum", "main", "mein", "mera", "meri",
    "namaste", "namaskar", "dhanyavad", "shukriya",
    "chahiye", "chaiye", "batao", "dikhao", "bolo",
    "doctor", "dawai", "ilaaj", "ilaj", "marz", "bimari",
    "appointment", "milna", "milni", "dekhna", "dikhana",
    "ka", "ki", "ke", "ko", "se", "par", "wala", "wali", "vala",
    "achha", "accha", "theek", "thik",
}


def _looks_hinglish(text: str) -> bool:
    """Heuristic: count whole-word Hinglish tokens vs total word count.

    Two-or-more matched tokens *or* one match in a short ≤ 4-word
    message is enough — short queries like "doctor chahiye" should win
    on a single decisive token.
    """
    import re
    words = re.findall(r"[A-Za-z]+", text.lower())
    if not words:
        return False
    matches = sum(1 for w in words if w in _HINGLISH_TOKENS)
    return matches >= 2 or (matches >= 1 and len(words) <= 4)


_SUPPORTED_LANGS = ("en", "hi", "ta", "te", "bn", "mr")


def detect_language(text: str, hint: str = "en") -> str:
    """Language code for ``text`` via the script → Hinglish → langdetect waterfall.

    Deterministic and instant for the common cases; ``hint`` only breaks the
    Devanagari Hindi/Marathi tie and is the final fallback for signal-less
    input. Crucially handles **Hinglish** (Hindi typed in Latin script, e.g.
    "doctor book karna hai") which ``langdetect`` alone mislabels as English.

    Extracted from ``detect_language_node`` so the WhatsApp per-conversation
    language resolver can reuse the exact same detection.
    """
    text = (text or "").strip()
    if not text:
        return hint if hint in _SUPPORTED_LANGS else "en"

    # 1. Script-block scan (a single non-Latin glyph is a 100% reliable signal).
    if any("ऀ" <= ch <= "ॿ" for ch in text):
        return "mr" if hint == "mr" else "hi"  # Devanagari: Hindi unless hinted Marathi
    if any("஀" <= ch <= "௿" for ch in text):
        return "ta"
    if any("ఀ" <= ch <= "౿" for ch in text):
        return "te"
    if any("ঀ" <= ch <= "৿" for ch in text):
        return "bn"

    # 2. Hinglish keyword scan (Latin-script Hindi).
    if _looks_hinglish(text):
        return "hi"

    # 3. langdetect — only for clearly longer messages (unstable on short input).
    if len(text) >= 12:
        try:
            from langdetect import DetectorFactory, detect
            DetectorFactory.seed = 0
            code = detect(text)
            if code in _SUPPORTED_LANGS:
                return code
        except Exception:
            pass

    # 4. Honour the hint if supported, else English.
    return hint if hint in _SUPPORTED_LANGS else "en"


def classify_intent_node(state: AriaConversationState) -> dict:
    """Classify the last user message into one of ``INTENT_LABELS``.

    Uses ``gpt-5-nano`` with ``max_tokens=5`` so the call costs <100 tokens.
    Also scans the message for PII so the consent gate can fire on the same
    turn that the user volunteers their phone number.
    """
    text = _last_user_message(state)
    pii = _contains_pii(text)

    # Emergency override — deterministic, zero tokens, evaluated before
    # everything else including the scope guard (see ``_is_emergency_text``).
    #
    # Why this pre-empts the LLM rather than backstopping it
    # ------------------------------------------------------
    # The fallback below only runs when the model is absent, raises, or returns
    # an unrecognised label. A *valid but wrong* label — "regency_info" for
    # "मुझे सीने में दर्द है" — passes the INTENT_LABELS membership check and
    # becomes final, so before this override there was no deterministic safety
    # net under emergency detection whenever OpenAI was reachable. Escalating a
    # patient in distress must not depend on a nano-tier model classifying
    # Hindi or Hinglish correctly.
    #
    # This mirrors the scope guard immediately below, which already pre-empts
    # the LLM for a commercial concern (never discuss another facility). A
    # clinical concern warrants at least the same treatment.
    #
    # Ordering: emergency wins over the scope guard on purpose. "chest pain,
    # should I go to Apollo?" must return Regency's emergency numbers, not the
    # "we only serve Regency" redirect — the scope guard exists to stop us
    # booking or speculating about a competitor, not to withhold help from
    # someone describing an emergency.
    if _is_emergency_text(text):
        return {"intent": "emergency", "pii_detected": pii}

    # Scope guardrails — deterministic, zero tokens, identical across
    # web / voice / WhatsApp and offline demo mode:
    #   * a message naming another hospital (Apollo, Fortis, AIIMS, "civil
    #     hospital"…) is off-scope by definition;
    #   * profanity / trolling / anatomy-with-no-clinical-question likewise.
    # Either way the reply comes from ``scope_guard_node``
    # (prompts.SCOPE_GUARD) — a fixed redirect, so nothing can be
    # hallucinated or engaged with.
    from app.aria import guardrails
    if guardrails.mentions_other_facility(text) or guardrails.is_off_topic(text):
        return {"intent": "off_scope", "pii_detected": pii}

    client = _openai_client()
    if client is None:
        # Deterministic keyword fallback — keeps the graph usable without
        # an OpenAI key in pure dev / test mode.
        intent = _keyword_intent_fallback(text)
        return {"intent": intent, "pii_detected": pii}

    try:
        completion = client.chat.completions.create(
            model=settings.OPENAI_MODEL,
            messages=[{"role": "user", "content": prompts.INTENT_PROMPT.format(message=text[:200])}],
            # Reasoning models need real headroom even for a one-word label
            # (a tiny cap returns an empty string once reasoning is deducted).
            **chat_output_kwargs(reasoning_cap=256, classic_cap=5, classic_temp=0.0),
        )
        raw = (completion.choices[0].message.content or "").strip().lower()
        intent = raw.split("\n")[0].strip()
        # Normalise — the LLM occasionally returns synonyms despite the prompt.
        from app.aria.state import INTENT_LABELS
        if intent not in INTENT_LABELS:
            intent = _keyword_intent_fallback(text)
        return {"intent": intent, "pii_detected": pii}
    except Exception:
        return {"intent": _keyword_intent_fallback(text), "pii_detected": pii}


# ── Emergency vocabulary (EN + Devanagari + Hinglish) ────────────────────────
#
# Matched as plain lowercased substrings, deliberately NOT with ``\b`` regex:
# ``app/aria/guardrails.py`` documents that Python's ``re`` does not treat
# Devanagari matras (े, ो, ा …) as word characters, so a trailing ``\b`` after a
# Hindi word silently fails to match. Substring matching sidesteps that
# entirely, which is why every entry below is either multi-word or a long,
# distinctive stem that cannot appear inside an unrelated word.
#
# Deliberately biased toward over-triggering. This branch is evaluated before
# every other intent, so "book a cardiology appointment, I get chest pain"
# escalates instead of opening the booking flow. That is the correct direction:
# showing a patient the emergency numbers when they did not need them costs
# them one extra tap, while missing a real cardiac presentation does not.
# Callers that branch on ``intent == "appointment"`` (notably
# ``whatsapp_aria_service``) therefore stand down on these turns by design.
#
# Kept separate from ``app.services.conversation_lexicon.EMERGENCY``, which
# serves retrospective sentiment analytics. The two overlap heavily, but tuning
# an analytics lexicon for recall must never silently redirect live clinical
# routing — a low-stakes edit changing who gets told to call an ambulance is
# exactly the coupling worth paying a little duplication to avoid.
_EMERGENCY_KEYWORDS: tuple[str, ...] = (
    # ── English: explicit escalation ────────────────────────────────────
    # The emergency *numbers* are matched separately — see
    # ``_EMERGENCY_NUMBER_RE`` below for why they cannot live here.
    "emergency", "ambulance",
    # ── English: cardiac / respiratory ──────────────────────────────────
    "chest pain", "pain in chest", "pain in my chest", "chest tightness",
    "heart attack", "cardiac arrest", "palpitation",
    "can't breathe", "cant breathe", "cannot breathe", "can not breathe",
    "not breathing", "stopped breathing", "trouble breathing",
    "difficulty breathing", "difficult to breathe", "shortness of breath",
    "short of breath", "breathless", "gasping", "choking", "suffocating",
    # ── English: neuro ──────────────────────────────────────────────────
    "stroke", "unconscious", "unresponsive", "passed out", "fainted",
    "fainting", "collapsed", "seizure", "convulsion", "paralysis",
    "paralysed", "paralyzed", "slurred speech", "sudden weakness",
    # ── English: bleeding / trauma / toxic ──────────────────────────────
    "bleeding", "blood loss", "vomiting blood", "blood in vomit",
    "coughing blood", "accident", "overdose", "poisoning", "poisoned",
    "swallowed poison", "snake bite", "severe burn",
    # ── English: obstetric ──────────────────────────────────────────────
    "labour pain", "labor pain", "water broke", "water has broken",
    # ── English: mental-health crisis ───────────────────────────────────
    "suicide", "suicidal", "kill myself", "end my life", "self harm",
    "harm myself",
    # ── Devanagari ──────────────────────────────────────────────────────
    "इमरजेंसी", "आपातकाल", "एम्बुलेंस", "अम्बुलेंस", "एंबुलेंस",
    "सीने में दर्द", "छाती में दर्द", "दिल का दौरा", "हार्ट अटैक",
    # "saans" appears with and without the candrabindu in real messages.
    "साँस नहीं", "सांस नहीं", "साँस लेने में", "सांस लेने में",
    "दम घुट", "बेहोश", "अचेत", "लकवा", "मिर्गी", "दौरा पड़",
    "खून बह", "खून आ रहा", "उल्टी में खून", "दुर्घटना", "एक्सीडेंट",
    "ज़हर", "जहर", "साँप ने काटा", "सांप ने काटा",
    "प्रसव पीड़ा", "आत्महत्या", "जान दे",
    # ── Hinglish (romanised — how patients actually type on WhatsApp) ───
    "seene me dard", "seene mein dard", "chhati me dard", "chati me dard",
    "dil ka daura", "saans nahi", "sans nahi", "saans lene", "sans lene",
    "dum ghut", "behosh", "lakwa", "mirgi", "khoon beh", "khoon bah",
    "khoon aa raha", "durghatna", "accident ho", "zahar", "jahar",
    "saanp ne kata", "sanp ne kata", "aatmhatya", "jaan de",
)

# Emergency helpline numbers, matched on word boundaries rather than as
# substrings.
#
# These previously sat in the keyword tuple above and were matched with plain
# ``in``, so the digits "112" hit inside any phone number containing them —
# "my number is 9112345678" classified as an emergency. Patients type their
# number into the booking flow constantly, and a national numbering plan where
# 9112…/8112…/7112… are ordinary mobile prefixes made that a frequent misfire.
# Crying wolf on phone numbers is not a harmless bias: it trains staff and the
# WhatsApp adapter to discount the very signal this branch exists to raise.
#
# ``\b`` is safe here where it is not for the Devanagari entries above —
# ASCII digits are word characters, so the boundary behaves as expected.
_EMERGENCY_NUMBER_RE = re.compile(r"\b(?:112|1337)\b")


def _is_emergency_text(text: str) -> bool:
    """Deterministic emergency detection. Zero tokens, identical everywhere.

    Single source of truth for both callers — the pre-LLM override in
    :func:`classify_intent_node` and the offline fallback in
    :func:`_keyword_intent_fallback`. Kept as one function so the two can never
    disagree about what counts as an emergency.
    """
    t = text.lower()
    return any(w in t for w in _EMERGENCY_KEYWORDS) or bool(_EMERGENCY_NUMBER_RE.search(t))


# ── Devanagari vocabulary for the non-emergency labels ───────────────────────
#
# The emergency list above is trilingual; every other label was Latin-script
# only, so a Devanagari appointment/billing/lab question fell through to
# ``regency_info``. Romanised Hinglish scored *better* than Hindi purely because
# words like "appointment", "report" and "bill" survive transliteration and
# matched the English entries by accident — Devanagari has no such luck.
# Measured at 61.9% Hindi vs 88.6% English before this
# (``scripts/eval_intent_classifier.py``).
#
# Matched as substrings, like the emergency list, so inflection is tolerated:
# "बदलना"/"बदलनी"/"बदलें" all contain the stem "बदल". A trailing boundary would
# reject every inflected form, which is most real messages.
#
# Two terms cannot be matched that way because a longer, unrelated, very common
# word starts with them, so they get explicit Devanagari-range lookarounds —
# the technique ``guardrails.py`` documents, and the reason ``\b`` is unusable
# here (Python's ``re`` excludes matras from ``\w``, so a trailing ``\b`` fails
# after any word ending in a vowel sign):
#   * बिल   (bill)      — inside बिलकुल  ("absolutely")
#   * बीमा  (insurance) — inside बीमार   ("sick"), which is a *clinical* word,
#                          so the collision would misfile symptom reports as
#                          billing questions.
_DEV_GUARDED_BILLING_RE = re.compile(r"(?<![ऀ-ॿ])(?:बिल|बीमा)(?![ऀ-ॿ])")

# English billing words that need word boundaries for the same reason the two
# Devanagari terms above do — a longer clinical word contains them:
#   * charge  — inside "discharge", which in a hospital is an IPD event, not a
#               price. Bare substring matching would route "when is my
#               discharge" to billing.
#   * deposit — safe alone, but kept here so the money-word list has one home.
# ``\b`` is reliable for these (ASCII, no combining marks).
_BILLING_WORD_RE = re.compile(r"\b(?:charges?|charged|prices?|refunds?|deposits?)\b")

# Note the mirror of the English list's "bare opd is deliberately excluded"
# rule: bare "समय" (time) is NOT here, because "ओपीडी का समय क्या है" is a
# facility-info question. Only the reschedule phrase "समय बदल" routes here.
_DEV_APPOINTMENT: tuple[str, ...] = (
    "अपॉइंटमेंट", "अपाइंटमेंट", "अपॉइनमेंट", "मुलाकात", "बुक", "रद्द",
    "समय बदल", "तारीख बदल", "दिखाना है", "दिखाना चाहता", "दिखाना चाहती",
    "मिलना है", "स्लॉट", "नंबर लगवा",
)
_DEV_LAB_REPORT: tuple[str, ...] = (
    "रिपोर्ट", "जाँच", "जांच", "टेस्ट", "पैथोलॉजी", "खून की",
)
_DEV_BILLING: tuple[str, ...] = (
    "भुगतान", "शुल्क", "फीस", "कैशलेस", "बकाया", "राशि", "खर्च", "पैसे",
    "रसीद", "इनवॉइस",
)
_DEV_GREETING: tuple[str, ...] = ("नमस्ते", "नमस्कार", "हैलो", "हाय")
_DEV_REGENCY_INFO: tuple[str, ...] = (
    "रेजेंसी", "अस्पताल", "डॉक्टर", "विभाग", "विशेषज्ञ", "ओपीडी",
    "कानपुर", "लखनऊ", "गोरखपुर", "कन्नौज", "पोर्टल", "दवा", "नुस्खा",
    "पर्चा", "पंजीकरण", "रजिस्टर", "लॉगिन", "मदद", "जानकारी", "सुविधा",
    "आश्रित", "देखभाल", "समय",
)


def _keyword_intent_fallback(text: str) -> str:
    """Cheap keyword classifier used when OpenAI is unavailable, or when
    the LLM's label can't be normalised. Defaults to ``regency_info`` for
    ambiguous-but-platform-shaped inputs so the RAG path still runs and
    the user gets a real answer instead of the scope-guard fallback.

    Order matters — more specific intents must be checked first, and
    ``emergency`` is checked before everything (see ``_EMERGENCY_KEYWORDS``).
    Each label pairs its Latin-script terms with a Devanagari tuple so the
    two scripts stay in step; adding a term to one without the other is the
    drift that made Hindi the weakest language on this path.
    """
    t = text.lower()
    if _is_emergency_text(text):
        return "emergency"
    # Billing precedes appointment, and that ordering is load-bearing.
    #
    # Every billing term is unambiguously about money (bill, fee, cost,
    # payment, insurance, invoice); the appointment tuple is mostly generic
    # verbs (book, consult, schedule, cancel) that also appear in questions
    # *about* a service rather than requests *for* one. With appointment first,
    # "how much does a cardiology consultation cost" matched "consult" and
    # never reached billing — the user asked a price question and got routed
    # into booking.
    #
    # This is the docstring's own "more specific intents must be checked first"
    # rule applied properly: a message naming money is a money question even
    # when it also names the service being priced. The reverse reading — that
    # "consultation" outranks "cost" — has no such justification.
    #
    # Accepted consequence: a compound like "book an appointment, do you take
    # insurance?" now answers the money half. Both halves are legitimate
    # readings of a two-part question, and neither is unsafe.
    if any(w in t for w in ("bill", "fee", "cost", "payment", "insurance",
                            "cashless", "invoice", "outstanding")) or \
            _BILLING_WORD_RE.search(t) or \
            any(w in t for w in _DEV_BILLING) or _DEV_GUARDED_BILLING_RE.search(t):
        return "billing"
    # Note: bare "opd" is deliberately NOT here — "OPD timings"/"OPD hours"
    # is a facility-info question, not a booking. "book an OPD slot" still
    # routes to appointment via "book"/"slot".
    if any(w in t for w in ("appointment", "book", "consult", "schedule",
                            "slot", "reschedule", "cancel")) or \
            any(w in t for w in _DEV_APPOINTMENT):
        return "appointment"
    if any(w in t for w in ("report", "lab", "test result", "blood report",
                            "loinc", "panel")) or \
            any(w in t for w in _DEV_LAB_REPORT):
        return "lab_report"
    # Only flag pure greetings — avoid catching "hi, can you find a doctor"
    # (or "नमस्ते, डॉक्टर चाहिए").
    short = t.strip()
    if short in ("hi", "hello", "hey", "namaste", "namaskar", "yo") or short in _DEV_GREETING:
        return "greeting"
    # Consent_response only fires on isolated yes/no — full sentences
    # should not be misread as a consent reply (covered below).
    # "हां" (no chandrabindu) is at least as common as "हाँ" in typed Hindi —
    # phone keyboards produce both, and an exact-match list must carry each.
    if short in ("yes", "no", "haan", "nahi", "हाँ", "हां", "नहीं", "नही",
                 "ठीक है", "सहमत", "ok", "agree", "decline"):
        return "consent_response"
    # Anything else that mentions a platform noun → regency_info.
    if any(w in t for w in ("regency", "hospital", "doctor", "specialty",
                            "department", "kanpur", "lucknow", "gorakhpur",
                            "portal", "dashboard", "vitals", "prescription",
                            "medication", "caregiver", "dependent", "register",
                            "sign up", "login", "account", "aria", "help",
                            "what can you", "how do i", "how to")) or \
            any(w in t for w in _DEV_REGENCY_INFO):
        return "regency_info"
    # Default — keep the RAG path warm. The retriever + scope-guard rule
    # in ARIA_SYSTEM will still bounce truly unrelated queries.
    return "regency_info"


def consent_node(state: AriaConversationState) -> dict:
    """Render the DPDP consent request — zero LLM tokens."""
    lang = state.get("language", "en")
    return {
        "response": prompts.template(prompts.CONSENT_TEMPLATES, lang),
        "requires_handoff": False,
    }


def parse_consent_node(state: AriaConversationState) -> dict:
    """Parse the user's yes/no reply to a consent prompt."""
    text = _last_user_message(state).lower().strip()
    affirmatives = ("yes", "y", "haan", "ha", "हाँ", "हां", "ok", "okay",
                    "sure", "agree", "consent", "i consent", "sahmat", "sehmat")
    consented = any(text.startswith(a) or f" {a} " in f" {text} " for a in affirmatives)
    return {"consent_given": consented}


def scope_guard_node(state: AriaConversationState) -> dict:
    """Return the off-scope redirect message — zero LLM tokens."""
    lang = state.get("language", "en")
    return {
        "response": prompts.template(prompts.SCOPE_GUARD, lang),
        "requires_handoff": True,
    }


def emergency_node(state: AriaConversationState) -> dict:
    """Return the hard-coded emergency response — zero LLM tokens."""
    lang = state.get("language", "en")
    em = prompts.EMERGENCY_RESPONSE.get(lang, prompts.EMERGENCY_RESPONSE["en"])
    return {"response": em, "requires_handoff": True}


def retrieve_context_node(state: AriaConversationState) -> dict:
    """Run the BM25 retriever and store the trimmed context in state."""
    query = _last_user_message(state)
    intent = state.get("intent", "regency_info")
    lang = state.get("language", "en")
    return {"retrieved_context": retriever.retrieve(query, intent, lang)}


def generate_response_node(state: AriaConversationState) -> dict:
    """Generate the final LLM response with retrieved context + doctors injected.

    Sliding window: only the last 4 turns of history are passed to keep the
    prompt under the 800-token budget. The context block is already capped
    at 1200 chars (~400 tokens) by the retriever; the doctors block is
    bounded by ``find_doctors(limit=5)`` (~5 × 200 chars = 1000 chars).
    """
    client = _openai_client()
    context = state.get("retrieved_context", "")
    doctors = state.get("doctor_results", "")
    user_text = _last_user_message(state)
    lang = state.get("language", "en")

    if client is None:
        # Offline stub — surface both context and doctor results directly.
        return {
            "response": _offline_stub(user_text, context, lang, doctors=doctors),
            "requires_handoff": not bool(context or doctors),
        }

    system = prompts.ARIA_SYSTEM.format(
        context=context or "(no context available)",
        doctors=doctors or "(no doctor lookup ran for this query)",
        language_name=prompts.language_name(lang),
    )
    # WhatsApp answers get phone-friendly layout (bold labels, bullets, emojis);
    # web/voice keep plain prose (voice is spoken aloud).
    if state.get("channel") == "whatsapp":
        system += prompts.WHATSAPP_FORMAT_HINT

    # Identified patient (e.g. WhatsApp number → Phase 2 link) → let the
    # model address them by name. Anonymous sessions skip this entirely.
    customer_name = (state.get("customer_name") or "").strip()
    if customer_name:
        system += prompts.KNOWN_PATIENT_HINT.format(name=customer_name)

    # Sliding window — last 4 turns max. We rebuild the wire-format messages
    # here rather than re-serialising the whole BaseMessage list so we never
    # leak system messages from previous turns.
    history: list[dict[str, str]] = []
    for msg in state.get("messages", [])[-8:]:
        if isinstance(msg, HumanMessage):
            history.append({"role": "user", "content": msg.content})
        elif isinstance(msg, AIMessage):
            history.append({"role": "assistant", "content": msg.content})

    if not history or history[-1]["role"] != "user":
        history.append({"role": "user", "content": user_text})

    try:
        completion = client.chat.completions.create(
            model=settings.OPENAI_MODEL,
            messages=[{"role": "system", "content": system}, *history[-4:]],
            **chat_output_kwargs(
                reasoning_cap=settings.ARIA_MAX_TOKENS,
                classic_cap=settings.ARIA_MAX_TOKENS,
                classic_temp=settings.ARIA_TEMPERATURE,
            ),
        )
        text = (completion.choices[0].message.content or "").strip()
        return {"response": text or _offline_stub(user_text, context, lang)}
    except Exception:
        return {
            "response": _offline_stub(user_text, context, lang),
            "requires_handoff": True,
        }


def _offline_stub(
    _user_text: str,
    context: str,
    lang: str,
    doctors: str = "",
) -> str:
    """Deterministic fallback used when no OpenAI key is configured.

    Composition order:
      1. Doctor lookup block (if any) — most relevant for "find me a..."
         queries; rendered first so the user sees real names + ratings
         straight away.
      2. KB context — sanitised markdown chunk from the BM25 retriever.
      3. Helpline footer — always appended for graceful escalation.
    """
    parts: list[str] = []

    if doctors and doctors.strip():
        parts.append(doctors.strip()[:1100])

    if context and context.strip():
        body = context.strip()
        lines = [ln for ln in body.split("\n") if ln.strip()]
        if lines and lines[0].lstrip().startswith("##"):
            lines = lines[1:]
        parts.append("\n".join(lines)[:800].rstrip())

    if not parts:
        return prompts.template(prompts.SCOPE_GUARD, lang)

    helpline = (
        "📞 अधिक जानकारी के लिए 92 2805 2805 पर कॉल करें।"
        if lang == "hi"
        else "📞 For more help call 92 2805 2805."
    )
    return "\n\n".join(parts + [helpline])
