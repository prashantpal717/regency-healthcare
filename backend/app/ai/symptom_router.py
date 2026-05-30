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
RULE_MAP: list[tuple[tuple[str, ...], str, float]] = [
    (
        ("chest", "heart", "cardiac", "palpitation", "angina", "सीने"),
        "cardiology",
        0.90,
    ),
    (
        ("brain", "neuro", "seizure", "stroke", "headache", "migraine", "सिरदर्द", "दौरा"),
        "neurology",
        0.88,
    ),
    (
        ("back", "spine", "knee", "joint", "bone", "fracture", "ortho", "घुटने", "कमर"),
        "orthopedics",
        0.82,
    ),
    (
        ("kidney", "renal", "urine", "dialysis", "creatinine", "किडनी", "गुर्दा"),
        "nephrology",
        0.85,
    ),
    (
        ("stomach", "liver", "digestion", "gastro", "abdomen", "acidity", "bowel", "पेट"),
        "gastroenterology",
        0.78,
    ),
    (
        ("skin", "rash", "derma", "eczema", "psoriasis", "त्वचा"),
        "dermatology",
        0.80,
    ),
    (
        ("child", "pediatric", "infant", "baby", "toddler", "बच्चे"),
        "pediatrics",
        0.88,
    ),
    (
        ("pregnancy", "gynec", "period", "menstrual", "obstetric", "गर्भ"),
        "gynecology-obstetrics",
        0.85,
    ),
    (
        ("cancer", "tumor", "oncology", "chemo", "biopsy"),
        "oncology",
        0.88,
    ),
    (
        ("diabetes", "sugar", "insulin", "glucose", "मधुमेह"),
        "endocrinology",
        0.82,
    ),
    (
        ("anxiety", "depression", "mental", "psychiatry", "stress", "मानसिक"),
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
