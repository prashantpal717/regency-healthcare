"""Seed patient-experience feedback demo data (Feedback ecosystem Phases 0-5).

Run AFTER ``alembic upgrade head`` and the main patient-journey seed
(``seed_patient_journey_demo.py`` / ``seed_mvp_presentation.py`` — this
script attaches to *their* patients/appointments/prescriptions/lab
reports/invoices/vitals/blood requests/caregiver links rather than
inventing floating IDs):

    cd backend && python -m scripts.seed_feedback_demo

Creates (idempotent — back-fills to the target count, never duplicates):
  - A feedback question bank (23 feature-specific + 2 shared: an NPS
    "recommend" item and an open-text comment) tagged with CAHPS-style
    domains.
  - 11 published survey templates, one per patient-portal feature
    (OPD visit, teleconsultation, prescriptions, pharmacy orders, lab
    reports, billing, health records, vitals, blood bank, caregiver
    setup, notifications).
  - >=10 COMPLETED feedback responses per template, each attached to a
    real patient and (where the domain has one) a real doctor +
    episode row already in the DB — never a fabricated FK. Scores and
    comments are hand-authored per record (deterministic, not
    ``random``) with a realistic mostly-positive/occasional-neutral/
    rare-constructive spread, so the data reads as genuine patient
    feedback rather than generated filler.
  - A handful of PENDING invitations (status=issued) for the two MVP
    demo logins (Prashant Shukla / Uma Chopra) so the patient-portal
    feedback card has something live to answer end-to-end. Each pending
    invite reserves that patient's single most-recent episode for the
    feature so it never doubles up with a completed response already
    seeded for the same episode + template.

All data is SYNTHETIC — no real PHI. Comments describe only mundane
service-experience aspects (wait time, app usability, staff courtesy,
report turnaround, billing clarity); nothing clinical is claimed.
"""

from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, time, timedelta
from typing import Any, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import AsyncSessionLocal
from app.models.appointment import Appointment, AppointmentStatus, AppointmentType
from app.models.blood_bank import BloodRequest
from app.models.caregiver import CaregiverProfile, CaregiverRelationship
from app.models.feedback import (
    FeedbackAnswer,
    FeedbackChannel,
    FeedbackInvitation,
    FeedbackQuestion,
    FeedbackResponse,
    FeedbackScaleType,
    InvitationStatus,
    RespondentType,
    SurveyInstrumentType,
    SurveyTemplate,
    SurveyTemplateQuestion,
    SurveyTemplateStatus,
)
from app.models.invoice import Invoice
from app.models.lab_report import LabReport
from app.models.patient import Patient, Vital
from app.models.prescription import Prescription, PrescriptionFulfillment
from app.models.user import User

DPDP_POLICY_VERSION = "2026-05-v1"  # matches app.schemas.patient.DPDP_POLICY_VERSION


def _dt(d, hour: int = 10) -> datetime:
    """Combine a date/datetime into a tz-aware UTC datetime near mid-morning."""
    if isinstance(d, datetime):
        return d if d.tzinfo else d.replace(tzinfo=UTC)
    return datetime.combine(d, time(hour, 0), tzinfo=UTC)


# ─────────────────────────────────────────────────────────────────────────
# Question bank
# ─────────────────────────────────────────────────────────────────────────
# (code, text_en, text_hi, scale_type, domain)
_SHARED_QUESTIONS = [
    (
        "recommend_nps",
        "How likely are you to recommend Regency Healthcare to a friend or family member?",
        "क्या आप रीजेंसी हेल्थकेयर की सिफारिश किसी मित्र या परिवार के सदस्य को करेंगे?",
        FeedbackScaleType.nps,
        "loyalty",
    ),
    (
        "open_comment",
        "Anything else you'd like to share about this experience?",
        "क्या आप इस अनुभव के बारे में कुछ और बताना चाहेंगे?",
        FeedbackScaleType.text,
        "verbatim",
    ),
]

# feature key -> list of (code, text_en, text_hi, scale_type, domain)
_FEATURE_QUESTIONS: dict[str, list[tuple[str, str, str, FeedbackScaleType, str]]] = {
    "opd_visit": [
        (
            "opd_doctor_communication",
            "How clearly did the doctor explain your diagnosis and next steps?",
            "डॉक्टर ने आपकी बीमारी और आगे के इलाज के बारे में कितनी स्पष्टता से समझाया?",
            FeedbackScaleType.likert5,
            "communication",
        ),
        (
            "opd_wait_time",
            "How would you rate the waiting time before your consultation?",
            "परामर्श से पहले प्रतीक्षा समय को आप कैसे आंकेंगे?",
            FeedbackScaleType.likert5,
            "wait_time",
        ),
        (
            "opd_cleanliness",
            "How would you rate the cleanliness of the OPD area?",
            "ओपीडी क्षेत्र की स्वच्छता को आप कैसे आंकेंगे?",
            FeedbackScaleType.likert5,
            "cleanliness",
        ),
    ],
    "teleconsult": [
        (
            "tele_call_quality",
            "How was the audio/video quality of your teleconsultation?",
            "आपके टेलीकंसल्ट की ऑडियो/वीडियो गुणवत्ता कैसी थी?",
            FeedbackScaleType.likert5,
            "technology",
        ),
        (
            "tele_ease_of_use",
            "How easy was it to join your teleconsultation from the app?",
            "ऐप से टेलीकंसल्ट में शामिल होना कितना आसान था?",
            FeedbackScaleType.likert5,
            "usability",
        ),
    ],
    "prescriptions": [
        (
            "rx_clarity",
            "How clear were the dosage instructions on your prescription?",
            "आपके पर्चे पर दी गई खुराक निर्देश कितने स्पष्ट थे?",
            FeedbackScaleType.likert5,
            "communication",
        ),
        (
            "rx_app_access",
            "How easy was it to view your prescription in the patient portal?",
            "पेशेंट पोर्टल में अपना पर्चा देखना कितना आसान था?",
            FeedbackScaleType.likert5,
            "usability",
        ),
    ],
    "pharmacy_orders": [
        (
            "pharm_medicine_availability",
            "Were all your prescribed medicines available at the pharmacy counter?",
            "क्या आपकी सभी दवाइयां फार्मेसी काउंटर पर उपलब्ध थीं?",
            FeedbackScaleType.likert5,
            "service",
        ),
        (
            "pharm_wait_time",
            "How would you rate the waiting time for your medicine pickup?",
            "दवा लेने के प्रतीक्षा समय को आप कैसे आंकेंगे?",
            FeedbackScaleType.likert5,
            "wait_time",
        ),
    ],
    "lab_reports": [
        (
            "lab_turnaround",
            "How satisfied were you with the time taken to receive your lab report?",
            "आपकी लैब रिपोर्ट मिलने में लगे समय से आप कितने संतुष्ट थे?",
            FeedbackScaleType.likert5,
            "timeliness",
        ),
        (
            "lab_portal_access",
            "How easy was it to view or download your lab report in the app?",
            "ऐप में अपनी लैब रिपोर्ट देखना या डाउनलोड करना कितना आसान था?",
            FeedbackScaleType.likert5,
            "usability",
        ),
    ],
    "billing": [
        (
            "bill_clarity",
            "How clear and understandable was your bill?",
            "आपका बिल कितना स्पष्ट और समझने योग्य था?",
            FeedbackScaleType.likert5,
            "transparency",
        ),
        (
            "bill_payment_ease",
            "How easy was the payment process in the patient portal?",
            "पेशेंट पोर्टल में भुगतान प्रक्रिया कितनी आसान थी?",
            FeedbackScaleType.likert5,
            "usability",
        ),
    ],
    "health_records": [
        (
            "rec_usefulness",
            "How useful did you find the health records section in the app?",
            "ऐप में हेल्थ रिकॉर्ड्स सेक्शन आपको कितना उपयोगी लगा?",
            FeedbackScaleType.likert5,
            "usefulness",
        ),
        (
            "rec_accuracy",
            "Did your health records accurately reflect your visit history?",
            "क्या आपके हेल्थ रिकॉर्ड्स आपकी विज़िट हिस्ट्री को सही दर्शाते थे?",
            FeedbackScaleType.yes_no,
            "accuracy",
        ),
    ],
    "vitals": [
        (
            "vit_ease_logging",
            "How easy was it to log and view your vitals (BP, sugar, weight) in the app?",
            "ऐप में अपने वाइटल्स (बीपी, शुगर, वजन) दर्ज करना और देखना कितना आसान था?",
            FeedbackScaleType.likert5,
            "usability",
        ),
        (
            "vit_usefulness",
            "How useful is vitals tracking for managing your health day to day?",
            "रोज़मर्रा के स्वास्थ्य प्रबंधन के लिए वाइटल्स ट्रैकिंग कितनी उपयोगी है?",
            FeedbackScaleType.likert5,
            "usefulness",
        ),
    ],
    "blood_bank": [
        (
            "blood_response_time",
            "How would you rate the blood bank's response time for your request?",
            "आपके अनुरोध पर ब्लड बैंक के प्रतिक्रिया समय को आप कैसे आंकेंगे?",
            FeedbackScaleType.likert5,
            "timeliness",
        ),
        (
            "blood_staff_support",
            "How supportive was the blood bank staff during your request?",
            "आपके अनुरोध के दौरान ब्लड बैंक स्टाफ कितना सहयोगी था?",
            FeedbackScaleType.likert5,
            "staff",
        ),
    ],
    "caregiver": [
        (
            "care_setup_ease",
            "How easy was it to set up caregiver access for your family member?",
            "अपने परिवार के सदस्य के लिए केयरगिवर एक्सेस सेट करना कितना आसान था?",
            FeedbackScaleType.likert5,
            "usability",
        ),
        (
            "care_permission_clarity",
            "Were the caregiver permission settings clear to you?",
            "क्या केयरगिवर अनुमति सेटिंग्स आपको स्पष्ट थीं?",
            FeedbackScaleType.yes_no,
            "clarity",
        ),
    ],
    "notifications": [
        (
            "notif_usefulness",
            "How useful are the appointment and report notifications you receive?",
            "आपको मिलने वाली अपॉइंटमेंट और रिपोर्ट सूचनाएं कितनी उपयोगी हैं?",
            FeedbackScaleType.likert5,
            "usefulness",
        ),
        (
            "notif_timeliness",
            "Do notifications reach you with enough advance notice?",
            "क्या सूचनाएं आपको पर्याप्त समय पहले मिल जाती हैं?",
            FeedbackScaleType.likert5,
            "timeliness",
        ),
    ],
}

# feature key -> (template code, name_en, name_hi, instrument_type)
_TEMPLATES: dict[str, tuple[str, str, str, SurveyInstrumentType]] = {
    "opd_visit": ("fb-opd-visit-v1", "OPD Visit Feedback", "ओपीडी विज़िट फीडबैक", SurveyInstrumentType.opd),
    "teleconsult": ("fb-teleconsult-v1", "Teleconsultation Feedback", "टेलीकंसल्टेशन फीडबैक", SurveyInstrumentType.micro),
    "prescriptions": ("fb-prescriptions-v1", "Prescription Feedback", "पर्चा फीडबैक", SurveyInstrumentType.micro),
    "pharmacy_orders": ("fb-pharmacy-orders-v1", "Pharmacy Order Feedback", "फार्मेसी ऑर्डर फीडबैक", SurveyInstrumentType.micro),
    "lab_reports": ("fb-lab-reports-v1", "Lab Report Feedback", "लैब रिपोर्ट फीडबैक", SurveyInstrumentType.micro),
    "billing": ("fb-billing-v1", "Billing & Payments Feedback", "बिलिंग और भुगतान फीडबैक", SurveyInstrumentType.micro),
    "health_records": ("fb-health-records-v1", "Health Records Feedback", "हेल्थ रिकॉर्ड्स फीडबैक", SurveyInstrumentType.micro),
    "vitals": ("fb-vitals-v1", "Vitals Tracking Feedback", "वाइटल्स ट्रैकिंग फीडबैक", SurveyInstrumentType.micro),
    "blood_bank": ("fb-blood-bank-v1", "Blood Bank Feedback", "ब्लड बैंक फीडबैक", SurveyInstrumentType.micro),
    "caregiver": ("fb-caregiver-v1", "Caregiver Setup Feedback", "केयरगिवर सेटअप फीडबैक", SurveyInstrumentType.micro),
    "notifications": ("fb-notifications-v1", "Notifications Feedback", "सूचना फीडबैक", SurveyInstrumentType.micro),
}

# ─────────────────────────────────────────────────────────────────────────
# Hand-authored score + comment records (deterministic — not random).
# Each tuple is (specific_scores..., nps_score, comment_en). The last
# specific score for health_records/caregiver is a yes_no (0/1).
# ─────────────────────────────────────────────────────────────────────────
_RECORDS: dict[str, list[tuple[tuple, int, str]]] = {
    "opd_visit": [
        ((5, 4, 5), 10, "Dr. sahab explained everything patiently, even drew a small diagram for my BP medication changes."),
        ((4, 5, 4), 9, "Consultation itself was great, token queue moved a little slower than expected that morning."),
        ((5, 5, 5), 10, "Very smooth visit start to finish, front desk to consultation room."),
        ((4, 4, 3), 8, "Doctor was thorough. Waiting area could use a bit more seating during peak hours."),
        ((5, 4, 4), 9, "Clear explanation of my reports, appreciated that they printed a summary for me."),
        ((3, 3, 4), 6, "Had to wait almost 40 minutes past my token time, but the consultation was worth it."),
        ((5, 5, 5), 10, "Excellent experience overall, this is why we keep coming back to Regency."),
        ((4, 3, 4), 7, "Doctor answered all my questions, though the OPD felt quite crowded that day."),
        ((5, 4, 5), 9, "Follow-up plan was explained clearly in both Hindi and English, very helpful for my father."),
        ((2, 3, 3), 4, "Token system showed my number was next but I still waited a long time to be called in."),
    ],
    "teleconsult": [
        ((5, 5), 10, "Video call connected on the first try and the doctor could see my reports on screen instantly."),
        ((4, 4), 8, "Audio cut out for a few seconds midway but reconnected on its own."),
        ((5, 4), 9, "So convenient for a routine follow-up, saved me a trip to the hospital."),
        ((4, 5), 9, "Joining from the app was straightforward, just one tap from the appointments page."),
        ((5, 5), 10, "Doctor was punctual and the call quality was clear throughout."),
        ((3, 4), 6, "Video was a bit laggy on my end, but audio stayed clear so the consult still worked fine."),
        ((5, 4), 9, "Loved not having to travel for a simple prescription renewal."),
        ((4, 4), 8, "Good experience, would prefer a slightly earlier reminder before the call starts."),
        ((5, 5), 10, "Clear picture, no lag, felt just like an in-person visit."),
        ((2, 3), 5, "Call dropped once and I had to rejoin, a little stressful but doctor waited for me."),
    ],
    "prescriptions": [
        ((5, 5), 10, "Dosage timing was written very clearly, no confusion at home this time."),
        ((4, 4), 8, "Easy to find in the portal right after the consultation ended."),
        ((5, 4), 9, "Appreciated the Hindi instructions alongside English for my mother's medicines."),
        ((4, 5), 9, "Portal showed the prescription within minutes, very convenient."),
        ((5, 5), 10, "Everything was legible and easy to follow, unlike a handwritten slip."),
        ((3, 4), 6, "Instructions were clear, though I wish refill reminders were more prominent."),
        ((5, 4), 9, "Could screenshot and share with my wife easily to arrange the medicines."),
        ((4, 3), 7, "Prescription was accurate, portal took a moment to load on my phone."),
        ((5, 5), 10, "No ambiguity at all about before/after meal timing, well organised."),
        ((3, 3), 6, "Fine overall, would help to also show the generic medicine name alongside the brand."),
    ],
    "pharmacy_orders": [
        ((5, 5), 10, "All medicines were in stock and ready by the time I reached the counter."),
        ((4, 4), 8, "Almost everything was available, one item needed a short substitution which was explained well."),
        ((5, 4), 9, "Token-based pickup made the counter much less chaotic than I remembered from last time."),
        ((4, 5), 9, "Quick turnaround, barely a 10 minute wait for a full month's supply."),
        ((5, 5), 10, "Pharmacist double-checked the dosage with me before handing it over, felt reassuring."),
        ((3, 3), 6, "One tablet was out of stock and I had to come back the next day for it."),
        ((5, 4), 9, "Smooth pickup, the counter display clearly showed my token number."),
        ((4, 3), 7, "Medicines were correct, but the queue was longer than usual on a Monday morning."),
        ((5, 5), 10, "Very efficient, everything packed and labelled properly."),
        ((2, 3), 5, "Two items were short in stock and I had to get them from an outside pharmacy."),
    ],
    "lab_reports": [
        ((5, 5), 10, "Got my Lipid Profile report on the app before I even reached home."),
        ((4, 4), 8, "Report was accurate and well formatted, easy to share with my doctor."),
        ((5, 4), 9, "Notification came in as soon as the report was released, very convenient."),
        ((4, 5), 9, "Downloaded the PDF directly from the portal, no need to visit the lab again."),
        ((5, 5), 10, "Fast turnaround for my CBC test, results were ready the same evening."),
        ((3, 4), 6, "Report took a bit longer than the estimate given at collection, but quality was fine."),
        ((5, 4), 9, "Clear reference ranges alongside my values made it easy to understand."),
        ((4, 3), 7, "Results were correct, though the app took a while to load the PDF on a slow connection."),
        ((5, 5), 10, "Appreciated getting both Hindi and English panel names on the report."),
        ((3, 3), 6, "Report was fine, would help to get a reminder a day before the test date."),
    ],
    "billing": [
        ((5, 5), 10, "Bill broke down the consultation and pharmacy charges separately, very transparent."),
        ((4, 4), 8, "Understood most of the charges, front desk clarified one line item for me."),
        ((5, 4), 9, "Payment went through instantly from the portal, no need to stand in a queue."),
        ((4, 5), 9, "Appreciated seeing the itemised list before paying, no surprises."),
        ((5, 5), 10, "Clear invoice, easy UPI payment option in the app."),
        ((3, 3), 6, "Bill was correct but the tax breakdown could be explained a little better."),
        ((5, 4), 9, "Partial payment option was helpful this month, will clear the rest next visit."),
        ((4, 3), 7, "Charges matched what I expected, payment page loaded a bit slowly."),
        ((5, 5), 10, "Very smooth, got the receipt on WhatsApp right after paying."),
        ((3, 4), 6, "A little confusing at first glance, but support explained it over a quick call."),
    ],
    "health_records": [
        ((5, 1), 10, "Having every past visit and prescription in one place saved a lot of time at check-in."),
        ((4, 1), 8, "Very useful before travelling, could show my full history to a doctor in another city."),
        ((5, 1), 9, "Records matched my memory of each visit exactly, nothing missing."),
        ((4, 1), 8, "Handy summary view, though I'd like to filter by year."),
        ((5, 1), 10, "Downloaded my father's full history for his second opinion appointment elsewhere."),
        ((3, 1), 6, "Records were accurate, layout could be a little easier to scan on mobile."),
        ((5, 1), 9, "Great to have vitals and lab trends together in one section."),
        ((4, 0), 6, "Mostly accurate, one old appointment date looked off by a day."),
        ((5, 1), 10, "Very reassuring to have everything backed up digitally now."),
        ((4, 1), 8, "Useful section overall, appreciated the bilingual labels."),
    ],
    "vitals": [
        ((5, 5), 10, "Logging my morning BP takes under a minute now, and the trend graph motivates me."),
        ((4, 4), 8, "Easy to enter sugar readings after each test, helps me track patterns before my visit."),
        ((5, 5), 9, "Doctor could see my last two weeks of readings directly during the consult."),
        ((4, 5), 9, "Simple form, my husband uses it too for his readings."),
        ((5, 4), 10, "Weight and BP trend lines make it easy to see progress over months."),
        ((3, 4), 6, "Logging is easy, though I sometimes forget since there's no daily reminder."),
        ((5, 5), 9, "Very useful for managing my diabetes day to day, glad it's part of the same app."),
        ((4, 3), 7, "Straightforward to use, would like an option to log twice a day easily."),
        ((5, 5), 10, "Helped my doctor adjust my medication dose based on the trend, not just one reading."),
        ((4, 4), 8, "Good feature, entering SpO2 alongside BP is convenient after gym."),
    ],
    "blood_bank": [
        ((5, 5), 10, "Unit was arranged well within the promised window for my father's surgery."),
        ((4, 4), 8, "Staff kept us updated at each step, which eased a stressful day."),
        ((5, 5), 9, "Crossmatch and issue happened faster than we expected."),
        ((4, 5), 9, "Reassuring to see the request status update live in the app."),
        ((5, 4), 10, "Very supportive staff, explained the whole process to my family calmly."),
        ((3, 3), 6, "Took a little longer than expected to find a matching unit, but we were kept informed."),
        ((5, 5), 9, "Grateful for how quickly the request was handled during an emergency."),
        ((4, 3), 7, "Process was fine, would help to get an SMS update as well as the app notification."),
        ((5, 4), 10, "Smooth coordination between the ward and the blood bank."),
        ((3, 4), 6, "A bit of a wait initially, but staff explained the screening steps clearly."),
    ],
    "caregiver": [
        ((5, 1), 10, "Setting up access for my son's account took less than five minutes."),
        ((4, 1), 8, "Straightforward process, appreciated the consent step being explained clearly."),
        ((5, 1), 9, "Easy to switch between my own and my mother's profile from the same app."),
        ((4, 1), 8, "Permission toggles were easy to understand, liked the granular control."),
        ((5, 1), 10, "Very convenient for managing my elderly father's appointments and reports."),
        ((3, 1), 6, "Setup was fine, took a moment to figure out which permissions to enable."),
        ((5, 1), 9, "Helpful for coordinating my daughter's vaccination records in one place."),
        ((4, 0), 6, "Mostly clear, wasn't sure at first whether billing access was included by default."),
        ((5, 1), 10, "Made managing my wife's post-surgery follow-ups so much easier."),
        ((4, 1), 8, "Good experience overall, the verification step felt secure and simple."),
    ],
    "notifications": [
        ((5, 5), 10, "Appointment reminder came exactly a day before, gave me time to plan around it."),
        ((4, 4), 8, "Lab report alerts are timely, though appointment reminders could come a bit earlier."),
        ((5, 4), 9, "Never missed a follow-up since I started getting these reminders."),
        ((4, 5), 9, "Pharmacy pickup-ready notification is genuinely useful, saves a wasted trip."),
        ((5, 5), 10, "Notifications are clear and not excessive, just the right amount."),
        ((3, 4), 6, "Useful overall, a couple of notifications felt slightly delayed."),
        ((5, 4), 9, "Really helped my father remember his teleconsult slot."),
        ((4, 3), 7, "Good coverage, would like a reminder option the morning of the appointment too."),
        ((5, 5), 10, "Timely and relevant, no unnecessary noise."),
        ((3, 3), 6, "Mostly fine, one reminder arrived after the appointment had already passed."),
    ],
}

TARGET_COUNT = 10


async def _ensure_questions(db: AsyncSession) -> dict[str, FeedbackQuestion]:
    all_defs = list(_SHARED_QUESTIONS)
    for defs in _FEATURE_QUESTIONS.values():
        all_defs.extend(defs)

    out: dict[str, FeedbackQuestion] = {}
    for code, text_en, text_hi, scale_type, domain in all_defs:
        q = (
            await db.execute(
                select(FeedbackQuestion).where(FeedbackQuestion.code == code, FeedbackQuestion.version == 1)
            )
        ).scalar_one_or_none()
        if q is None:
            q = FeedbackQuestion(
                code=code, version=1, text_en=text_en, text_hi=text_hi,
                scale_type=scale_type, domain=domain, population=RespondentType.patient,
                is_active=True,
            )
            db.add(q)
            await db.flush()
        out[code] = q
    return out


async def _ensure_templates(
    db: AsyncSession, questions: dict[str, FeedbackQuestion]
) -> dict[str, SurveyTemplate]:
    out: dict[str, SurveyTemplate] = {}
    for feature, (code, name_en, name_hi, instrument_type) in _TEMPLATES.items():
        tpl = (
            await db.execute(
                select(SurveyTemplate).where(SurveyTemplate.code == code, SurveyTemplate.version == 1)
            )
        ).scalar_one_or_none()
        if tpl is None:
            tpl = SurveyTemplate(
                code=code, version=1, name_en=name_en, name_hi=name_hi,
                instrument_type=instrument_type, status=SurveyTemplateStatus.published,
                published_at=datetime.now(UTC), expiry_days=7, remind_after_days=3,
            )
            db.add(tpl)
            await db.flush()

            sort_order = 0
            for q_code, *_rest in _FEATURE_QUESTIONS[feature]:
                db.add(
                    SurveyTemplateQuestion(
                        template_id=tpl.id, question_id=questions[q_code].id,
                        sort_order=sort_order, module=None, is_required=True,
                    )
                )
                sort_order += 1
            for q_code, *_rest in _SHARED_QUESTIONS:
                db.add(
                    SurveyTemplateQuestion(
                        template_id=tpl.id, question_id=questions[q_code].id,
                        sort_order=sort_order, module=None,
                        is_required=(q_code != "open_comment"),
                    )
                )
                sort_order += 1
            await db.flush()
        out[feature] = tpl
    return out


async def _live_count(db: AsyncSession, template_id) -> int:
    rows = (
        await db.execute(
            select(FeedbackInvitation.id).where(
                FeedbackInvitation.template_id == template_id,
                FeedbackInvitation.status == InvitationStatus.completed,
            )
        )
    ).all()
    return len(rows)


async def _has_pending(db: AsyncSession, template_id, patient_id) -> bool:
    row = (
        await db.execute(
            select(FeedbackInvitation.id).where(
                FeedbackInvitation.template_id == template_id,
                FeedbackInvitation.patient_id == patient_id,
                FeedbackInvitation.status.in_((InvitationStatus.issued, InvitationStatus.reminded)),
            )
        )
    ).first()
    return row is not None


def _answers_for(
    questions: dict[str, FeedbackQuestion], feature: str, specific_scores: tuple, nps: int, comment: str
) -> list[FeedbackAnswer]:
    answers: list[FeedbackAnswer] = []
    q_codes = [c for c, *_ in _FEATURE_QUESTIONS[feature]]
    for code, score in zip(q_codes, specific_scores, strict=True):
        answers.append(FeedbackAnswer(question_id=questions[code].id, score=float(score)))
    answers.append(FeedbackAnswer(question_id=questions["recommend_nps"].id, score=float(nps)))
    answers.append(FeedbackAnswer(question_id=questions["open_comment"].id, value_text=comment))
    return answers


async def _create_completed(
    db: AsyncSession,
    template: SurveyTemplate,
    questions: dict[str, FeedbackQuestion],
    feature: str,
    patient_id,
    doctor_id,
    appointment_id,
    anchor: datetime,
    specific_scores: tuple,
    nps: int,
    comment: str,
) -> None:
    issued_at = anchor + timedelta(hours=2)
    submitted_at = issued_at + timedelta(hours=3)
    invitation = FeedbackInvitation(
        token=f"demo-{uuid.uuid4().hex}",
        template_id=template.id,
        respondent_type=RespondentType.patient,
        patient_id=patient_id,
        doctor_id=doctor_id,
        appointment_id=appointment_id,
        context={"feature": feature},
        channel=FeedbackChannel.portal,
        status=InvitationStatus.completed,
        issued_at=issued_at,
        deliver_at=issued_at,
        expires_at=issued_at + timedelta(days=template.expiry_days),
        completed_at=submitted_at,
    )
    db.add(invitation)
    await db.flush()

    response = FeedbackResponse(
        invitation_id=invitation.id, template_id=template.id, language="en",
        submitted_at=submitted_at, consent_policy_version=DPDP_POLICY_VERSION,
        consent_granted_at=submitted_at, doctor_id=doctor_id,
    )
    db.add(response)
    await db.flush()

    for answer in _answers_for(questions, feature, specific_scores, nps, comment):
        answer.response_id = response.id
        db.add(answer)


async def _create_pending(
    db: AsyncSession, template: SurveyTemplate, patient_id, doctor_id, appointment_id, feature: str
) -> None:
    now = datetime.now(UTC)
    db.add(
        FeedbackInvitation(
            token=f"demo-{uuid.uuid4().hex}",
            template_id=template.id,
            respondent_type=RespondentType.patient,
            patient_id=patient_id,
            doctor_id=doctor_id,
            appointment_id=appointment_id,
            context={"feature": feature},
            channel=FeedbackChannel.portal,
            status=InvitationStatus.issued,
            issued_at=now - timedelta(hours=1),
            deliver_at=now - timedelta(hours=1),
            expires_at=now + timedelta(days=template.expiry_days),
        )
    )


# ─────────────────────────────────────────────────────────────────────────
# Source-row fetchers — real patients/doctors/episodes already in the DB.
# Each returns a list ordered most-recent-first: dicts with patient_id,
# doctor_id (optional), appointment_id (optional), anchor (datetime).
# ─────────────────────────────────────────────────────────────────────────


async def _fetch_opd(db: AsyncSession) -> list[dict]:
    rows = (
        await db.execute(
            select(Appointment.id, Appointment.patient_id, Appointment.doctor_id, Appointment.appointment_date)
            .where(Appointment.type == AppointmentType.opd, Appointment.status == AppointmentStatus.completed)
            .order_by(Appointment.appointment_date.desc())
        )
    ).all()
    return [
        dict(appointment_id=r[0], patient_id=r[1], doctor_id=r[2], anchor=_dt(r[3]))
        for r in rows
    ]


async def _fetch_teleconsult(db: AsyncSession) -> list[dict]:
    rows = (
        await db.execute(
            select(Appointment.id, Appointment.patient_id, Appointment.doctor_id, Appointment.appointment_date)
            .where(Appointment.type == AppointmentType.teleconsult, Appointment.status == AppointmentStatus.completed)
            .order_by(Appointment.appointment_date.desc())
        )
    ).all()
    return [
        dict(appointment_id=r[0], patient_id=r[1], doctor_id=r[2], anchor=_dt(r[3]))
        for r in rows
    ]


async def _fetch_prescriptions(db: AsyncSession) -> list[dict]:
    rows = (
        await db.execute(
            select(Prescription.patient_id, Prescription.doctor_id, Prescription.prescribed_at)
            .order_by(Prescription.prescribed_at.desc())
        )
    ).all()
    return [dict(appointment_id=None, patient_id=r[0], doctor_id=r[1], anchor=_dt(r[2])) for r in rows]


async def _fetch_pharmacy_orders(db: AsyncSession) -> list[dict]:
    rows = (
        await db.execute(
            select(Prescription.patient_id, Prescription.doctor_id, PrescriptionFulfillment.created_at)
            .join(PrescriptionFulfillment, PrescriptionFulfillment.prescription_id == Prescription.id)
            .order_by(PrescriptionFulfillment.created_at.desc())
        )
    ).all()
    return [dict(appointment_id=None, patient_id=r[0], doctor_id=r[1], anchor=_dt(r[2])) for r in rows]


async def _fetch_lab_reports(db: AsyncSession) -> list[dict]:
    rows = (
        await db.execute(
            select(LabReport.patient_id, LabReport.ordered_by, LabReport.report_date)
            .order_by(LabReport.report_date.desc())
        )
    ).all()
    return [dict(appointment_id=None, patient_id=r[0], doctor_id=r[1], anchor=_dt(r[2])) for r in rows]


async def _fetch_billing(db: AsyncSession) -> list[dict]:
    rows = (
        await db.execute(select(Invoice.patient_id, Invoice.invoice_date).order_by(Invoice.invoice_date.desc()))
    ).all()
    return [dict(appointment_id=None, patient_id=r[0], doctor_id=None, anchor=_dt(r[1])) for r in rows]


async def _fetch_vitals(db: AsyncSession) -> list[dict]:
    rows = (
        await db.execute(select(Vital.patient_id, Vital.recorded_at).order_by(Vital.recorded_at.desc()))
    ).all()
    return [dict(appointment_id=None, patient_id=r[0], doctor_id=None, anchor=_dt(r[1])) for r in rows]


async def _fetch_blood_bank(db: AsyncSession) -> list[dict]:
    rows = (
        await db.execute(
            select(BloodRequest.patient_id, BloodRequest.ordered_by, BloodRequest.created_at)
            .order_by(BloodRequest.created_at.desc())
        )
    ).all()
    return [dict(appointment_id=None, patient_id=r[0], doctor_id=r[1], anchor=_dt(r[2])) for r in rows]


async def _fetch_caregiver(db: AsyncSession) -> list[dict]:
    rows = (
        await db.execute(
            select(Patient.id, CaregiverRelationship.created_at)
            .join(CaregiverProfile, CaregiverProfile.id == CaregiverRelationship.caregiver_profile_id)
            .join(User, User.id == CaregiverProfile.user_id)
            .join(Patient, Patient.user_id == User.id)
            .order_by(CaregiverRelationship.created_at.desc())
        )
    ).all()
    return [dict(appointment_id=None, patient_id=r[0], doctor_id=None, anchor=_dt(r[1])) for r in rows]


async def _fetch_generic_roster(db: AsyncSession) -> list[dict]:
    """Fallback pool for features with no dedicated episode table
    (health records, notifications) — cycles the real patient roster."""
    rows = (await db.execute(select(Patient.id, Patient.created_at).order_by(Patient.created_at.desc()))).all()
    return [dict(appointment_id=None, patient_id=r[0], doctor_id=None, anchor=_dt(r[1])) for r in rows]


_FETCHERS = {
    "opd_visit": _fetch_opd,
    "teleconsult": _fetch_teleconsult,
    "prescriptions": _fetch_prescriptions,
    "pharmacy_orders": _fetch_pharmacy_orders,
    "lab_reports": _fetch_lab_reports,
    "billing": _fetch_billing,
    "health_records": _fetch_generic_roster,
    "vitals": _fetch_vitals,
    "blood_bank": _fetch_blood_bank,
    "caregiver": _fetch_caregiver,
    "notifications": _fetch_generic_roster,
}

# Pending demo invites: feature -> patient full_name whose single most-recent
# row is reserved (excluded from the completed backfill) for a live pending
# invitation, so the two MVP demo logins have something to answer end-to-end.
_PENDING_RESERVATIONS: dict[str, str] = {
    "opd_visit": "Prashant Shukla",
    "pharmacy_orders": "Prashant Shukla",
    "lab_reports": "Uma Chopra",
    "billing": "Uma Chopra",
}


async def _patient_name_map(db: AsyncSession, patient_ids: set) -> dict:
    if not patient_ids:
        return {}
    rows = (await db.execute(select(Patient.id, Patient.full_name).where(Patient.id.in_(patient_ids)))).all()
    return {r[0]: r[1] for r in rows}


async def _seed_feature(db: AsyncSession, feature: str, template: SurveyTemplate, questions: dict) -> tuple[int, bool]:
    """Back-fill one feature's completed responses (+ its reserved pending
    invite, if any). Returns (created_count, pending_created)."""
    pool = await _FETCHERS[feature](db)
    if not pool:
        return 0, False

    reserved_name = _PENDING_RESERVATIONS.get(feature)
    pending_created = False
    if reserved_name:
        names = await _patient_name_map(db, {row["patient_id"] for row in pool})
        reserved_idx = next(
            (i for i, row in enumerate(pool) if names.get(row["patient_id"]) == reserved_name), None
        )
        if reserved_idx is not None:
            reserved_row = pool.pop(reserved_idx)
            if not await _has_pending(db, template.id, reserved_row["patient_id"]):
                await _create_pending(
                    db, template, reserved_row["patient_id"], reserved_row["doctor_id"],
                    reserved_row["appointment_id"], feature,
                )
                pending_created = True

    existing = await _live_count(db, template.id)
    needed = max(0, TARGET_COUNT - existing)
    if needed == 0:
        return 0, pending_created

    records = _RECORDS[feature]
    created = 0
    for i in range(needed):
        row = pool[i % len(pool)]
        specific_scores, nps, comment = records[i % len(records)]
        await _create_completed(
            db, template, questions, feature,
            row["patient_id"], row["doctor_id"], row["appointment_id"], row["anchor"],
            specific_scores, nps, comment,
        )
        created += 1
    return created, pending_created


async def _seed() -> None:
    async with AsyncSessionLocal() as db:
        questions = await _ensure_questions(db)
        templates = await _ensure_templates(db, questions)
        await db.commit()

        summary: list[str] = []
        for feature in _TEMPLATES:
            created, pending = await _seed_feature(db, feature, templates[feature], questions)
            await db.commit()
            note = " (+1 pending demo invite)" if pending else ""
            summary.append(f"  - {feature}: +{created} completed{note}")

    print("✓ Seeded/verified feedback question bank (25 questions) + 11 published survey templates.")
    print("✓ Back-filled >=10 completed responses per feature:")
    for line in summary:
        print(line)
    print(
        "✓ Pending invitations reserved for Prashant Shukla (OPD visit, pharmacy order) and "
        "Uma Chopra (lab report, billing) — log in as either to see the feedback card on the portal."
    )


if __name__ == "__main__":
    asyncio.run(_seed())
