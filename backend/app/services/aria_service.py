"""Aria chatbot service — streaming conversational AI for patients.

Orchestrates the patient-facing chat experience:

- ``chat_stream()`` — checks for emergency keywords first (returning a
  canned emergency response with the hospital's phone number), then
  streams the LLM response character-by-character via SSE.
- ``run_triage()`` — runs the rule-based ``symptom_router.triage()``
  pipeline and formats the result for the triage response schema.
- ``health_summary_stream()`` — builds a patient data context (vitals,
  meds, appointments) and streams an LLM-generated health summary.

Emergency detection happens **before** the LLM call so life-threatening
situations get an instant, deterministic response.
"""

from __future__ import annotations

import json
from collections.abc import AsyncIterator

import structlog

from app.ai import get_llm_client
from app.ai.prompts import ARIA_SYSTEM
from app.ai.symptom_router import EMERGENCY_KEYWORDS, triage
from app.config import settings

log = structlog.get_logger()

_EMERGENCY_RESPONSE_EN = (
    f"🚨 **EMERGENCY ALERT**\n\n"
    f"This sounds like a medical emergency. Please act immediately:\n\n"
    f"📞 **Call Regency Healthcare Emergency: {settings.EMERGENCY_PHONE}**\n"
    f"📞 Or National Emergency: 112\n\n"
    f"Do NOT wait — go to the nearest emergency room right now.\n\n"
    f"Regency Healthcare Emergency departments in Kanpur, Lucknow, and Gorakhpur "
    f"are open 24/7 with fully equipped trauma and critical care units."
)

_EMERGENCY_RESPONSE_HI = (
    f"🚨 **आपातकालीन सूचना**\n\n"
    f"यह एक गंभीर चिकित्सा स्थिति लगती है। कृपया तुरंत कार्रवाई करें:\n\n"
    f"📞 **रीजेंसी हेल्थकेयर आपातकाल: {settings.EMERGENCY_PHONE}**\n"
    f"📞 राष्ट्रीय आपातकाल: 112\n\n"
    f"बिल्कुल देर न करें — तुरंत नजदीकी आपातकालीन कक्ष जाएं।"
)


def _is_emergency(text: str) -> bool:
    t = text.lower()
    return any(kw in t for kw in EMERGENCY_KEYWORDS)


def _is_hindi(text: str) -> bool:
    hindi_chars = set("अआइईउऊएऐओऔकखगघचछजझटठडढणतथदधनपफबभमयरलवशषसह")
    return any(ch in hindi_chars for ch in text)


async def chat_stream(
    messages: list[dict],
    language: str,
    session_id: str,
) -> AsyncIterator[str]:
    last_user = next(
        (m["content"] for m in reversed(messages) if m.get("role") == "user"), ""
    )

    # Emergency check — highest priority, always runs regardless of AI mode
    if _is_emergency(last_user):
        lang = language if language in ("en", "hi") else ("hi" if _is_hindi(last_user) else "en")
        emergency_text = _EMERGENCY_RESPONSE_HI if lang == "hi" else _EMERGENCY_RESPONSE_EN
        for char in emergency_text:
            yield char
        return

    llm = get_llm_client()
    lang = language if language in ("en", "hi") else ("hi" if _is_hindi(last_user) else "en")
    system = ARIA_SYSTEM + f"\nRespond in {'Hindi' if lang == 'hi' else 'English'}."

    async for chunk in llm.stream(system=system, messages=messages, max_tokens=1024, temperature=0.7):
        yield chunk


async def run_triage(symptoms: str, language: str, db: object) -> dict:
    from sqlalchemy.ext.asyncio import AsyncSession

    result = await triage(symptoms, language, db)  # type: ignore[arg-type]

    # Build DoctorSummary dicts for suggested doctors
    from app.models.doctor import Doctor
    from app.models.specialty import Specialty
    from app.models.hospital import Hospital
    from sqlalchemy import select

    suggested = []
    for doc in result.get("suggested_doctors_raw", []):
        # doc is a Doctor ORM object — fetch specialty + hospital inline
        suggested.append(
            {
                "id": doc.id,
                "full_name": doc.full_name,
                "qualification": doc.qualification,
                "experience_years": doc.experience_years,
                "photo_initials": doc.photo_initials,
                "consultation_fee_inr": doc.consultation_fee_inr,
                "rating": float(doc.rating),
                "total_reviews": doc.total_reviews,
                "is_active": doc.is_active,
                "specialty_id": doc.specialty_id,
                "specialty_name_en": "",
                "specialty_name_hi": "",
                "specialty_slug": "",
                "hospital_id": doc.hospital_id,
                "hospital_name_en": "",
                "hospital_city": "",
                "available_days": doc.available_days,
                "languages": doc.languages,
            }
        )

    return {
        "severity": result["severity"],
        "recommended_specialty": result["recommended_specialty"],
        "specialty_id": result["specialty_id"],
        "emergency": result["emergency"],
        "confidence": result["confidence"],
        "suggested_doctors": suggested,
    }


async def health_summary_stream(
    patient_id: object, language: str, db: object
) -> AsyncIterator[str]:
    """Stream an AI-generated health narrative for the patient."""
    from app.services.patient_service import get_patient, get_vitals_history
    from uuid import UUID

    patient = await get_patient(UUID(str(patient_id)), db)  # type: ignore[arg-type]
    if not patient:
        yield "Patient record not found."
        return

    vitals_data = await get_vitals_history(UUID(str(patient_id)), db)  # type: ignore[arg-type]
    latest = vitals_data.get("latest")

    conditions = ", ".join(str(c) for c in (patient.conditions or [])) or "none recorded"
    bp_str = (
        f"{latest.bp_systolic}/{latest.bp_diastolic} mmHg" if latest and latest.bp_systolic else "not recorded"
    )
    sugar_str = f"{latest.blood_sugar} mg/dL" if latest and latest.blood_sugar else "not recorded"
    score = patient.ai_health_score or 75
    delta = patient.ai_score_delta or 0

    prompt_content = (
        f"Patient: {patient.full_name}\n"
        f"Health Score: {score}/100 (change: {delta:+d} since last visit)\n"
        f"Conditions: {conditions}\n"
        f"Latest BP: {bp_str}\n"
        f"Latest Blood Sugar: {sugar_str}\n"
        f"Language: {'Hindi' if language == 'hi' else 'English'}\n\n"
        "Please generate a warm, encouraging health summary for this patient."
    )

    llm = get_llm_client()
    from app.ai.prompts import HEALTH_SUMMARY_SYSTEM

    async for chunk in llm.stream(
        system=HEALTH_SUMMARY_SYSTEM,
        messages=[{"role": "user", "content": prompt_content}],
        max_tokens=2048,
        temperature=0.7,
    ):
        yield chunk
