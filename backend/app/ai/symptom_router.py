"""Rule-based symptom triage engine.

Routes patient symptom text to the most likely medical specialty using
keyword matching (no LLM call required — instant, deterministic, free).

Components
----------
``RULE_MAP``
    Ordered list of (keywords, specialty_slug, confidence) tuples.
    Keywords are checked in order; first match wins.  Both English and
    Hindi keywords are supported.

``EMERGENCY_KEYWORDS``
    High-severity terms (chest pain, seizure, बेहोश, …).  If any match,
    ``triage()`` sets ``severity="emergency"`` regardless of specialty.

``triage()``
    Full pipeline: keyword routing → DB specialty lookup → fetch up to 3
    suggested doctors. Returns a dict consumed by the Aria chatbot's
    ``/api/aria/triage`` endpoint and the doctor portal's symptom-search
    flow.
"""

from __future__ import annotations

from typing import Any

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.doctor import Doctor
from app.models.specialty import Specialty

log = structlog.get_logger()

# (keyword_patterns, specialty_slug, confidence)
#
# Keywords are matched as case-insensitive substrings, first rule wins. Each
# rule carries English synonyms, native Hindi terms, AND common Devanagari
# transliterations of the English word — the Aria voice flow runs STT in
# ``hi-IN`` when the caller picks Hindi, so an English word like "cancer" comes
# back as "कैंसर". Without the transliterations every Hindi-mode symptom fell
# through to ``general-medicine`` (the bug this map fixes). Slugs must match the
# ``specialties`` table exactly (verified against the seeded catalogue).
RULE_MAP: list[tuple[tuple[str, ...], str, float]] = [
    (
        ("chest", "heart", "cardiac", "palpitation", "angina", "heart rate",
         "heartbeat", "blood pressure", "hypertension", "bp high",
         "सीने", "दिल", "धड़कन", "हृदय", "हार्ट", "बीपी", "रक्तचाप", "ब्लड प्रेशर"),
        "cardiology",
        0.90,
    ),
    (
        ("lung", "breath", "breathing", "breathless", "asthma", "cough",
         "wheeze", "tuberculosis", " tb ", "pneumonia", "respiratory",
         "फेफड़", "सांस", "साँस", "खांसी", "खाँसी", "दमा", "टीबी", "अस्थमा"),
        "pulmonology",
        0.85,
    ),
    (
        ("brain", "neuro", "seizure", "stroke", "headache", "migraine",
         "dizziness", "paralysis", "fits", "epilepsy", "numbness",
         "सिरदर्द", "सिर दर्द", "दौरा", "चक्कर", "लकवा", "माइग्रेन", "मिर्गी", "बेहोशी"),
        "neurology",
        0.88,
    ),
    (
        ("back", "spine", "knee", "joint", "bone", "fracture", "ortho",
         "sprain", "slip disc", "shoulder pain",
         "घुटने", "घुटना", "कमर", "हड्डी", "जोड़", "फ्रैक्चर", "पीठ", "मोच"),
        "orthopedics",
        0.82,
    ),
    (
        ("arthritis", "rheumat", "gout", "lupus", "joint swelling",
         "गठिया", "जोड़ों में सूजन", "जोड़ों में दर्द"),
        "rheumatology",
        0.80,
    ),
    (
        ("teeth", "tooth", "dental", "dentist", "gums", "cavity", "toothache",
         "दांत", "दाँत", "मसूड़", "कैविटी", "दंत"),
        "dentistry",
        0.85,
    ),
    (
        ("ear pain", "earache", "hearing", "sore throat", "throat", "tonsil",
         "sinus", "runny nose", "nasal", "blocked nose",
         "कान", "गला", "गले", "नाक", "टॉन्सिल", "साइनस", "सुनाई", "ईएनटी"),
        "ent",
        0.82,
    ),
    (
        ("eye", "vision", "eyesight", "cataract", "blurred", "blurry",
         "आँख", "आंख", "आँखों", "आंखों", "नज़र", "नजर", "दृष्टि", "मोतियाबिंद"),
        "ophthalmology",
        0.82,
    ),
    (
        ("skin", "rash", "derma", "eczema", "psoriasis", "acne", "itching", "pimple",
         "त्वचा", "चर्म", "खुजली", "दाने", "फुंसी", "मुहांसे", "एलर्जी"),
        "dermatology",
        0.80,
    ),
    (
        ("kidney", "renal", "dialysis", "creatinine",
         "किडनी", "गुर्दा", "गुर्दे", "डायलिसिस"),
        "nephrology",
        0.85,
    ),
    (
        ("urine", "urinary", "urination", "prostate", "bladder", " uti",
         "पेशाब", "मूत्र", "प्रोस्टेट", "मूत्राशय"),
        "urology",
        0.80,
    ),
    (
        ("stomach", "liver", "digestion", "gastro", "abdomen", "acidity",
         "bowel", "constipation", "diarrhea", "diarrhoea", "vomit", "nausea",
         "पेट", "जिगर", "लिवर", "अपच", "एसिडिटी", "कब्ज", "दस्त", "उल्टी", "गैस"),
        "gastroenterology",
        0.78,
    ),
    (
        ("diabetes", "diabetic", "sugar", "insulin", "glucose", "thyroid",
         "मधुमेह", "शुगर", "इंसुलिन", "थायराइड", "थायरॉइड", "डायबिटीज"),
        "endocrinology",
        0.82,
    ),
    (
        ("cancer", "tumor", "tumour", "oncology", "chemo", "biopsy", "lump",
         "malignant", "कैंसर", "ट्यूमर", "गाँठ", "गांठ", "रसौली", "कीमो"),
        "oncology",
        0.85,
    ),
    (
        ("pregnancy", "pregnant", "gynec", "period", "menstrual", "obstetric",
         "menopause", "गर्भ", "गर्भावस्था", "माहवारी", "मासिक", "पीरियड", "प्रसव"),
        "gynecology",
        0.85,
    ),
    (
        ("child", "pediatric", "paediatric", "infant", "baby", "toddler",
         "बच्चे", "बच्चा", "शिशु", "नवजात"),
        "pediatrics",
        0.88,
    ),
    (
        ("anxiety", "depression", "mental", "psychiatry", "stress", "insomnia",
         "मानसिक", "तनाव", "अवसाद", "चिंता", "नींद", "डिप्रेशन"),
        "psychiatry",
        0.78,
    ),
]

EMERGENCY_KEYWORDS: list[str] = [
    "chest pain",
    "can't breathe",
    "cannot breathe",
    "breathlessness",
    "stroke",
    "unconscious",
    "severe bleeding",
    "heart attack",
    "seizure",
    "not breathing",
    "emergency",
    "ambulance",
    "सीने में दर्द",
    "सांस नहीं",
    "बेहोश",
    "दौरा",
]


def detect_emergency(text: str) -> bool:
    t = text.lower()
    return any(kw in t for kw in EMERGENCY_KEYWORDS)


def route_by_rules(text: str) -> tuple[str, float]:
    """Returns (specialty_slug, confidence). Falls back to general-medicine."""
    t = text.lower()
    for keywords, slug, confidence in RULE_MAP:
        if any(kw in t for kw in keywords):
            return slug, confidence
    return "general-medicine", 0.50


async def triage(
    symptoms: str,
    language: str,
    db: AsyncSession,
) -> dict[str, Any]:
    """Full triage pipeline: rule routing → DB specialty lookup → suggested doctors."""
    is_emergency = detect_emergency(symptoms)
    specialty_slug, confidence = route_by_rules(symptoms)

    severity: str
    if is_emergency:
        severity = "emergency"
    elif confidence >= 0.85:
        severity = "urgent"
    else:
        severity = "routine"

    # Look up specialty from DB
    specialty_row = (
        await db.execute(select(Specialty).where(Specialty.slug == specialty_slug))
    ).scalar_one_or_none()

    # Fetch up to 3 suggested active doctors in that specialty
    suggested_doctors: list[Doctor] = []
    if specialty_row is not None:
        result = await db.execute(
            select(Doctor)
            .where(Doctor.specialty_id == specialty_row.id, Doctor.is_active.is_(True))
            .limit(3)
        )
        suggested_doctors = list(result.scalars().all())

    recommended_name = (
        specialty_row.name_en
        if specialty_row
        else specialty_slug.replace("-", " ").title()
    )

    return {
        "severity": severity,
        "recommended_specialty": recommended_name,
        "specialty_id": specialty_row.id if specialty_row else None,
        "emergency": is_emergency,
        "confidence": confidence,
        "suggested_doctors_raw": suggested_doctors,
    }
