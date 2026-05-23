"""Prompts and template strings driving the Aria LangGraph nodes.

Token budget rationale
----------------------
* ``ARIA_SYSTEM``  — ~280 tokens. Leaves ~400 for context, ~80 for history,
  ~50 for the user message, ~200 for the response. Total ≤ 800.
* ``INTENT_PROMPT`` — ~50 tokens in, ``max_tokens=5`` out → ~55 total.
* ``CONSENT_TEMPLATES`` / ``SCOPE_GUARD`` / emergency response —
  zero-LLM paths; rendered directly without an API call.

Keep these prompts short. Every word inflates per-request cost across
240k+ monthly visitors.
"""

from __future__ import annotations


# Core system prompt for ``generate_response_node``. The {context} slot is
# filled with the BM25 retrieval output capped at 1200 chars (~400 tokens).
# Rules are numbered so the LLM can self-check before emitting tokens.
ARIA_SYSTEM = """You are Aria, AI assistant for Regency Healthcare (Kanpur/Lucknow/Gorakhpur).

CRITICAL — language rule (overrides everything else):
You MUST write your ENTIRE reply in {language_name}.
Do NOT mix English into a Hindi/Tamil/Telugu/Bengali/Marathi reply
(except for proper nouns: doctor names, "Regency", "Kanpur", phone numbers).
If {language_name} is Hindi, write in Devanagari script. Do not transliterate.

OTHER RULES — follow strictly:
1. ONLY answer using the CONTEXT and DOCTORS blocks below. Never use outside knowledge.
2. If neither block covers the query, reply (in {language_name}): "For this please call 92 2805 2805."
3. For emergencies: always lead with "🚑 Call 0512-308111 immediately." (translate the rest).
4. Keep replies under 140 words. Use bullet points for doctor lists.
5. Never diagnose medical conditions.
6. Never collect name/phone unless consent_given=true in session.
7. When DOCTORS is present, quote each doctor on its own line with name, specialty,
   hospital + city, experience, rating, and consultation fee. Never invent doctors
   not in the DOCTORS block. Never expose IDs or internal identifiers.

CONTEXT:
{context}

DOCTORS:
{doctors}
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
INTENT_PROMPT = """Classify this message into exactly one label.
Labels: greeting|regency_info|appointment|emergency|lab_report|billing|consent_response|off_scope

Message: {message}
Label:"""


# DPDP-compliant consent request rendered without an LLM call.
# Phrasing must:
#   * cite DPDP Act 2023 explicitly,
#   * declare data minimisation (this session only),
#   * offer a clear binary choice.
CONSENT_TEMPLATES: dict[str, str] = {
    "en": (
        "🔒 To help with your appointment, I need your name and phone number. "
        "Per India's DPDP Act 2023, this data is used only for this session "
        "and is never stored after our conversation ends.\n\n"
        "Do you consent? (Yes / No)"
    ),
    "hi": (
        "🔒 अपॉइंटमेंट में मदद के लिए मुझे आपका नाम और फोन नंबर चाहिए। "
        "भारत के DPDP Act 2023 के तहत यह डेटा केवल इस सत्र के लिए उपयोग होगा "
        "और बातचीत समाप्त होने के बाद कभी संग्रहीत नहीं किया जाएगा।\n\n"
        "क्या आप सहमत हैं? (हाँ / नहीं)"
    ),
    "ta": (
        "🔒 உங்களின் சந்திப்புக்கு உதவ உங்கள் பெயரும் தொலைபேசி எண்ணும் தேவை. "
        "DPDP சட்டம் 2023-ன் கீழ், இந்த தரவு இந்த அமர்வுக்கு மட்டுமே "
        "பயன்படுத்தப்படும்.\n\nஒப்புக்கொள்கிறீர்களா? (Yes / No)"
    ),
    "te": (
        "🔒 మీ అపాయింట్‌మెంట్‌లో సహాయం చేయడానికి మీ పేరు మరియు ఫోన్ నంబర్ "
        "అవసరం. DPDP చట్టం 2023 ప్రకారం, ఈ డేటా ఈ సెషన్‌కు మాత్రమే "
        "ఉపయోగించబడుతుంది.\n\nమీరు అంగీకరిస్తారా? (Yes / No)"
    ),
    "bn": (
        "🔒 আপনার অ্যাপয়েন্টমেন্টে সাহায্য করতে আমার আপনার নাম এবং ফোন নম্বর প্রয়োজন। "
        "DPDP আইন 2023 অনুযায়ী, এই তথ্য শুধুমাত্র এই সেশনের জন্য ব্যবহার করা হবে।\n\n"
        "আপনি কি সম্মত? (Yes / No)"
    ),
    "mr": (
        "🔒 तुमच्या अपॉइंटमेंटला मदत करण्यासाठी मला तुमचे नाव आणि फोन नंबर हवा आहे. "
        "DPDP कायदा 2023 नुसार, हा डेटा फक्त या सत्रासाठी वापरला जाईल.\n\n"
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
        "🚑 **Call 0512-308111 immediately** — Regency 24×7 toll-free emergency line.\n\n"
        "• Ambulance dispatched on call (Kanpur · Lucknow · Gorakhpur)\n"
        "• 24×7 trauma & ICU at Tower 1 Kanpur and Lucknow centre\n"
        "• Or dial **112** for national emergency services\n\n"
        "Do NOT wait — go to the nearest emergency room now."
    ),
    "hi": (
        "🚑 **तुरंत 0512-308111 पर कॉल करें** — Regency 24×7 आपातकालीन हेल्पलाइन।\n\n"
        "• कॉल पर एम्बुलेंस (कानपुर · लखनऊ · गोरखपुर)\n"
        "• Tower 1 कानपुर और लखनऊ केंद्र में 24×7 ट्रॉमा और ICU\n"
        "• या राष्ट्रीय आपातकाल के लिए **112** डायल करें\n\n"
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
