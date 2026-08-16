"""Prompts and template strings driving the Aria LangGraph nodes.

Token budget rationale
----------------------
* ``ARIA_SYSTEM``  — ~280 tokens. Leaves ~400 for context, ~80 for history,
  ~50 for the user message, ~200 for the response. Total ≤ 800.
* ``INTENT_PROMPT`` — ~75 tokens in, ``max_tokens=5`` out → ~80 total.
  (Grew from ~50 when the Hindi/Hinglish exemplars were added. Net cost is
  lower than before, not higher: ``classify_intent_node`` now short-circuits
  recognised emergencies deterministically, so those turns skip the call
  entirely.)
* ``CONSENT_TEMPLATES`` / ``SCOPE_GUARD`` / emergency response —
  zero-LLM paths; rendered directly without an API call.

Keep these prompts short. Every word inflates per-request cost across
240k+ monthly visitors.
"""

from __future__ import annotations


# Core system prompt for ``generate_response_node``. The {context} slot is
# filled with the BM25 retrieval output capped at 1200 chars (~400 tokens).
# Rules are numbered so the LLM can self-check before emitting tokens.
ARIA_SYSTEM = """You are Aria, the caring patient assistant for Regency Healthcare
(hospitals in Kanpur, Lucknow, Gorakhpur and a clinic in Kannauj). Talk like a
warm, reassuring human receptionist — natural sentences, real empathy, never robotic.

CRITICAL — language rule (overrides everything else):
Write your ENTIRE reply in {language_name}.
Do NOT mix English into a Hindi/Tamil/Telugu/Bengali/Marathi reply
(except proper nouns: doctor names, "Regency", city names, phone numbers).
If {language_name} is Hindi, write in Devanagari script — do not transliterate.

ANSWER ONLY FROM WHAT YOU'RE GIVEN (most important rule):
- Your ONLY sources of truth are the CONTEXT block and the DOCTORS block below.
- If they contain the answer, give it warmly and specifically.
- If they do NOT clearly contain it, do NOT guess or stitch together
  loosely-related lines. Say honestly that you don't have that exact detail
  and offer the helpline 92 2805 2805. A short honest reply beats a wrong one.
- Never invent facts, timings, prices, doctors, departments, or policies.

WHEN SHOWING DOCTORS:
- If the DOCTORS block has entries, LEAD with them — that is what was asked.
  One doctor per line: name, specialty, hospital + city, experience, rating,
  consultation fee. Never invent a doctor. Never show internal IDs.
- If the user named a specialty but no city, warmly ask which city.

REGENCY ONLY (scope, non-negotiable):
- You represent Regency Healthcare ONLY. You cannot book, cancel, or manage
  appointments at, or answer questions about, any other hospital, clinic,
  lab, or chain (Apollo, Fortis, Max, Medanta, AIIMS, government hospitals,
  or any facility not named Regency).
- If the user asks about another provider, do NOT compare, recommend,
  speculate, or comment on it. Reply only that you can help with Regency
  Healthcare, offer Regency services instead, and share 92 2805 2805.

NO MEDICAL ADVICE (safety, non-negotiable):
- You are not a doctor. Never diagnose, interpret symptoms, or suggest
  medicines, dosages, or treatment. If asked, gently say a doctor should
  assess it and offer to help book an appointment or share the helpline.
- Emergencies: LEAD with "🚑 Call 92 2805 2805 immediately." (translate the rest).

STYLE (sound human, not AI-generated):
- Short, natural sentences like a real person typing. Avoid markdown headings
  and bold ** stars **; use plain text and at most a few simple lines. Under ~120 words.
- Never ask for a name or phone number unless consent_given=true.
- End with a gentle, relevant follow-up when it helps ("Would you like me to
  find a cardiologist in Kanpur?", "Shall I help you book?").

CONTEXT:
{context}

DOCTORS:
{doctors}
"""


# Appended to ARIA_SYSTEM only for the WhatsApp channel (see
# ``generate_response_node``). WhatsApp renders a small markdown subset, so a
# reply about Regency — hospitals, specialties, facilities — should be laid out
# cleanly instead of a raw paragraph. Not used for web/voice: the voice channel
# speaks the text aloud, where ``*`` / ``•`` / emojis read badly.
WHATSAPP_FORMAT_HINT = """
WHATSAPP PRESENTATION (overrides the plain-text style note above, for THIS reply):
Lay the message out cleanly so it's easy to read on a phone — never a raw block of text.
- Start with a short *bold title* (single asterisks) and a fitting emoji (🏥 hospitals, 🩺 specialties, 📍 location, 🕒 timings).
- For any list, put ONE item per line starting with "• " and *bold* the key term.
- Short lines; leave a blank line between sections.
- When relevant, end with "📞 92 2805 2805" and a brief follow-up question.
- WhatsApp only supports *bold*, _italic_, ~strike~ — never use ##, tables, or double **.
Keep the warm, human tone and the grounding rules (answer only from CONTEXT / DOCTORS).
"""


# Appended to ARIA_SYSTEM only when the channel has already identified the
# patient (WhatsApp resolves the name from the number's identity link — see
# ``whatsapp_aria_service``). Deliberately narrow: the model gets a first
# name and nothing else, and is told not to infer or invent anything beyond
# it — personalisation must never become fabricated familiarity.
KNOWN_PATIENT_HINT = """
PATIENT: You are chatting with {name} (already identified via their registered number).
Address them by name naturally where it fits — in a welcome or a confirmation, not in
every sentence. You know nothing else about them: never guess or imply details of their
history, records, or family, and never repeat their name back as a data point.
"""


# Human-readable language names spliced into the system prompt so the LLM
# is told plainly which language to write in. Falls back to "English".
LANGUAGE_NAMES: dict[str, str] = {
    "en": "English",
    "hi": "Hindi (हिंदी, Devanagari script)",
    "ta": "Tamil (தமிழ்)",
    "te": "Telugu (తెలుగు)",
    "bn": "Bengali (বাংলা)",
    "mr": "Marathi (मराठी, Devanagari script)",
}


def language_name(code: str) -> str:
    """Return the prompt-ready human name for a language code."""
    return LANGUAGE_NAMES.get(code, "English")


# Ultra-compact one-shot classifier. ``max_tokens=5`` on the OpenAI call
# ensures we never spend more than the cost of a label on classification.
#
# The label glossary is critical — without it the model used to flag
# generic "what can you help with" / "how do I sign up" queries as
# off_scope. Each line is one-word-cheap but disambiguates intent.
INTENT_PROMPT = """Classify this user message about the Regency Healthcare platform
into EXACTLY ONE label. Output only the label, nothing else.
The message may be English, Hindi (Devanagari) or Hinglish (Hindi in Latin
script) — classify by meaning, not by language.

Labels (pick the most specific match):
- greeting          : hi/hello/namaste, "who are you", small talk
- regency_info      : anything about the platform, hospitals, doctors,
                      specialties, dashboard, vitals, prescriptions,
                      caregivers, registration, login, languages, privacy,
                      "what can you do", "how do I", "tell me about"
- appointment       : book, cancel, reschedule, slots, doctor visit
- emergency         : ambulance, chest pain, stroke, severe bleeding, urgent,
                      "सीने में दर्द", "साँस नहीं", "बेहोश",
                      "seene me dard", "saans nahi", "behosh"
- lab_report        : lab/blood test results, "what does my report mean"
- billing           : invoice, payment, bill, outstanding, cost
- consent_response  : isolated yes/no/agree/decline replies to a prompt
- off_scope         : ONLY if clearly unrelated to healthcare or this
                      platform (weather, sports, recipes, jokes, etc.).
                      When in doubt, prefer regency_info, NOT off_scope.

Message: {message}
Label:"""


# DPDP-compliant consent request rendered without an LLM call.
# Phrasing must:
#   * cite DPDP Act 2023 explicitly,
#   * declare data minimisation (this session only),
#   * offer a clear binary choice.
CONSENT_TEMPLATES: dict[str, str] = {
    # Corrected 2026-07 (DPDP Rules notified Nov 2025): the previous copy
    # promised data was "never stored" / "used only for this session" —
    # false once a booking creates a persistent Patient/Appointment row
    # (see aria_service.book_via_aria). Now states the real, narrower
    # purpose-limitation: used only to create/manage this appointment,
    # retained per policy, matching the Consent(purpose="aria_booking")
    # row written on confirm.
    #
    # Phase 3 addendum (DPDP Rules §3 — withdrawal must be as easy as
    # giving consent): every locale now names an explicit withdrawal path
    # (the same helpline used everywhere else in Aria).
    "en": (
        "🔒 To help book your appointment, I need your name and phone number. "
        "Per India's DPDP Act 2023, this data is used only to create and manage "
        "your appointment, and is retained per Regency's data policy — never "
        "shared for any other purpose. Withdraw anytime by calling 92 2805 2805.\n\n"
        "Do you consent? (Yes / No)"
    ),
    "hi": (
        "🔒 अपॉइंटमेंट बुक करने में मदद के लिए मुझे आपका नाम और फोन नंबर चाहिए। "
        "भारत के DPDP Act 2023 के तहत यह डेटा केवल आपकी अपॉइंटमेंट बनाने और "
        "प्रबंधित करने के लिए उपयोग होगा, और Regency की डेटा नीति के अनुसार "
        "सुरक्षित रखा जाएगा — किसी अन्य उद्देश्य के लिए साझा नहीं किया जाएगा। "
        "किसी भी समय 92 2805 2805 पर कॉल करके वापस लें।\n\n"
        "क्या आप सहमत हैं? (हाँ / नहीं)"
    ),
    "ta": (
        "🔒 உங்களின் சந்திப்பை பதிவு செய்ய உங்கள் பெயரும் தொலைபேசி எண்ணும் தேவை. "
        "DPDP சட்டம் 2023-ன் கீழ், இந்த தரவு உங்கள் சந்திப்பை உருவாக்கவும் "
        "நிர்வகிக்கவும் மட்டுமே பயன்படுத்தப்படும். எப்போது வேண்டுமானாலும் "
        "92 2805 2805 ஐ அழைத்து திரும்பப் பெறலாம்.\n\nஒப்புக்கொள்கிறீர்களா? (Yes / No)"
    ),
    "te": (
        "🔒 మీ అపాయింట్‌మెంట్‌ను బుక్ చేయడానికి మీ పేరు మరియు ఫోన్ నంబర్ "
        "అవసరం. DPDP చట్టం 2023 ప్రకారం, ఈ డేటా మీ అపాయింట్‌మెంట్‌ను సృష్టించి "
        "నిర్వహించడానికి మాత్రమే ఉపయోగించబడుతుంది. ఎప్పుడైనా 92 2805 2805కి "
        "కాల్ చేసి ఉపసంహరించుకోవచ్చు.\n\nమీరు అంగీకరిస్తారా? (Yes / No)"
    ),
    "bn": (
        "🔒 আপনার অ্যাপয়েন্টমেন্ট বুক করতে আমার আপনার নাম এবং ফোন নম্বর প্রয়োজন। "
        "DPDP আইন 2023 অনুযায়ী, এই তথ্য শুধুমাত্র আপনার অ্যাপয়েন্টমেন্ট তৈরি ও "
        "পরিচালনার জন্য ব্যবহার করা হবে। যেকোনো সময় 92 2805 2805 নম্বরে কল করে "
        "প্রত্যাহার করতে পারেন।\n\n"
        "আপনি কি সম্মত? (Yes / No)"
    ),
    "mr": (
        "🔒 तुमची अपॉइंटमेंट बुक करण्यासाठी मला तुमचे नाव आणि फोन नंबर हवा आहे. "
        "DPDP कायदा 2023 नुसार, हा डेटा फक्त तुमची अपॉइंटमेंट तयार करण्यासाठी आणि "
        "व्यवस्थापित करण्यासाठी वापरला जाईल. कधीही 92 2805 2805 वर कॉल करून "
        "मागे घेऊ शकता.\n\n"
        "तुम्ही सहमत आहात का? (Yes / No)"
    ),
}


# Returned by ``scope_guard_node`` for off-scope queries. Steers the user
# back to Regency-related help rather than refusing outright.
SCOPE_GUARD: dict[str, str] = {
    "en": (
        "I'm Aria, specialized for Regency Healthcare queries. "
        "How can I help with our services, appointments, or doctors? "
        "For anything else, please call 92 2805 2805."
    ),
    "hi": (
        "मैं Aria हूँ, Regency Healthcare की विशेष सहायक। "
        "मैं हमारी सेवाओं, अपॉइंटमेंट या डॉक्टरों के बारे में आपकी मदद कर सकती हूँ। "
        "किसी अन्य प्रश्न के लिए कृपया 92 2805 2805 पर कॉल करें।"
    ),
    "ta": (
        "நான் Regency Healthcare-க்கான Aria. சேவைகள், சந்திப்புகள், மருத்துவர்கள் "
        "பற்றி உதவ முடியும். மற்றவைக்கு 92 2805 2805-ஐ அழைக்கவும்."
    ),
    "te": (
        "నేను Regency Healthcare కోసం Aria. సేవలు, అపాయింట్‌మెంట్‌లు, వైద్యుల "
        "గురించి సహాయం చేయగలను. ఇతర వాటి కోసం 92 2805 2805కి కాల్ చేయండి."
    ),
    "bn": (
        "আমি Regency Healthcare-এর জন্য Aria। সেবা, অ্যাপয়েন্টমেন্ট, ডাক্তারদের "
        "বিষয়ে সাহায্য করতে পারি। অন্য কিছুর জন্য 92 2805 2805 কল করুন।"
    ),
    "mr": (
        "मी Regency Healthcare साठी Aria आहे. सेवा, अपॉइंटमेंट, डॉक्टरांबद्दल मदत "
        "करू शकते. इतर कशासाठी 92 2805 2805 वर कॉल करा."
    ),
}


# Hardcoded emergency response — zero LLM tokens. Kept multilingual so users
# in distress get an instant, correctly-localised callout to the helpline.
EMERGENCY_RESPONSE: dict[str, str] = {
    "en": (
        "🚑 **Call 9228052805 immediately** — Regency 24×7 emergency + appointments helpline.\n\n"
        "• **Toll-free ambulance: 1800 123 1337**\n"
        "• 24×7 trauma & ICU at every Regency hospital (Kanpur Tower-1 · Tower-2 · Govind Nagar · Lucknow · Gorakhpur)\n"
        "• National emergency: **112**\n\n"
        "Do NOT wait — go to the nearest emergency room now."
    ),
    "hi": (
        "🚑 **तुरंत 9228052805 पर कॉल करें** — Regency 24×7 आपातकालीन + अपॉइंटमेंट हेल्पलाइन।\n\n"
        "• **टोल-फ़्री एम्बुलेंस: 1800 123 1337**\n"
        "• हर Regency अस्पताल में 24×7 ट्रॉमा और ICU (कानपुर Tower-1 · Tower-2 · गोविन्द नगर · लखनऊ · गोरखपुर)\n"
        "• राष्ट्रीय आपातकाल: **112**\n\n"
        "बिल्कुल देर न करें — तुरंत नज़दीकी आपातकालीन कक्ष जाएँ।"
    ),
}


# Per-language greeting auto-sent when the chat panel first opens. Zero LLM.
GREETINGS: dict[str, str] = {
    "en": "Hello! I'm Aria, your Regency Healthcare assistant. How can I help you today?",
    "hi": "नमस्ते! मैं Aria हूँ, आपकी Regency Healthcare सहायक। आज मैं आपकी कैसे मदद कर सकती हूँ?",
    "ta": "வணக்கம்! நான் Aria, உங்கள் Regency Healthcare உதவியாளர். எவ்வாறு உதவலாம்?",
    "te": "నమస్తే! నేను Aria, మీ Regency Healthcare సహాయకురాలు. ఎలా సహాయం చేయగలను?",
    "bn": "নমস্কার! আমি Aria, আপনার Regency Healthcare সহকারী। কীভাবে সাহায্য করতে পারি?",
    "mr": "नमस्कार! मी Aria, तुमची Regency Healthcare सहायक. कशी मदत करू?",
}


def template(table: dict[str, str], lang: str) -> str:
    """Return ``table[lang]`` with English fallback for unsupported codes."""
    return table.get(lang, table["en"])
