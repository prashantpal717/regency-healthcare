"""Structured doctor lookup for Aria — augments BM25 RAG with live SQL.

Why a dedicated lookup instead of stuffing doctors into the markdown KB?
    Doctor rows churn (new joiners, ratings update, registration numbers
    issued). Re-baking the markdown chunk every time would couple the
    chatbot to a deploy cadence. Querying the live ``doctors`` table on
    every user turn keeps Aria's answers current without re-indexing.

Privacy contract (DPDP + clinical safety)
-----------------------------------------
Doctor cards in the public UI expose: name, qualification, specialty,
hospital, city, experience, rating, languages, fee, registration_number.
Everything else (UUIDs, foreign keys, e-mail, internal slot IDs) stays
server-side. The :func:`format_doctor_results` formatter mirrors that
contract exactly — no field that isn't already visible on the public
doctor card is ever passed to the LLM.

Flow
----
1. :func:`extract_search_terms` — cheap regex/keyword pass over the user
   message; returns ``{specialty?, city?, language?}`` or ``None`` when
   the query isn't a doctor search.
2. :func:`find_doctors` — async ORM query that filters + sorts by rating
   and returns up to ``limit`` ``Doctor`` rows with their specialty and
   hospital eager-loaded.
3. :func:`format_doctor_results` — sanitised, LLM-ready string suitable
   for splicing into the system prompt's CONTEXT block.
"""

from __future__ import annotations

import re
from typing import Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession


# ── Keyword tables ────────────────────────────────────────────────────────


# Map user keywords → specialty slug. The keys are lowercased substrings;
# we test the user query for any of them. Keep the right-hand side aligned
# with the ``slug`` column in the ``specialties`` table so the SQL filter
# is a direct equality check.
SPECIALTY_KEYWORDS: dict[str, str] = {
    # cardiology
    "cardio": "cardiology", "heart": "cardiology", "chest pain": "cardiology",
    "angioplasty": "cardiology", "bypass": "cardiology", "pacemaker": "cardiology",
    # neurology / neurosurgery
    "neurology": "neurology", "neuro": "neurology", "stroke": "neurology",
    "epilepsy": "neurology", "headache": "neurology", "migraine": "neurology",
    "neurosurg": "neurosurgery", "brain surgery": "neurosurgery",
    # orthopedics
    "ortho": "orthopedics", "bone": "orthopedics", "joint": "orthopedics",
    "knee": "orthopedics", "hip": "orthopedics", "fracture": "orthopedics",
    "back pain": "orthopedics", "spine": "orthopedics",
    # gastroenterology
    "gastro": "gastroenterology", "stomach": "gastroenterology",
    "liver": "gastroenterology", "acidity": "gastroenterology",
    # pulmonology
    "lung": "pulmonology", "asthma": "pulmonology", "breath": "pulmonology",
    "pulmo": "pulmonology", "cough": "pulmonology",
    # endocrinology
    "diabet": "endocrinology", "thyroid": "endocrinology",
    "hormone": "endocrinology", "endocrin": "endocrinology",
    # nephrology / urology
    "kidney": "nephrology", "dialysis": "nephrology", "renal": "nephrology",
    "nephro": "nephrology",
    "urolog": "urology", "prostate": "urology", "bladder": "urology",
    "stone": "urology",
    # oncology
    "cancer": "oncology", "oncolog": "oncology", "tumor": "oncology",
    "tumour": "oncology", "chemo": "oncology",
    # gynecology
    "gyne": "gynecology", "pregnan": "gynecology", "delivery": "gynecology",
    "obstet": "gynecology", "menstr": "gynecology", "ivf": "gynecology",
    "fertility": "gynecology",
    # pediatrics
    "pediatr": "pediatrics", "paediatr": "pediatrics", "child": "pediatrics",
    "baby": "pediatrics", "newborn": "pediatrics", "kid": "pediatrics",
    # dermatology
    "skin": "dermatology", "derma": "dermatology", "acne": "dermatology",
    "rash": "dermatology", "eczema": "dermatology",
    # ENT
    "ent": "ent", "ear": "ent", "nose": "ent", "throat": "ent",
    "sinus": "ent", "hearing": "ent",
    # ophthalmology
    "eye": "ophthalmology", "ophthal": "ophthalmology", "vision": "ophthalmology",
    "cataract": "ophthalmology", "retina": "ophthalmology",
    # dentistry
    "tooth": "dentistry", "dental": "dentistry", "dentist": "dentistry",
    # rheumatology
    "arthrit": "rheumatology", "rheuma": "rheumatology", "joint pain": "rheumatology",
    # plastic surgery
    "plastic surg": "plastic-surgery", "cosmetic": "plastic-surgery",
    "reconstruct": "plastic-surgery",
    # general medicine
    "general phys": "general-medicine", "general medic": "general-medicine",
    "fever": "general-medicine", "physician": "general-medicine",
    # emergency
    "emergency": "emergency", "trauma": "emergency", "casualty": "emergency",
}


# Hindi / Hinglish aliases — same keys produce the same slug.
# Multi-word phrases (e.g. "स्त्री रोग") MUST be listed before their
# single-word substrings because ``_first_match`` sorts by length desc and
# returns the longest match — so "स्त्री रोग" wins over "स्त्री".
SPECIALTY_KEYWORDS_HI: dict[str, str] = {
    # cardiology
    "हृदय रोग": "cardiology", "हृदय": "cardiology",
    "दिल का दौरा": "cardiology", "दिल": "cardiology",
    "हार्ट": "cardiology", "कार्डियो": "cardiology",
    "सीने में दर्द": "cardiology",
    # neurology / neurosurgery
    "तंत्रिका": "neurology", "मस्तिष्क": "neurology",
    "दिमाग": "neurology", "नस": "neurology",
    "सिरदर्द": "neurology", "माइग्रेन": "neurology",
    "मिर्गी": "neurology", "स्ट्रोक": "neurology",
    "न्यूरो सर्जरी": "neurosurgery", "ब्रेन सर्जरी": "neurosurgery",
    # orthopedics
    "हड्डी रोग": "orthopedics", "हड्डी": "orthopedics",
    "जोड़ों का दर्द": "orthopedics", "जोड़": "orthopedics",
    "घुटना": "orthopedics", "कूल्हा": "orthopedics",
    "कमर दर्द": "orthopedics", "पीठ दर्द": "orthopedics",
    "फ्रैक्चर": "orthopedics", "रीढ़": "orthopedics",
    "ऑर्थो": "orthopedics", "आर्थो": "orthopedics",
    # gastroenterology
    "पेट रोग": "gastroenterology", "पेट": "gastroenterology",
    "लिवर": "gastroenterology", "जिगर": "gastroenterology",
    "गैस्ट्रो": "gastroenterology", "एसिडिटी": "gastroenterology",
    # pulmonology
    "फेफड़े": "pulmonology", "फेफड़ा": "pulmonology",
    "दमा": "pulmonology", "अस्थमा": "pulmonology",
    "सांस": "pulmonology", "श्वास": "pulmonology",
    "खांसी": "pulmonology", "खाँसी": "pulmonology",
    # endocrinology
    "मधुमेह": "endocrinology", "डायबिटीज": "endocrinology",
    "शुगर": "endocrinology", "थायरॉइड": "endocrinology",
    "थायराइड": "endocrinology", "हार्मोन": "endocrinology",
    # nephrology
    "किडनी रोग": "nephrology", "किडनी": "nephrology",
    "गुर्दे": "nephrology", "गुर्दा": "nephrology",
    "डायलिसिस": "nephrology", "नेफ्रो": "nephrology",
    # urology
    "मूत्र रोग": "urology", "मूत्र": "urology",
    "पथरी": "urology", "प्रोस्टेट": "urology",
    "यूरोलॉजी": "urology",
    # oncology
    "कैंसर": "oncology", "ट्यूमर": "oncology",
    "ऑन्कोलॉजी": "oncology", "कीमोथेरेपी": "oncology",
    "कीमो": "oncology",
    # gynecology (CRITICAL — patient never asked for "गर्भ", they asked for "स्त्री रोग")
    "स्त्री रोग": "gynecology", "स्त्री": "gynecology",
    "महिला रोग": "gynecology", "महिला": "gynecology",
    "स्त्री विशेषज्ञ": "gynecology",
    "गायनेकोलॉजी": "gynecology", "गायनी": "gynecology",
    "ज़नाना": "gynecology", "जनाना": "gynecology",
    "गर्भावस्था": "gynecology", "गर्भ": "gynecology",
    "प्रसूति": "gynecology", "प्रसव": "gynecology",
    "आईवीएफ": "gynecology", "बांझपन": "gynecology",
    # pediatrics
    "बाल रोग": "pediatrics", "बच्चे": "pediatrics",
    "बच्चा": "pediatrics", "बच्चों": "pediatrics",
    "शिशु": "pediatrics", "नवजात": "pediatrics",
    "बाल विशेषज्ञ": "pediatrics",
    # dermatology
    "त्वचा रोग": "dermatology", "त्वचा": "dermatology",
    "चर्म रोग": "dermatology", "स्किन": "dermatology",
    "डर्मा": "dermatology", "मुहांसे": "dermatology",
    # ENT
    "कान नाक गला": "ent", "ईएनटी": "ent",
    "कान": "ent", "नाक": "ent", "गला": "ent",
    # ophthalmology
    "नेत्र रोग": "ophthalmology", "नेत्र": "ophthalmology",
    "आँख": "ophthalmology", "आंख": "ophthalmology",
    "मोतियाबिंद": "ophthalmology", "रेटिना": "ophthalmology",
    # dentistry
    "दंत रोग": "dentistry", "दंत": "dentistry",
    "दांत": "dentistry", "दाँत": "dentistry",
    "डेंटिस्ट": "dentistry",
    # rheumatology
    "गठिया": "rheumatology", "अर्थराइटिस": "rheumatology",
    "रूमेटोलॉजी": "rheumatology",
    # plastic surgery
    "प्लास्टिक सर्जरी": "plastic-surgery", "कॉस्मेटिक": "plastic-surgery",
    # general medicine
    "सामान्य चिकित्सक": "general-medicine", "फिजिशियन": "general-medicine",
    "फिजीशियन": "general-medicine", "जनरल फिजिशियन": "general-medicine",
    "बुखार": "general-medicine",
    # emergency
    "आपातकालीन": "emergency", "इमरजेंसी": "emergency",
    "आपात": "emergency",
}


# City names as they appear in the hospitals table.
CITY_KEYWORDS: dict[str, str] = {
    "kanpur": "Kanpur",   "कानपुर": "Kanpur",
    "lucknow": "Lucknow", "लखनऊ": "Lucknow",
    "gorakhpur": "Gorakhpur", "गोरखपुर": "Gorakhpur",
}


# Free-text triggers — without these, the lookup doesn't fire even when a
# specialty keyword is present. Prevents over-querying for casual mentions
# like "I have a sore throat" (no doctor lookup; ENT chunk still wins via BM25).
DOCTOR_INTENT_KEYWORDS: tuple[str, ...] = (
    "doctor", "specialist", "consultant", "physician", "best",
    "find", "show", "list", "recommend", "available", "who",
    "expert", "appointment", "consult", "book", "need", "want",
    "looking", "search", "any", "near", "top",
    # Hindi
    "डॉक्टर", "विशेषज्ञ", "बेस्ट", "दिखाओ", "बताओ", "बुक",
    "चाहिए", "ढूंढ", "खोज", "मदद", "सहायता", "अपॉइंटमेंट",
    "ओपीडी", "मिलना", "सूची", "उपलब्ध", "कौन",
)

# Common doctor-profession suffixes. If the user message contains any of
# these we treat it as an implicit doctor-search even without an explicit
# verb (e.g. "urologist near me" should always trigger a lookup).
DOCTOR_SUFFIX_HINTS: tuple[str, ...] = (
    "ologist", "iatrist", "ician", "surgeon",
)


# ── Term extraction ───────────────────────────────────────────────────────


def _first_match(text_lower: str, table: dict[str, str]) -> Optional[str]:
    """Return the slug whose keyword best matches the query.

    Longer keys are tested first so a long-tail match (``"dentist"``) wins
    over a substring collision (``"ent"`` is inside ``"dentist"``). Very
    short keys (≤ 3 chars) additionally require a word-boundary so that
    e.g. ``"ent"`` doesn't fire inside ``"gentleman"``.
    """
    # Sort keys by length descending — longest, most specific match wins.
    for kw in sorted(table.keys(), key=len, reverse=True):
        if len(kw) <= 3:
            # Cheap word-boundary check without regex compilation cost.
            padded = f" {text_lower} "
            if any(f"{lhs}{kw}{rhs}" in padded for lhs in " (,.!?\n" for rhs in " (,.!?\n"):
                return table[kw]
        else:
            if kw in text_lower:
                return table[kw]
    return None


def extract_search_terms(message: str) -> Optional[dict[str, str]]:
    """Detect whether the user is searching for doctors. Returns hints or None.

    Hints shape: ``{"specialty": "cardiology", "city": "Kanpur"}`` — any
    field may be missing. Returns ``None`` when no doctor-search intent is
    detected (no specialty/city hint AND no doctor-related verb).
    """
    if not message or not message.strip():
        return None
    t = message.lower()

    specialty = _first_match(t, SPECIALTY_KEYWORDS) or _first_match(message, SPECIALTY_KEYWORDS_HI)
    city      = _first_match(t, CITY_KEYWORDS) or _first_match(message, CITY_KEYWORDS)

    has_doctor_verb = any(kw in t for kw in DOCTOR_INTENT_KEYWORDS) or any(
        kw in message for kw in DOCTOR_INTENT_KEYWORDS
    )
    has_profession_suffix = any(sfx in t for sfx in DOCTOR_SUFFIX_HINTS)

    # Require at least (a) a specialty/city hint AND (b) something that
    # signals doctor intent — either a verb ("find") or a profession
    # suffix ("urologist"). Casual mentions ("my heart races") don't fire.
    if (specialty or city) and (has_doctor_verb or has_profession_suffix):
        out: dict[str, str] = {}
        if specialty: out["specialty"] = specialty
        if city:      out["city"] = city
        return out
    return None


# ── DB query ──────────────────────────────────────────────────────────────


async def find_doctors(
    db: AsyncSession,
    specialty_slug: Optional[str] = None,
    city: Optional[str] = None,
    limit: int = 5,
) -> list[dict]:
    """Return up to ``limit`` doctors as plain dicts (joined with specialty + hospital).

    Sorted by rating desc → review count desc so the "best" doctor surfaces
    first, matching how the public ``/doctors`` directory ranks results.
    Only the fields exposed on the public doctor card are projected back.
    """
    from app.models.doctor import Doctor
    from app.models.specialty import Specialty
    from app.models.hospital import Hospital

    stmt = (
        select(Doctor, Specialty, Hospital)
        .join(Specialty, Specialty.id == Doctor.specialty_id)
        .join(Hospital,  Hospital.id  == Doctor.hospital_id)
        .where(Doctor.is_active.is_(True))
        .order_by(Doctor.rating.desc(), Doctor.total_reviews.desc())
        .limit(limit)
    )
    if specialty_slug:
        stmt = stmt.where(Specialty.slug == specialty_slug)
    if city:
        stmt = stmt.where(Hospital.city.ilike(city))

    rows = (await db.execute(stmt)).all()
    return [
        {
            "name":         doc.full_name,
            "qualification": doc.qualification,
            "specialty":    spec.name_en,
            "hospital":     hosp.name_en,
            "city":         hosp.city,
            "experience":   int(doc.experience_years),
            "rating":       float(doc.rating),
            "reviews":      int(doc.total_reviews),
            "fee":          int(doc.consultation_fee_inr or 0),
            "languages":    list(doc.languages or []),
            "registration": doc.registration_number,
            "available_days": list(doc.available_days or []),
        }
        for doc, spec, hosp in rows
    ]


# ── Sanitised formatter ───────────────────────────────────────────────────


def format_doctor_results(
    results: list[dict],
    specialty_slug: Optional[str],
    city: Optional[str],
    lang: str = "en",
) -> str:
    """Render the doctor list as a sanitised text block for the LLM context.

    Privacy invariants enforced here:
      * No UUIDs, foreign keys, e-mail, phone, password hashes.
      * Only fields already visible on the public doctor card.
      * Bounded length — at most ``limit`` rows; each row ≤ 200 chars.

    Output is plain Markdown so the LLM can quote / reformat it freely and
    the offline stub can drop it straight into a chat bubble.
    """
    if not results:
        # Friendly empty-state line; lets the LLM follow up naturally.
        scope = []
        if specialty_slug: scope.append(specialty_slug.replace("-", " "))
        if city:           scope.append(f"in {city}")
        scope_str = " ".join(scope) or "matching your query"
        if lang == "hi":
            return f"वर्तमान में {scope_str} के लिए कोई सक्रिय डॉक्टर सूची में नहीं है।"
        return f"No active doctors are currently listed for {scope_str}."

    header_bits = []
    if specialty_slug: header_bits.append(specialty_slug.replace("-", " ").title())
    if city:           header_bits.append(city)
    header = (
        " in ".join(header_bits) if header_bits else "Top doctors"
    )

    lines: list[str] = [f"### Available doctors — {header}"]
    for d in results:
        langs = "/".join(l[:2].upper() for l in d["languages"][:3]) or "EN"
        rating = f"{d['rating']:.1f}★ ({d['reviews']} reviews)" if d["reviews"] else f"{d['rating']:.1f}★"
        fee = f"₹{d['fee']:,}" if d["fee"] else "Fee on request"
        reg = f"Reg #{d['registration']}" if d["registration"] else "—"
        # One line per doctor, bounded length.
        line = (
            f"- **{d['name']}** — {d['specialty']} · {d['qualification']} · "
            f"{d['experience']} yrs · {rating} · {fee} · {langs} · {d['hospital']} ({d['city']}) · {reg}"
        )
        lines.append(line[:200])

    lines.append("\nTo book any doctor: tap 📅 *Book Appointment* below or call 92 2805 2805.")
    return "\n".join(lines)
