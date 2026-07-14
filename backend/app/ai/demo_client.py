"""Deterministic LLM fallback — no API key required.

Used when ``ANTHROPIC_API_KEY`` is unset or ``AI_MODE=demo``.  Loads
canned responses from ``demo_responses.json`` on first instantiation,
matches the user's last message against keyword lists, and streams the
result character-by-character (30 ms delay) to simulate real latency.

Structured-output intents (``"differentials"``, ``"soap"``) return
hardcoded JSON stubs so callers that parse the response always get a
valid shape even in demo mode.  Grounded intents (``"patient_brief"``,
``"hr_copilot"``, …) compose their answer from the structured facts the
caller passes in kwargs, so demo output reflects the real record.

Language detection: if ``language="auto"`` is passed, the client checks
for Devanagari characters and picks Hindi or English accordingly.
"""

from __future__ import annotations

import asyncio
import json
import pathlib
import re
from collections.abc import AsyncIterator
from typing import Any

import structlog

from app.ai.client import LLMClient

log = structlog.get_logger()

_RESPONSES_PATH = pathlib.Path(__file__).parent / "demo_responses.json"

_HINDI_CHARS = set("अआइईउऊएऐओऔकखगघचछजझटठडढणतथदधनपफबभमयरलवशषसह")

# Skill / qualification vocab for the offline resume-parse demo. Deterministic
# keyword matching keeps the demo believable without an API key — it reflects
# the actual pasted resume rather than returning a fixed stub.
_SKILL_VOCAB = [
    "ICU", "BLS", "ACLS", "PALS", "triage", "phlebotomy", "ventilator", "dialysis",
    "anaesthesia", "surgery", "paediatrics", "cardiology", "radiology", "pharmacy",
    "nursing", "wound care", "infection control", "NABH", "EMR", "Tally", "Excel",
    "Python", "phlebotomist", "OT", "emergency", "neonatal",
]
_QUAL_VOCAB = [
    "MBBS", "MD", "MS", "DNB", "DM", "MCh", "BDS", "MDS", "BSc Nursing", "GNM",
    "ANM", "B.Pharm", "D.Pharm", "M.Pharm", "PhD", "MBA", "DMLT", "BMLT",
]
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+\-]+@[A-Za-z0-9.\-]+\.[A-Za-z]{2,}")
_PHONE_RE = re.compile(r"(?:\+?91[\-\s]?)?[6-9]\d{9}")
_EXP_RE = re.compile(r"(\d+(?:\.\d+)?)\s*\+?\s*(?:years?|yrs?)", re.IGNORECASE)
_TITLE_HINTS = [
    "staff nurse", "consultant", "resident", "registrar", "technician",
    "pharmacist", "physiotherapist", "intern", "officer", "head nurse", "matron",
]


def _is_hindi(text: str) -> bool:
    return any(ch in _HINDI_CHARS for ch in text)


def _parse_resume_demo(resume_text: str) -> str:
    """Deterministically extract structured candidate fields from resume text.

    The offline counterpart of the live LLM resume parser — regex + keyword
    matching so the demo runs with no API key yet still reflects the input.
    Returns a JSON string in the same shape the live prompt requests.
    """
    text = resume_text or ""
    lower = text.lower()
    lines = [ln.strip() for ln in text.splitlines() if ln.strip()]

    email_m = _EMAIL_RE.search(text)
    phone_m = _PHONE_RE.search(text)
    exp_m = _EXP_RE.search(text)

    # Name heuristic: first non-empty line that isn't an email/phone/header.
    full_name = ""
    for ln in lines[:5]:
        if _EMAIL_RE.search(ln) or _PHONE_RE.search(ln):
            continue
        words = ln.split()
        if 1 < len(words) <= 5 and not any(c.isdigit() for c in ln):
            full_name = ln.title()
            break

    skills = [s for s in _SKILL_VOCAB if s.lower() in lower]
    quals = [q for q in _QUAL_VOCAB if q.lower() in lower]
    current_title = next((t.title() for t in _TITLE_HINTS if t in lower), "")
    summary = (
        f"Candidate with ~{exp_m.group(1)} years of experience"
        if exp_m else "Candidate profile parsed from resume"
    )
    if current_title:
        summary += f" as {current_title}"
    summary += "."

    return json.dumps({
        "full_name": full_name,
        "email": email_m.group(0) if email_m else None,
        "phone": phone_m.group(0) if phone_m else None,
        "current_title": current_title or None,
        "experience_years": float(exp_m.group(1)) if exp_m else None,
        "skills": skills,
        "qualifications": quals,
        "summary": summary,
    })


def _hr_copilot_demo(question: str, context: dict[str, Any] | None) -> str:
    """Compose a grounded HR-copilot answer from the live snapshot, offline.

    Keyword-routes the question to the relevant slice of the context the
    service assembled, so the demo answers reflect real seeded data without an
    API key. Read-only / advisory — never claims to have changed anything.
    """
    ctx = context or {}
    q = (question or "").lower()
    head = ctx.get("headcount", {})
    lic = ctx.get("licences", {})
    nabh = ctx.get("nabh_hrm", {})
    cred = ctx.get("credentialing", {})
    rec = ctx.get("recruitment", {})
    leave = ctx.get("leave", {})

    if any(k in q for k in ("licen", "registrat", "expir", "renew", "nmc", "council")):
        ex = lic.get("examples", [])
        names = ", ".join(
            f"{e['employee']} ({e['license_type'].upper()}, {e['days_left']}d)" for e in ex[:5]
        )
        msg = (
            f"{lic.get('expiring_soon', 0)} licence(s) expire within 30 days and "
            f"{lic.get('expired', 0)} are already expired."
        )
        if names:
            msg += f" Soonest: {names}."
        return msg + " Open HR → Employees → Credentials, or the licence tracker, to act on these."

    if any(k in q for k in ("nabh", "complian", "audit", "readiness", "accredit", "hrm")):
        return (
            f"NABH HRM readiness is {nabh.get('readiness_score', 0)}% across staff in scope; "
            f"{nabh.get('staff_with_gaps', 0)} staff have at least one open gap. "
            "See HR → NABH Evidence for the per-element breakdown and the gap follow-up list."
        )

    if any(k in q for k in ("credential", "privile", "verif")):
        return (
            f"{cred.get('pending_review', 0)} credentialing dossier(s) are awaiting review. "
            "Verify them in HR → Credentialing (privileges can only be granted once a dossier "
            "is verified)."
        )

    if any(k in q for k in ("recruit", "candidate", "hir", "requisition", "vacanc", "resume")):
        return (
            f"There are {rec.get('open_requisitions', 0)} open requisition(s) and "
            f"{rec.get('active_candidates', 0)} candidate(s) in the pipeline. "
            "Manage them — and AI-parse resumes — in HR → Recruitment."
        )

    if "leave" in q:
        return (
            f"{leave.get('pending_requests', 0)} leave request(s) are pending approval. "
            "Approve or reject them in HR → Leave."
        )

    if any(k in q for k in (
        "headcount", "how many", "staff", "nurse", "doctor", "employee", "strength",
    )):
        return (
            f"Current active headcount is {head.get('total_active', 0)} "
            f"({head.get('clinical', 0)} clinical, {head.get('non_clinical', 0)} non-clinical)."
        )

    # Default: a concise estate overview.
    return (
        f"Here is a quick read: {head.get('total_active', 0)} active staff "
        f"({head.get('clinical', 0)} clinical); {lic.get('expiring_soon', 0)} licence(s) expiring "
        f"within 30 days; NABH HRM readiness {nabh.get('readiness_score', 0)}% with "
        f"{nabh.get('staff_with_gaps', 0)} staff needing attention; "
        f"{cred.get('pending_review', 0)} credentialing review(s) and "
        f"{leave.get('pending_requests', 0)} leave request(s) pending. "
        "Ask me about licences, NABH readiness, credentialing, recruitment or leave."
    )


def _patient_brief_demo(facts: dict[str, Any] | None) -> str:
    """Deterministic pre-consultation brief from the patient canvas, offline.

    Summarises only what is documented for THIS patient (the router passes
    ``brief_facts`` built from the live canvas) — never generic chatbot
    text, never clinical advice. Mirrors the live prompt's contract:
    factual bullets, "Not documented" where data is missing.
    """
    f = facts or {}
    header = (
        f"{f.get('name', 'Unknown patient')} — {f.get('age', '?')}y "
        f"{f.get('gender', '')}, MRN {f.get('mrn', '—')}"
    )
    blood_group = f.get("blood_group")
    if blood_group and blood_group != "—":
        header += f", blood group {blood_group}"

    allergies = f.get("allergies") or []
    meds = f.get("medications") or []
    lines = [
        header,
        "",
        "• Allergies: " + (", ".join(allergies) if allergies else "Not documented"),
        "• Active medications: " + ("; ".join(meds) if meds else "Not documented"),
        "• Latest vitals: " + (f.get("latest_vitals") or "Not documented"),
        "• Last visit: " + (f.get("last_visit") or "No prior encounters on record"),
    ]
    if f.get("chief_complaint"):
        lines.append(f"• Today's chief complaint: {f['chief_complaint']}")
    return "\n".join(lines)


def _payroll_anomaly_demo(facts: dict[str, Any] | None) -> str:
    """Deterministic advisory summary over the anomaly counts, offline."""
    f = facts or {}
    total = f.get("total", 0)
    if not total:
        return "No payroll anomalies were detected for this run — the payslips look consistent."
    by_sev = f.get("by_severity", {})
    high = by_sev.get("high", 0)
    medium = by_sev.get("medium", 0)
    low = by_sev.get("low", 0)
    lead = (
        f"Detected {total} anomaly(ies) for {f.get('period', 'this run')}: "
        f"{high} high, {medium} medium, {low} low."
    )
    if high:
        lead += (
            " Review the high-severity items first "
            "(negative net or large month-on-month swings)."
        )
    else:
        lead += " No high-severity items; review the medium swings and deduction outliers."
    return lead


def _appraisal_summary_demo(facts: dict[str, Any] | None) -> str:
    """Deterministic manager-summary draft from the appraisal facts, offline."""
    f = facts or {}
    name = f.get("employee") or "The employee"
    avg = f.get("avg_self_rating")
    goals = f.get("goals") or []
    top = next((g.get("title") for g in goals if g.get("title")), None)
    band = "strong" if (avg or 0) >= 4 else "solid" if (avg or 0) >= 3 else "developing"
    parts = [f"{name} has delivered {band} performance across {len(goals)} goal(s) this cycle"]
    if top:
        parts.append(f", with notable contribution on \"{top}\"")
    parts.append(".")
    if avg is not None:
        parts.append(
            f" Self-assessment averages {avg}/5; confirm against observed outcomes "
            "and agree development areas for next cycle."
        )
    return "".join(parts)


def _attrition_briefing_demo(facts: dict[str, Any] | None) -> str:
    """Deterministic cohort attrition briefing from the scan facts, offline."""
    f = facts or {}
    flagged = f.get("flagged") or 0
    high = (f.get("by_band") or {}).get("high", 0)
    medium = (f.get("by_band") or {}).get("medium", 0)
    if not flagged:
        return "No staff are flagged for attrition risk in this scan."
    lead = (
        f"{flagged} staff are flagged for attrition risk ({high} high, {medium} medium). "
    )
    drivers = f.get("top_factors") or []
    if drivers:
        lead += "Most common drivers: " + ", ".join(drivers[:3]) + ". "
    lead += (
        "Prioritise 1:1 retention conversations with the high-band staff first; "
        "review compensation and growth paths where low appraisal ratings recur."
    )
    return lead


def _attrition_action_demo(facts: dict[str, Any] | None) -> str:
    """Deterministic retention-action draft for one at-risk employee, offline."""
    f = facts or {}
    name = f.get("employee") or "This employee"
    band = f.get("band") or "medium"
    factors = f.get("factors") or []
    top = factors[0] if factors else "engagement signals"
    steps = [
        f"Schedule a 1:1 retention conversation with {name} within the next week.",
    ]
    joined = " ".join(factors).lower()
    if "appraisal" in joined or "rating" in joined:
        steps.append("Agree a clear development / growth plan tied to the next review.")
    if "loan" in joined or "financial" in joined:
        steps.append("Offer a confidential review of compensation / financial-support options.")
    if "training" in joined:
        steps.append("Enrol them in a relevant skill or certification programme.")
    if "tenure" in joined:
        steps.append("Pair with a mentor and clarify the medium-term career path.")
    return (
        f"{band.capitalize()}-risk — primary driver: {top}. Suggested retention plan: "
        + " ".join(f"{i + 1}) {s}" for i, s in enumerate(steps))
    )




class DemoClient(LLMClient):
    """Deterministic fallback — no API key required.

    Reads demo_responses.json once at class level, matches by keyword, and
    streams character-by-character with 30 ms delay to simulate real streaming.
    """

    _data: dict[str, Any] | None = None

    def __init__(self) -> None:
        if DemoClient._data is None:
            DemoClient._data = json.loads(_RESPONSES_PATH.read_text(encoding="utf-8"))
            log.debug("demo_client_loaded", responses=len(DemoClient._data["responses"]))

    @property
    def _responses(self) -> list[dict[str, Any]]:
        assert DemoClient._data is not None
        return DemoClient._data["responses"]

    def _find_response(self, messages: list[dict], **kwargs: Any) -> str:
        # Extract last user message
        last_user = next(
            (m["content"] for m in reversed(messages) if m.get("role") == "user"), ""
        )
        text_lower = last_user.lower()
        lang = kwargs.get("language", "en")
        if lang == "auto":
            lang = "hi" if _is_hindi(last_user) else "en"

        # Emergency check first — always highest priority
        emergency_entry = next(
            (r for r in self._responses if r["id"] == "emergency"), None
        )
        if emergency_entry:
            kw_en = emergency_entry.get("keywords_en", [])
            kw_hi = emergency_entry.get("keywords_hi", [])
            if any(kw in text_lower for kw in kw_en + kw_hi):
                return emergency_entry.get(f"text_{lang}", emergency_entry["text_en"])

        # Keyword match against all responses
        for entry in self._responses:
            if entry["id"] == "emergency":
                continue
            kw_en = entry.get("keywords_en", [])
            kw_hi = entry.get("keywords_hi", [])
            if any(kw in text_lower for kw in kw_en + kw_hi):
                return entry.get(f"text_{lang}", entry["text_en"])

        # Fallback default
        assert DemoClient._data is not None
        return DemoClient._data.get(f"default_{lang}", DemoClient._data["default_en"])

    async def complete(self, system: str, messages: list[dict], **kwargs: Any) -> str:
        # For structured outputs (SOAP, differentials) return a sensible JSON stub
        intent = kwargs.get("intent", "chat")
        if intent == "resume_parse":
            # Deterministic extraction from the pasted resume (last user message).
            last_user = next(
                (m["content"] for m in reversed(messages) if m.get("role") == "user"), ""
            )
            return _parse_resume_demo(last_user)
        if intent == "hr_copilot":
            # Grounded answer composed from the live HR snapshot in kwargs.
            last_user = next(
                (m["content"] for m in reversed(messages) if m.get("role") == "user"), ""
            )
            return _hr_copilot_demo(last_user, kwargs.get("context"))
        if intent == "patient_brief":
            return _patient_brief_demo(kwargs.get("brief_facts"))
        if intent == "payroll_anomaly":
            return _payroll_anomaly_demo(kwargs.get("anomaly_facts"))
        if intent == "appraisal_summary":
            return _appraisal_summary_demo(kwargs.get("summary_facts"))
        if intent == "attrition_briefing":
            return _attrition_briefing_demo(kwargs.get("attrition_facts"))
        if intent == "attrition_action":
            return _attrition_action_demo(kwargs.get("risk_facts"))
        if intent == "differentials":
            return json.dumps(
                {
                    "differentials": [
                        {
                            "condition": "Viral Upper Respiratory Tract Infection",
                            "probability": 0.55,
                            "reasoning": "Most common cause given symptom pattern",
                            "investigations": ["CBC", "CRP", "Throat swab"],
                        },
                        {
                            "condition": "Bacterial Pharyngitis",
                            "probability": 0.30,
                            "reasoning": "Cannot exclude without culture",
                            "investigations": ["Throat culture", "Rapid strep test"],
                        },
                        {
                            "condition": "Influenza",
                            "probability": 0.15,
                            "reasoning": "Seasonal consideration",
                            "investigations": ["Rapid influenza antigen test"],
                        },
                    ]
                }
            )
        if intent == "soap":
            return json.dumps(
                {
                    "subjective": "Patient presents with chief complaint as noted. Symptoms duration and severity as described.",
                    "objective": "Vitals within normal limits. [needs clarification: physical examination findings]",
                    "assessment": "Provisional diagnosis pending further evaluation. [needs clarification: confirm with investigations]",
                    "plan": "1. Investigations as ordered. 2. Symptomatic management. 3. Follow-up in 1 week or earlier if symptoms worsen.",
                }
            )
        return self._find_response(messages, **kwargs)

    async def stream(
        self, system: str, messages: list[dict], **kwargs: Any
    ) -> AsyncIterator[str]:
        response = await self.complete(system, messages, **kwargs)
        for char in response:
            yield char
            await asyncio.sleep(0.03)  # 30 ms delay — simulates real streaming
