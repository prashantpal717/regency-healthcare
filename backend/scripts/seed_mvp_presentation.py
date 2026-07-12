"""MVP-presentation seed — deep, cross-portal patient journeys for the two
demo profiles:

    Prashant Shukla  (9140470194)  — 42M, Type 2 Diabetes + Hypertension
    Uma Chopra       (7388714027)  — 36F, cycle-irregularity work-up,
                                      subclinical hypothyroidism, mild anaemia

Run (targets whatever DATABASE_URL is active — the docker-compose Postgres):

    cd backend && python scripts/seed_mvp_presentation.py

Builds on ``seed_patient_journey_demo.py``: first runs its full wipe +
5-family baseline (so the WhatsApp / voice demos keep working), then deepens
the two MVP profiles to >= 5 realistic samples per feature — appointments,
prescriptions, lab reports, invoices, vitals — every one of them tied to a
real encounter with a Regency doctor at a Regency hospital, so the same
visit is visible end-to-end in the patient, doctor, pharmacy, pathology,
front-desk and billing portals. Closed-ecosystem by construction: every FK
resolves to a Regency hospital/doctor/catalogue row; no external facility is
referenced anywhere.

Clinical narratives (each value follows from the story):

* Prashant — diagnosed ~6 months ago (FBS 162, HbA1c 8.2), started on
  Metformin, dose stepped up at 4 months, an unrelated viral-fever GP visit,
  a cardiology BP review that added Telmisartan, and steadily improving
  control (HbA1c 8.2 -> 6.8, home sugars trending down). One partially paid
  cardiology invoice keeps the billing screen interesting, and a token
  booked into today's General-Medicine OPD puts him in the live front-desk
  queue.
* Uma — annual wellness check ~5 months ago surfaced mild anaemia, low
  vitamin D and borderline TSH; a gynaecology consult for irregular cycles,
  a thyroid follow-up that started Levothyroxine, a headache episode, and
  the (baseline) recent teleconsult whose hormonal panel is still
  processing in pathology with its invoice awaiting payment.
"""

from __future__ import annotations

import os
import sys
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

_SCRIPTS_DIR = os.path.dirname(os.path.abspath(__file__))
_BACKEND_DIR = os.path.dirname(_SCRIPTS_DIR)
sys.path.insert(0, _BACKEND_DIR)
sys.path.insert(0, _SCRIPTS_DIR)

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

import seed_patient_journey_demo as base
from seed_patient_journey_demo import d, dt

from app.database import AsyncSessionLocal
from app.models.appointment import Appointment
from app.models.encounter import Encounter, EncounterType
from app.models.invoice import InvoiceStatus, PaymentMethod
from app.models.lab_order import LabOrderItemStatus, LabOrderStatus
from app.models.lab_report import LabReportStatus
from app.models.notification import NotificationEventType
from app.models.opd_session import OpdSession, OpdSessionStatus
from app.models.patient import Patient, RecordedBy
from app.models.prescription import FulfillmentStatus, Prescription, PrescriptionStatus
from app.models.record import RecordType
from app.services import opd_booking_service


def paid_total(line_items: list[tuple]) -> float:
    """Full invoice total (subtotal + 5% tax) — mirrors ``base.mk_invoice``."""
    subtotal = sum(price for _, _, _, price in line_items)
    return round(subtotal + round(subtotal * 0.05, 2), 2)


async def mk_rx(
    db: AsyncSession, patient, doctor, hospital, encounter,
    *, items: list[dict], days_ago: int,
    fulfillment_status: FulfillmentStatus = FulfillmentStatus.collected,
) -> Prescription:
    """Prescription whose lifecycle status matches its age: courses that
    ended long ago show as ``expired`` with no refills, recent ones stay
    ``active`` — so the portal's prescription list reads like a genuine
    medication history, not five identical "active" rows."""
    rx = await base.mk_prescription(
        db, patient, doctor, hospital, encounter,
        items=items, fulfillment_status=fulfillment_status, days_ago=days_ago,
    )
    if days_ago > 60:
        rx.status = PrescriptionStatus.expired
        rx.valid_until = d(-days_ago + 30)
        rx.refills_remaining = 0
        await db.commit()
    return rx


# ── Prashant Shukla — 6-month diabetes + hypertension journey ───────────────

async def deepen_prashant(db: AsyncSession, prashant: Patient) -> None:
    print("Deepening Prashant Shukla's journey (diabetes + hypertension, 6 months)...")
    endo = await base.get_doctor_by_specialty(db, "endocrinology")
    hosp = await base.get_hospital(db, endo)
    genmed = await base.get_doctor_by_specialty(db, "general-medicine")
    hosp_g = await base.get_hospital(db, genmed)
    cardio = await base.get_doctor_by_specialty(db, "cardiology")
    hosp_c = await base.get_hospital(db, cardio)

    # ── Visit 1 (~6 months ago): diagnosis — endocrinology OPD ──────────
    appt1 = await base.mk_past_opd_visit(
        db, prashant, endo, hosp, days_ago=180, token_number=4,
        chief_complaint="High blood sugar found on routine screening; increased thirst",
    )
    enc1 = await base.mk_encounter(
        db, prashant, endo, hosp, appt1, encounter_type=EncounterType.opd, days_ago=180,
        chief_complaint="High blood sugar found on routine screening; increased thirst",
        full_note="FBS 162, HbA1c 8.2. BP 148/94 — new diagnosis of Type 2 DM with "
                  "stage-1 hypertension. Started Metformin 500mg OD, lifestyle counselling, "
                  "home glucose + BP monitoring. Review in 8 weeks with repeat FBS.",
        patient_summary="You have been diagnosed with Type 2 diabetes. We are starting one "
                        "tablet daily and a diet plan — most people bring their sugar down "
                        "well with this. Please log your home readings in the portal.",
        icd10="E11.9", dx_en="Type 2 diabetes mellitus without complications",
        dx_hi="जटिलताओं के बिना टाइप 2 मधुमेह",
    )
    await mk_rx(
        db, prashant, endo, hosp, enc1, days_ago=180,
        items=[dict(drug_name="Metformin 500mg", generic_name="Metformin", dosage="500mg",
                    frequency="Once daily", duration_days=60, route="oral", with_food=True,
                    instructions_en="Take with dinner", instructions_hi="रात के भोजन के साथ लें")],
    )
    await base.mk_lab_report_legacy(
        db, prashant, endo, hosp, enc1, panel_en="Fasting Blood Sugar", panel_hi="उपवास रक्त शर्करा",
        days_ago=179, status=LabReportStatus.released,
        items=[("1558-6", "Fasting Blood Sugar", "उपवास रक्त शर्करा", 162, "mg/dL", 70, 100, "high")],
    )
    await base.mk_lab_report_legacy(
        db, prashant, endo, hosp, enc1, panel_en="HbA1c", panel_hi="एचबीए1सी",
        days_ago=179, status=LabReportStatus.released,
        items=[("4548-4", "HbA1c", "एचबीए1सी", 8.2, "%", 4.0, 5.6, "high")],
    )
    li1 = [("OPD Consultation", "ओपीडी परामर्श", "consultation", 800),
           ("Fasting Blood Sugar", "उपवास रक्त शर्करा जांच", "lab", 200),
           ("HbA1c Test", "एचबीए1सी जांच", "lab", 500),
           ("Medicines", "दवाइयां", "pharmacy", 350)]
    await base.mk_invoice(
        db, prashant, hosp, enc1, appt1, invoice_number="INV-2026-3001", days_ago=180,
        status=InvoiceStatus.paid, paid_amount_r=paid_total(li1), payment_method=PaymentMethod.upi,
        line_items=li1,
    )

    # ── Visit 2 (~4 months ago): dose review — endocrinology teleconsult ─
    appt2 = await base.mk_past_teleconsult(
        db, prashant, endo, hosp, days_ago=120,
        chief_complaint="Review of sugar control after starting Metformin",
    )
    enc2 = await base.mk_encounter(
        db, prashant, endo, hosp, appt2, encounter_type=EncounterType.teleconsult, days_ago=120,
        chief_complaint="Review of sugar control after starting Metformin",
        full_note="FBS improved to 138 but above target. Stepped Metformin to 500mg BD and "
                  "added Glimepiride 1mg. Home BP still 140/90 — cardiology opinion advised "
                  "if it persists. Repeat HbA1c at the 6-month mark.",
        patient_summary="Your sugar is improving but not yet at target, so we are adjusting "
                        "the dose slightly. Keep monitoring your BP at home.",
        icd10="E11.9", dx_en="Type 2 diabetes mellitus without complications",
        dx_hi="जटिलताओं के बिना टाइप 2 मधुमेह",
    )
    await mk_rx(
        db, prashant, endo, hosp, enc2, days_ago=120,
        items=[dict(drug_name="Metformin 500mg", generic_name="Metformin", dosage="500mg",
                    frequency="Twice daily", duration_days=90, route="oral", with_food=True,
                    instructions_en="Take with breakfast and dinner", instructions_hi="नाश्ते और रात के भोजन के साथ लें"),
               dict(drug_name="Glimepiride 1mg", generic_name="Glimepiride", dosage="1mg",
                    frequency="Once daily before breakfast", duration_days=90, route="oral", with_food=False,
                    instructions_en="Take 15 minutes before breakfast", instructions_hi="नाश्ते से 15 मिनट पहले लें")],
    )
    await base.mk_lab_report_legacy(
        db, prashant, endo, hosp, enc2, panel_en="Fasting Blood Sugar", panel_hi="उपवास रक्त शर्करा",
        days_ago=119, status=LabReportStatus.released,
        items=[("1558-6", "Fasting Blood Sugar", "उपवास रक्त शर्करा", 138, "mg/dL", 70, 100, "high")],
    )
    li2 = [("Teleconsultation", "टेलीकंसल्टेशन", "consultation", 800),
           ("Fasting Blood Sugar", "उपवास रक्त शर्करा जांच", "lab", 200),
           ("Medicines", "दवाइयां", "pharmacy", 420)]
    await base.mk_invoice(
        db, prashant, hosp, enc2, appt2, invoice_number="INV-2026-3002", days_ago=120,
        status=InvoiceStatus.paid, paid_amount_r=paid_total(li2), payment_method=PaymentMethod.card,
        line_items=li2,
    )
    await base.mk_notification(
        db, prashant.user_id, event=NotificationEventType.payment_recorded,
        title_en="Payment Received", title_hi="भुगतान प्राप्त हुआ",
        msg_en="Payment for invoice INV-2026-3002 has been recorded. Thank you.",
        msg_hi="इनवॉइस INV-2026-3002 का भुगतान दर्ज कर लिया गया है। धन्यवाद।",
        url="/portal/billing", days_ago=120,
    )

    # ── Visit 3 (~3 months ago): unrelated viral fever — general medicine ─
    appt3 = await base.mk_past_opd_visit(
        db, prashant, genmed, hosp_g, days_ago=90, token_number=7,
        chief_complaint="Fever, sore throat and body ache for 3 days",
    )
    enc3 = await base.mk_encounter(
        db, prashant, genmed, hosp_g, appt3, encounter_type=EncounterType.opd, days_ago=90,
        chief_complaint="Fever, sore throat and body ache for 3 days",
        full_note="Temp 38.2C, throat congested, chest clear. CBC shows mild leukopenia with "
                  "borderline platelets — consistent with viral fever. Symptomatic treatment; "
                  "continue anti-diabetics; sugar may run higher during illness.",
        patient_summary="This looks like a viral fever and should settle in 4-5 days with rest "
                        "and fluids. Keep taking your diabetes medicines as usual.",
        icd10="J06.9", dx_en="Acute upper respiratory infection, unspecified",
        dx_hi="तीव्र ऊपरी श्वसन संक्रमण",
    )
    await mk_rx(
        db, prashant, genmed, hosp_g, enc3, days_ago=90,
        items=[dict(drug_name="Paracetamol 650mg", generic_name="Paracetamol", dosage="650mg",
                    frequency="Thrice daily if fever", duration_days=5, route="oral", with_food=True,
                    instructions_en="Take after meals when temperature exceeds 100°F",
                    instructions_hi="बुखार 100°F से अधिक होने पर भोजन के बाद लें"),
               dict(drug_name="Cetirizine 10mg", generic_name="Cetirizine", dosage="10mg",
                    frequency="Once daily at night", duration_days=5, route="oral", with_food=False,
                    instructions_en="Take at bedtime; may cause drowsiness",
                    instructions_hi="रात को सोने से पहले लें; नींद आ सकती है")],
    )
    await base.mk_lab_report_legacy(
        db, prashant, genmed, hosp_g, enc3, panel_en="Complete Blood Count", panel_hi="पूर्ण रक्त गणना",
        days_ago=90, status=LabReportStatus.released,
        items=[("718-7", "Haemoglobin", "हीमोग्लोबिन", 14.2, "g/dL", 13.0, 17.0, "normal"),
               ("6690-2", "Total WBC Count", "कुल डब्ल्यूबीसी गणना", 3.6, "10^3/µL", 4.0, 11.0, "low"),
               ("777-3", "Platelet Count", "प्लेटलेट गणना", 142, "10^3/µL", 150, 410, "low")],
    )
    li3 = [("OPD Consultation", "ओपीडी परामर्श", "consultation", 600),
           ("Complete Blood Count", "पूर्ण रक्त गणना", "lab", 500),
           ("Medicines", "दवाइयां", "pharmacy", 180)]
    await base.mk_invoice(
        db, prashant, hosp_g, enc3, appt3, invoice_number="INV-2026-3003", days_ago=90,
        status=InvoiceStatus.paid, paid_amount_r=paid_total(li3), payment_method=PaymentMethod.cash,
        line_items=li3,
    )

    # ── Visit 4 (~6 weeks ago): BP review — cardiology OPD ──────────────
    appt4 = await base.mk_past_opd_visit(
        db, prashant, cardio, hosp_c, days_ago=45, token_number=3,
        chief_complaint="Persistently elevated home BP readings (140/90 range)",
    )
    enc4 = await base.mk_encounter(
        db, prashant, cardio, hosp_c, appt4, encounter_type=EncounterType.opd, days_ago=45,
        chief_complaint="Persistently elevated home BP readings (140/90 range)",
        full_note="Clinic BP 142/92, home log confirms sustained stage-1 hypertension in a "
                  "diabetic. Started Telmisartan 40mg OD. Lipid profile shows raised LDL — "
                  "diet review now, consider statin at next review if unchanged.",
        patient_summary="Your blood pressure needs its own medicine now — one tablet every "
                        "morning. Your cholesterol is also slightly high; we will re-check it "
                        "after diet changes.",
        icd10="I10", dx_en="Essential (primary) hypertension", dx_hi="उच्च रक्तचाप",
    )
    await mk_rx(
        db, prashant, cardio, hosp_c, enc4, days_ago=45,
        items=[dict(drug_name="Telmisartan 40mg", generic_name="Telmisartan", dosage="40mg",
                    frequency="Once daily in the morning", duration_days=90, route="oral", with_food=False,
                    instructions_en="Take at the same time every morning",
                    instructions_hi="हर सुबह एक ही समय पर लें")],
    )
    await base.mk_lab_report_legacy(
        db, prashant, cardio, hosp_c, enc4, panel_en="Lipid Profile", panel_hi="लिपिड प्रोफ़ाइल",
        days_ago=44, status=LabReportStatus.released,
        items=[("2093-3", "Total Cholesterol", "कुल कोलेस्ट्रॉल", 218, "mg/dL", 125, 200, "high"),
               ("13457-7", "LDL Cholesterol", "एलडीएल कोलेस्ट्रॉल", 142, "mg/dL", 0, 100, "high"),
               ("2085-9", "HDL Cholesterol", "एचडीएल कोलेस्ट्रॉल", 42, "mg/dL", 40, 60, "normal"),
               ("2571-8", "Triglycerides", "ट्राइग्लिसराइड्स", 168, "mg/dL", 0, 150, "high")],
    )
    li4 = [("Cardiology Consultation", "हृदय रोग परामर्श", "consultation", 900),
           ("Lipid Profile", "लिपिड प्रोफ़ाइल", "lab", 600),
           ("Medicines", "दवाइयां", "pharmacy", 380)]
    await base.mk_invoice(
        db, prashant, hosp_c, enc4, appt4, invoice_number="INV-2026-3004", days_ago=45,
        status=InvoiceStatus.partial, paid_amount_r=1000.0, payment_method=PaymentMethod.upi,
        line_items=li4,
    )
    await base.mk_notification(
        db, prashant.user_id, event=NotificationEventType.lab_report_released,
        title_en="Lab Report Ready", title_hi="लैब रिपोर्ट तैयार",
        msg_en="Your Lipid Profile report has been released. Two values are above range.",
        msg_hi="आपकी लिपिड प्रोफ़ाइल रिपोर्ट जारी हो गई है। दो मान सामान्य से अधिक हैं।",
        url="/portal/reports", days_ago=44,
    )

    # Kidney-function order from the latest (baseline, 14d) endocrinology
    # visit, sample collected two days ago — keeps a live Prashant entry on
    # the pathology worklist alongside the released historical reports.
    enc_latest = (await db.execute(
        select(Encounter).where(Encounter.patient_id == prashant.id)
        .order_by(Encounter.started_at.desc()).limit(1)
    )).scalar_one()
    await base.mk_lab_order_pipeline(
        db, prashant, endo, hosp, enc_latest, test_code="CREAT",
        order_status=LabOrderStatus.in_progress, item_status=LabOrderItemStatus.in_progress,
        days_ago=2,
    )

    # ── Vitals: nurse intake at each visit + home log, trending down ─────
    V = RecordedBy
    vitals = [
        dict(days_ago=180, recorded_by=V.nurse, bp_systolic=148, bp_diastolic=94, heart_rate=82,
             spo2=98, weight_kg=Decimal("82.0"), blood_sugar=162,
             notes="OPD intake — new diabetes work-up"),
        dict(days_ago=120, recorded_by=V.patient, bp_systolic=140, bp_diastolic=90, blood_sugar=138),
        dict(days_ago=90, recorded_by=V.nurse, temperature_c=Decimal("38.2"), heart_rate=92,
             bp_systolic=126, bp_diastolic=84, spo2=97, notes="Febrile at OPD intake"),
        dict(days_ago=45, recorded_by=V.nurse, bp_systolic=142, bp_diastolic=92, heart_rate=78,
             weight_kg=Decimal("80.5"), notes="Cardiology intake"),
        dict(days_ago=14, recorded_by=V.nurse, bp_systolic=138, bp_diastolic=88, blood_sugar=128,
             weight_kg=Decimal("79.5"), notes="Endocrinology follow-up intake"),
        dict(days_ago=7, recorded_by=V.patient, bp_systolic=132, bp_diastolic=86, blood_sugar=118),
        dict(days_ago=2, recorded_by=V.patient, bp_systolic=128, bp_diastolic=84, blood_sugar=112,
             weight_kg=Decimal("79.0")),
    ]
    for v in vitals:
        await base.mk_vital(db, prashant, **v)

    await base.mk_health_record(
        db, prashant, record_type=RecordType.allergy, title="Sulfa drug allergy",
        description="Skin rash with sulfamethoxazole (2019). Avoid sulfonamides.",
        recorded_by=endo.id, days_ago=180,
    )

    # ── Live front-desk queue: token in today's General-Medicine OPD, or
    # the next materialized open session (today can be a no-OPD day, e.g.
    # Sunday) — either way the booking is visible at the front desk. ──────
    session = (await db.execute(
        select(OpdSession).where(
            OpdSession.doctor_id == genmed.id, OpdSession.session_date >= d(0),
            OpdSession.status != OpdSessionStatus.CLOSED,
        ).order_by(OpdSession.session_date, OpdSession.start_time).limit(1)
    )).scalar_one_or_none()
    if session is not None:
        result = await opd_booking_service.book_opd_token(
            db, session.id, patient_id=prashant.id,
            chief_complaint="Diabetes review — discuss latest home readings",
        )
        print(f"  + OPD token booked for Prashant on {session.session_date} "
              f"(token {result.get('token_number', '?')}) — visible at front desk")
    else:
        print("  ! no open General-Medicine OPD session in the forward window — front-desk token skipped")

    await base.mk_notification(
        db, prashant.user_id, event=NotificationEventType.appointment_reminder,
        title_en="Upcoming Teleconsultation", title_hi="आगामी टेलीकंसल्टेशन",
        msg_en="Reminder: you have an upcoming teleconsultation. Join from the Appointments page.",
        msg_hi="अनुस्मारक: आपका एक टेलीकंसल्टेशन आगामी है। अपॉइंटमेंट पेज से जुड़ें।",
        url="/portal/appointments", days_ago=0,
    )


# ── Uma Chopra — wellness check → gynae work-up → thyroid journey ───────────

async def deepen_uma(db: AsyncSession, uma: Patient, ishaan: Patient, ananya: Patient) -> None:
    print("Deepening Uma Chopra's journey (wellness -> gynae work-up -> thyroid)...")
    gyn = await base.get_doctor_by_specialty(db, "gynecology")
    hosp = await base.get_hospital(db, gyn)
    genmed = await base.get_doctor_by_specialty(db, "general-medicine")
    hosp_g = await base.get_hospital(db, genmed)
    pedi = await base.get_doctor_by_specialty(db, "pediatrics")
    hosp_p = await base.get_hospital(db, pedi)

    # ── Visit 1 (~5 months ago): annual wellness check — general medicine ─
    appt1 = await base.mk_past_opd_visit(
        db, uma, genmed, hosp_g, days_ago=150, token_number=5,
        chief_complaint="Annual wellness health check",
    )
    enc1 = await base.mk_encounter(
        db, uma, genmed, hosp_g, appt1, encounter_type=EncounterType.opd, days_ago=150,
        chief_complaint="Annual wellness health check",
        full_note="Reports easy fatigability. Screening bloods: Hb 11.4 (mild anaemia), "
                  "TSH 5.8 (borderline high), vitamin D 19.4 (deficient). Started iron + "
                  "vitamin D3 weekly. Repeat TSH in 3 months before treating.",
        patient_summary="Overall you are doing well. Your iron and vitamin D are low, so we "
                        "are starting supplements. Your thyroid value is slightly high — we "
                        "will re-check it in 3 months.",
        icd10="Z00.00", dx_en="General adult medical examination",
        dx_hi="सामान्य वयस्क चिकित्सा परीक्षण",
    )
    await mk_rx(
        db, uma, genmed, hosp_g, enc1, days_ago=150,
        items=[dict(drug_name="Ferrous Ascorbate 100mg", generic_name="Ferrous Ascorbate", dosage="100mg",
                    frequency="Once daily", duration_days=90, route="oral", with_food=False,
                    instructions_en="Take on an empty stomach with a citrus drink; avoid tea/coffee for 1 hour",
                    instructions_hi="खाली पेट नींबू-पानी के साथ लें; 1 घंटे तक चाय/कॉफी न लें"),
               dict(drug_name="Cholecalciferol 60000 IU", generic_name="Vitamin D3", dosage="60000 IU",
                    frequency="Once weekly", duration_days=56, route="oral", with_food=True,
                    instructions_en="Take with milk, once a week for 8 weeks",
                    instructions_hi="दूध के साथ, सप्ताह में एक बार, 8 सप्ताह तक लें")],
    )
    await base.mk_lab_report_legacy(
        db, uma, genmed, hosp_g, enc1, panel_en="Complete Blood Count", panel_hi="पूर्ण रक्त गणना",
        days_ago=149, status=LabReportStatus.released,
        items=[("718-7", "Haemoglobin", "हीमोग्लोबिन", 11.4, "g/dL", 12.0, 15.0, "low"),
               ("6690-2", "Total WBC Count", "कुल डब्ल्यूबीसी गणना", 7.2, "10^3/µL", 4.0, 11.0, "normal"),
               ("777-3", "Platelet Count", "प्लेटलेट गणना", 262, "10^3/µL", 150, 410, "normal")],
    )
    await base.mk_lab_report_legacy(
        db, uma, genmed, hosp_g, enc1, panel_en="Thyroid Function (TSH)", panel_hi="थायरॉयड (टीएसएच)",
        days_ago=149, status=LabReportStatus.released,
        items=[("11580-8", "TSH", "टीएसएच", 5.8, "µIU/mL", 0.4, 4.0, "high")],
    )
    await base.mk_lab_report_legacy(
        db, uma, genmed, hosp_g, enc1, panel_en="Vitamin D (25-OH)", panel_hi="विटामिन डी",
        days_ago=148, status=LabReportStatus.released,
        items=[("1989-3", "Vitamin D (25-OH)", "विटामिन डी", 19.4, "ng/mL", 30, 100, "low")],
    )
    li1 = [("OPD Consultation", "ओपीडी परामर्श", "consultation", 600),
           ("Complete Blood Count", "पूर्ण रक्त गणना", "lab", 500),
           ("TSH Test", "टीएसएच जांच", "lab", 400),
           ("Vitamin D Test", "विटामिन डी जांच", "lab", 900),
           ("Medicines", "दवाइयां", "pharmacy", 520)]
    await base.mk_invoice(
        db, uma, hosp_g, enc1, appt1, invoice_number="INV-2026-3005", days_ago=150,
        status=InvoiceStatus.paid, paid_amount_r=paid_total(li1), payment_method=PaymentMethod.upi,
        line_items=li1,
    )
    await base.mk_notification(
        db, uma.user_id, event=NotificationEventType.lab_report_released,
        title_en="Lab Reports Ready", title_hi="लैब रिपोर्ट तैयार",
        msg_en="Your annual health-check reports have been released.",
        msg_hi="आपकी वार्षिक स्वास्थ्य जांच रिपोर्ट जारी हो गई हैं।",
        url="/portal/reports", days_ago=148,
    )

    # ── Visit 2 (~3.5 months ago): irregular cycles — gynaecology OPD ────
    appt2 = await base.mk_past_opd_visit(
        db, uma, gyn, hosp, days_ago=100, token_number=2,
        chief_complaint="Irregular menstrual cycles for the last 3 months",
    )
    enc2 = await base.mk_encounter(
        db, uma, gyn, hosp, appt2, encounter_type=EncounterType.opd, days_ago=100,
        chief_complaint="Irregular menstrual cycles for the last 3 months",
        full_note="Cycle length 35-48 days with cramping. FBS normal; anaemia improving on "
                  "iron (Hb 11.9). Advised cycle tracking; borderline TSH may be contributing "
                  "— endocrine follow-up planned. Symptomatic cover for dysmenorrhoea.",
        patient_summary="Your cycle irregularity may be linked to the thyroid value we are "
                        "watching. Track your cycles in the portal; use the prescribed tablet "
                        "only for cramps.",
        icd10="N92.6", dx_en="Irregular menstruation, unspecified", dx_hi="अनियमित मासिक धर्म",
    )
    await mk_rx(
        db, uma, gyn, hosp, enc2, days_ago=100,
        items=[dict(drug_name="Mefenamic Acid 250mg + Dicyclomine 10mg", generic_name="Mefenamic Acid + Dicyclomine",
                    dosage="1 tablet", frequency="Twice daily during cramps", duration_days=5, route="oral",
                    with_food=True, instructions_en="Only on days with cramps, after food",
                    instructions_hi="केवल दर्द वाले दिनों में, भोजन के बाद लें"),
               dict(drug_name="Folic Acid 5mg", generic_name="Folic Acid", dosage="5mg",
                    frequency="Once daily", duration_days=60, route="oral", with_food=True,
                    instructions_en="Take after lunch", instructions_hi="दोपहर के भोजन के बाद लें")],
    )
    await base.mk_lab_report_legacy(
        db, uma, gyn, hosp, enc2, panel_en="Fasting Blood Sugar", panel_hi="उपवास रक्त शर्करा",
        days_ago=99, status=LabReportStatus.released,
        items=[("1558-6", "Fasting Blood Sugar", "उपवास रक्त शर्करा", 92, "mg/dL", 70, 100, "normal")],
    )
    await base.mk_lab_report_legacy(
        db, uma, gyn, hosp, enc2, panel_en="Haemoglobin (repeat)", panel_hi="हीमोग्लोबिन (पुनः)",
        days_ago=99, status=LabReportStatus.released,
        items=[("718-7", "Haemoglobin", "हीमोग्लोबिन", 11.9, "g/dL", 12.0, 15.0, "low")],
    )
    li2 = [("Gynecology Consultation", "स्त्री रोग परामर्श", "consultation", 900),
           ("Fasting Blood Sugar", "उपवास रक्त शर्करा जांच", "lab", 200),
           ("Haemoglobin Test", "हीमोग्लोबिन जांच", "lab", 150),
           ("Medicines", "दवाइयां", "pharmacy", 160)]
    await base.mk_invoice(
        db, uma, hosp, enc2, appt2, invoice_number="INV-2026-3006", days_ago=100,
        status=InvoiceStatus.paid, paid_amount_r=paid_total(li2), payment_method=PaymentMethod.card,
        line_items=li2,
    )

    # ── Visit 3 (~2 months ago): thyroid follow-up — teleconsult ─────────
    appt3 = await base.mk_past_teleconsult(
        db, uma, genmed, hosp_g, days_ago=60,
        chief_complaint="Thyroid re-check as advised at annual health check",
    )
    enc3 = await base.mk_encounter(
        db, uma, genmed, hosp_g, appt3, encounter_type=EncounterType.teleconsult, days_ago=60,
        chief_complaint="Thyroid re-check as advised at annual health check",
        full_note="Repeat TSH 5.2 — persistent subclinical hypothyroidism with symptoms "
                  "(fatigue, cycle irregularity). Started Levothyroxine 25mcg OD empty "
                  "stomach. Repeat TSH after 8-10 weeks.",
        patient_summary="Your thyroid is still slightly under-active, so we are starting a "
                        "low-dose thyroid tablet. Take it first thing in the morning on an "
                        "empty stomach.",
        icd10="E03.9", dx_en="Hypothyroidism, unspecified", dx_hi="हाइपोथायरायडिज्म",
    )
    await mk_rx(
        db, uma, genmed, hosp_g, enc3, days_ago=60,
        items=[dict(drug_name="Levothyroxine 25mcg", generic_name="Levothyroxine", dosage="25mcg",
                    frequency="Once daily on empty stomach", duration_days=90, route="oral", with_food=False,
                    instructions_en="Take 30-45 minutes before breakfast",
                    instructions_hi="नाश्ते से 30-45 मिनट पहले लें")],
    )
    await base.mk_lab_report_legacy(
        db, uma, genmed, hosp_g, enc3, panel_en="Thyroid Function (TSH, repeat)", panel_hi="थायरॉयड (टीएसएच, पुनः)",
        days_ago=59, status=LabReportStatus.released,
        items=[("11580-8", "TSH", "टीएसएच", 5.2, "µIU/mL", 0.4, 4.0, "high")],
    )
    li3 = [("Teleconsultation", "टेलीकंसल्टेशन", "consultation", 900),
           ("TSH Test", "टीएसएच जांच", "lab", 400),
           ("Medicines", "दवाइयां", "pharmacy", 240)]
    await base.mk_invoice(
        db, uma, hosp_g, enc3, appt3, invoice_number="INV-2026-3007", days_ago=60,
        status=InvoiceStatus.paid, paid_amount_r=paid_total(li3), payment_method=PaymentMethod.upi,
        line_items=li3,
    )

    # ── Visit 4 (~3.5 weeks ago): headache episode — general medicine ────
    appt4 = await base.mk_past_opd_visit(
        db, uma, genmed, hosp_g, days_ago=25, token_number=9,
        chief_complaint="Recurrent one-sided headache episodes for 2 weeks",
    )
    enc4 = await base.mk_encounter(
        db, uma, genmed, hosp_g, appt4, encounter_type=EncounterType.opd, days_ago=25,
        chief_complaint="Recurrent one-sided headache episodes for 2 weeks",
        full_note="Throbbing unilateral headache with screen-time trigger, no red flags, "
                  "neuro exam normal. Migraine-pattern headache — NSAID + antiemetic at "
                  "onset, sleep hygiene. Note penicillin allergy on file (not relevant here).",
        patient_summary="These look like migraine-type headaches. Take the prescribed tablets "
                        "at the very start of an episode and reduce screen time in the evening.",
        icd10="R51", dx_en="Headache", dx_hi="सिरदर्द",
    )
    await mk_rx(
        db, uma, genmed, hosp_g, enc4, days_ago=25,
        items=[dict(drug_name="Naproxen 250mg", generic_name="Naproxen", dosage="250mg",
                    frequency="At headache onset, max twice daily", duration_days=15, route="oral",
                    with_food=True, instructions_en="Take with food at the first sign of headache",
                    instructions_hi="सिरदर्द शुरू होते ही भोजन के साथ लें"),
               dict(drug_name="Domperidone 10mg", generic_name="Domperidone", dosage="10mg",
                    frequency="With Naproxen if nausea", duration_days=15, route="oral", with_food=False,
                    instructions_en="Take only if you feel nauseous", instructions_hi="केवल मतली होने पर लें")],
    )
    li4 = [("OPD Consultation", "ओपीडी परामर्श", "consultation", 600),
           ("Medicines", "दवाइयां", "pharmacy", 140)]
    await base.mk_invoice(
        db, uma, hosp_g, enc4, appt4, invoice_number="INV-2026-3008", days_ago=25,
        status=InvoiceStatus.paid, paid_amount_r=paid_total(li4), payment_method=PaymentMethod.cash,
        line_items=li4,
    )

    # ── Vitals: intake readings + self-tracking ──────────────────────────
    V = RecordedBy
    vitals = [
        dict(days_ago=150, recorded_by=V.nurse, bp_systolic=112, bp_diastolic=72, heart_rate=74,
             spo2=99, weight_kg=Decimal("61.0"), notes="Annual health-check intake"),
        dict(days_ago=100, recorded_by=V.nurse, bp_systolic=116, bp_diastolic=76, heart_rate=78,
             weight_kg=Decimal("62.5"), notes="Gynecology OPD intake"),
        dict(days_ago=60, recorded_by=V.patient, bp_systolic=114, bp_diastolic=74,
             weight_kg=Decimal("63.0")),
        dict(days_ago=25, recorded_by=V.nurse, bp_systolic=118, bp_diastolic=78, heart_rate=80,
             temperature_c=Decimal("36.8"), notes="OPD intake — headache episode"),
        dict(days_ago=9, recorded_by=V.patient, bp_systolic=112, bp_diastolic=72,
             weight_kg=Decimal("62.0")),
        dict(days_ago=3, recorded_by=V.patient, bp_systolic=110, bp_diastolic=70, heart_rate=72),
    ]
    for v in vitals:
        await base.mk_vital(db, uma, **v)

    await base.mk_health_record(
        db, uma, record_type=RecordType.allergy, title="Penicillin allergy",
        description="Urticaria with amoxicillin (2021). Avoid penicillin-class antibiotics.",
        recorded_by=genmed.id, days_ago=150,
    )
    await base.mk_notification(
        db, uma.user_id, event=NotificationEventType.appointment_reminder,
        title_en="Upcoming Teleconsultation", title_hi="आगामी टेलीकंसल्टेशन",
        msg_en="Reminder: you have an upcoming teleconsultation. Join from the Appointments page.",
        msg_hi="अनुस्मारक: आपका एक टेलीकंसल्टेशन आगामी है। अपॉइंटमेंट पेज से जुड़ें।",
        url="/portal/appointments", days_ago=0,
    )

    # ── Dependent (Ishaan, 10y): full caregiver-visible pediatric loop ───
    appt_i = await base.mk_past_opd_visit(
        db, ishaan, pedi, hosp_p, days_ago=12, token_number=6,
        chief_complaint="Sneezing and itchy, watery eyes for a week",
    )
    enc_i = await base.mk_encounter(
        db, ishaan, pedi, hosp_p, appt_i, encounter_type=EncounterType.opd, days_ago=12,
        chief_complaint="Sneezing and itchy, watery eyes for a week",
        full_note="Boggy nasal turbinates, clear discharge, chest clear — allergic rhinitis, "
                  "likely seasonal. Antihistamine syrup for 2 weeks; dust-avoidance advice.",
        patient_summary="This is a seasonal allergy, not an infection. The syrup will control "
                        "the sneezing; keep him away from dust while playing.",
        icd10="J30.2", dx_en="Other seasonal allergic rhinitis", dx_hi="मौसमी एलर्जिक राइनाइटिस",
    )
    await mk_rx(
        db, ishaan, pedi, hosp_p, enc_i, days_ago=12,
        items=[dict(drug_name="Cetirizine Syrup 5mg/5ml", generic_name="Cetirizine", dosage="5ml",
                    frequency="Once daily at night", duration_days=14, route="oral", with_food=False,
                    instructions_en="Give at bedtime", instructions_hi="रात को सोते समय दें")],
    )
    li_i = [("Pediatric Consultation", "बाल रोग परामर्श", "consultation", 500),
            ("Medicines", "दवाइयां", "pharmacy", 190)]
    await base.mk_invoice(
        db, ishaan, hosp_p, enc_i, appt_i, invoice_number="INV-2026-3009", days_ago=12,
        status=InvoiceStatus.paid, paid_amount_r=paid_total(li_i), payment_method=PaymentMethod.upi,
        line_items=li_i,
    )
    await base.mk_vital(
        db, ishaan, days_ago=12, recorded_by=RecordedBy.nurse,
        heart_rate=92, spo2=99, weight_kg=Decimal("31.0"), temperature_c=Decimal("36.9"),
        notes="Pediatric OPD intake",
    )
    await base.mk_vital(
        db, ananya, days_ago=8, recorded_by=RecordedBy.nurse,
        heart_rate=84, spo2=99, weight_kg=Decimal("46.5"), bp_systolic=108, bp_diastolic=68,
        notes="School health-camp reading",
    )


# ── Orchestration ────────────────────────────────────────────────────────────

async def main() -> None:
    async with AsyncSessionLocal() as db:
        # Baseline: full wipe + the established 5-family demo world.
        await base.clear_patient_domain(db)
        mains = await base.create_main_patients(db)
        families = await base.create_families(db, mains)
        await base.story_shukla(db, mains["Prashant Shukla"], families["Prashant Shukla"][1])
        await base.story_chawla(db, mains["Dinesh Chawla"], families["Dinesh Chawla"][0])
        await base.story_chopra(db, mains["Uma Chopra"], families["Uma Chopra"][0], families["Uma Chopra"][1])
        await base.story_kapoor(db, mains["Shivani Kapoor"], families["Shivani Kapoor"][0])
        await base.story_singh(db, mains["Abhishek Singh"], families["Abhishek Singh"][1])

        # MVP focus: deepen the two presentation profiles to >=5 per feature.
        await deepen_prashant(db, mains["Prashant Shukla"])
        await deepen_uma(
            db, mains["Uma Chopra"],
            families["Uma Chopra"][0], families["Uma Chopra"][1],
        )

        print("\nDone. MVP presentation logins:")
        for pd in base.MAIN_PATIENTS:
            marker = " <-- MVP focus" if pd["mobile"] in ("9140470194", "7388714027") else ""
            print(f"  {pd['full_name']:<20} {pd['mobile']}  password={pd['password']}  (OTP 1234 in dev){marker}")


if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
