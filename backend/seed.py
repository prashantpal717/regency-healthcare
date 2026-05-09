"""
Seed script — run with:  python -m seed   (from backend/)
Or via Makefile:          make seed

Idempotent: clears existing data then re-inserts.
"""

from __future__ import annotations

import asyncio
import sys
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal

# ── Windows console UTF-8 fix ─────────────────────────────────────────────────
if sys.platform == "win32":
    import io
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

# ── Bootstrap path so app imports resolve ─────────────────────────────────────
import os

sys.path.insert(0, os.path.dirname(__file__))

from sqlalchemy import delete, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import AsyncSessionLocal, engine
from app.models.appointment import Appointment, AppointmentStatus, AppointmentType
from app.models.consent import Consent
from app.models.doctor import Doctor
from app.models.hospital import Hospital
from app.models.medication import Medication, MedicationStatus
from app.models.operations_metric import AIAlert, AlertLevel, DepartmentLoad, OperationsMetric, TrendDirection
from app.models.patient import Gender, Patient, Vital
from app.models.record import HealthRecord, RecordType
from app.models.report import Report, ReportStatus
from app.models.slot import Slot
from app.models.specialty import Specialty
from app.models.user import User, UserRole


# ── Helpers ───────────────────────────────────────────────────────────────────

def d(offset: int = 0) -> date:
    return date.today() + timedelta(days=offset)


def t(h: int, m: int = 0) -> time:
    return time(h, m)


def dt(days_ago: int = 0) -> datetime:
    return datetime.now(timezone.utc) - timedelta(days=days_ago)


# ── Seed data definitions ─────────────────────────────────────────────────────

HOSPITALS = [
    dict(
        name_en="Regency Hospital Kanpur",
        name_hi="रीजेंसी अस्पताल कानपुर",
        slug="regency-kanpur",
        city="Kanpur",
        address_en="117/H-1/291, Swaroop Nagar, Kanpur, UP 208002",
        address_hi="117/H-1/291, स्वरूप नगर, कानपुर, UP 208002",
        phone="0512-4040000",
        emergency_phone="9228052805",
        lat=Decimal("26.4499"),
        lng=Decimal("80.3319"),
        total_beds=350,
        icu_beds=40,
        nabh_accredited=True,
        established_year=1995,
    ),
    dict(
        name_en="Regency Hospital Lucknow",
        name_hi="रीजेंसी अस्पताल लखनऊ",
        slug="regency-lucknow",
        city="Lucknow",
        address_en="C-76, Sector C, Mahanagar, Lucknow, UP 226006",
        address_hi="C-76, सेक्टर C, महानगर, लखनऊ, UP 226006",
        phone="0522-4040000",
        emergency_phone="9228052805",
        lat=Decimal("26.8467"),
        lng=Decimal("80.9462"),
        total_beds=250,
        icu_beds=30,
        nabh_accredited=True,
        established_year=2003,
    ),
    dict(
        name_en="Regency Hospital Gorakhpur",
        name_hi="रीजेंसी अस्पताल गोरखपुर",
        slug="regency-gorakhpur",
        city="Gorakhpur",
        address_en="Medical College Rd, Gorakhpur, UP 273013",
        address_hi="मेडिकल कॉलेज रोड, गोरखपुर, UP 273013",
        phone="0551-4040000",
        emergency_phone="9228052805",
        lat=Decimal("26.7606"),
        lng=Decimal("83.3732"),
        total_beds=180,
        icu_beds=20,
        nabh_accredited=False,
        established_year=2010,
    ),
]

SPECIALTIES = [
    dict(name_en="Cardiology", name_hi="हृदय रोग", slug="cardiology", icon_name="heart", sort_order=1,
         description_en="Expert care for heart conditions, including ECG, Echo, and Angioplasty.",
         description_hi="हृदय रोगों के लिए विशेषज्ञ देखभाल — ECG, Echo और Angioplasty सहित।"),
    dict(name_en="Neurology", name_hi="तंत्रिका विज्ञान", slug="neurology", icon_name="brain", sort_order=2,
         description_en="Comprehensive neurological care for stroke, epilepsy, and migraine.",
         description_hi="स्ट्रोक, मिर्गी और माइग्रेन के लिए व्यापक न्यूरोलॉजिकल देखभाल।"),
    dict(name_en="Orthopedics", name_hi="हड्डी रोग", slug="orthopedics", icon_name="bone", sort_order=3,
         description_en="Joint replacement, fracture care, and sports medicine.",
         description_hi="जोड़ प्रत्यारोपण, फ्रैक्चर देखभाल और स्पोर्ट्स मेडिसिन।"),
    dict(name_en="Gastroenterology", name_hi="जठरांत्र विज्ञान", slug="gastroenterology", icon_name="activity", sort_order=4,
         description_en="Endoscopy, liver disease management, and GI surgery.",
         description_hi="एंडोस्कोपी, लिवर रोग प्रबंधन और GI सर्जरी।"),
    dict(name_en="Pulmonology", name_hi="फेफड़ा रोग", slug="pulmonology", icon_name="wind", sort_order=5,
         description_en="COPD, asthma, and respiratory infection management.",
         description_hi="COPD, अस्थमा और श्वसन संक्रमण प्रबंधन।"),
    dict(name_en="Endocrinology", name_hi="अंतःस्रावी विज्ञान", slug="endocrinology", icon_name="droplet", sort_order=6,
         description_en="Diabetes, thyroid disorders, and hormonal imbalances.",
         description_hi="मधुमेह, थायरॉइड विकार और हार्मोनल असंतुलन।"),
    dict(name_en="Nephrology", name_hi="वृक्क विज्ञान", slug="nephrology", icon_name="filter", sort_order=7,
         description_en="Kidney disease, dialysis, and transplant support.",
         description_hi="किडनी रोग, डायलिसिस और प्रत्यारोपण सहायता।"),
    dict(name_en="Oncology", name_hi="कैंसर विज्ञान", slug="oncology", icon_name="zap", sort_order=8,
         description_en="Chemotherapy, radiation therapy, and cancer surgery.",
         description_hi="कीमोथेरेपी, विकिरण चिकित्सा और कैंसर सर्जरी।"),
    dict(name_en="Gynecology", name_hi="स्त्री रोग", slug="gynecology", icon_name="users", sort_order=9,
         description_en="Women's health, obstetrics, and reproductive medicine.",
         description_hi="महिलाओं का स्वास्थ्य, प्रसूति और प्रजनन चिकित्सा।"),
    dict(name_en="Pediatrics", name_hi="बाल रोग", slug="pediatrics", icon_name="baby", sort_order=10,
         description_en="Child health, vaccinations, and newborn care.",
         description_hi="बच्चों का स्वास्थ्य, टीकाकरण और नवजात शिशु देखभाल।"),
    dict(name_en="General Medicine", name_hi="सामान्य चिकित्सा", slug="general-medicine", icon_name="stethoscope", sort_order=11,
         description_en="Primary care, fever, infections, and preventive health.",
         description_hi="प्राथमिक देखभाल, बुखार, संक्रमण और निवारक स्वास्थ्य।"),
    dict(name_en="Emergency Medicine", name_hi="आपातकालीन चिकित्सा", slug="emergency", icon_name="alert-circle", sort_order=12,
         description_en="24/7 emergency and trauma care.",
         description_hi="24/7 आपातकालीन और ट्रॉमा देखभाल।"),
]

# (full_name, qualification, experience, bio_en, photo_initials, fee, days, languages, rating, reviews, specialty_slug, hospital_slug)
DOCTORS_DATA = [
    # Cardiology
    ("Dr. Rajesh Sharma", "MD, DM (Cardiology)", 18, "Senior interventional cardiologist with expertise in primary PCI and complex coronary interventions.",
     "RS", 800, ["Mon", "Wed", "Fri"], ["Hindi", "English"], Decimal("4.8"), 312, "cardiology", "regency-kanpur"),
    ("Dr. Priya Agarwal", "MBBS, MD, DM (Cardiology)", 12, "Specialist in non-invasive cardiac imaging and heart failure management.",
     "PA", 700, ["Tue", "Thu", "Sat"], ["Hindi", "English"], Decimal("4.7"), 228, "cardiology", "regency-lucknow"),
    ("Dr. Suresh Mishra", "MD, DM (Cardiology)", 15, "Expert in arrhythmia management and cardiac electrophysiology.",
     "SM", 750, ["Mon", "Tue", "Thu"], ["Hindi", "English"], Decimal("4.6"), 189, "cardiology", "regency-gorakhpur"),

    # Neurology
    ("Dr. Anita Verma", "MBBS, MD, DM (Neurology)", 14, "Specialist in stroke management, epilepsy, and movement disorders.",
     "AV", 900, ["Mon", "Wed", "Fri"], ["Hindi", "English"], Decimal("4.9"), 401, "neurology", "regency-kanpur"),
    ("Dr. Vikram Singh", "MD, DM (Neurology), MRCP", 20, "Expert neurologist with sub-specialization in neuromuscular diseases.",
     "VS", 1000, ["Tue", "Thu"], ["Hindi", "English", "Urdu"], Decimal("4.8"), 356, "neurology", "regency-lucknow"),

    # Orthopedics
    ("Dr. Ramesh Gupta", "MS (Ortho), MCh (Joint Replacement)", 16, "Joint replacement surgeon with over 2000 successful knee and hip replacements.",
     "RG", 750, ["Mon", "Tue", "Wed", "Thu", "Fri"], ["Hindi", "English"], Decimal("4.7"), 287, "orthopedics", "regency-kanpur"),
    ("Dr. Sunita Yadav", "MS (Ortho), FRCS", 11, "Sports medicine and arthroscopic surgery specialist.",
     "SY", 700, ["Mon", "Wed", "Fri"], ["Hindi", "English"], Decimal("4.6"), 195, "orthopedics", "regency-lucknow"),
    ("Dr. Anil Kumar Tiwari", "MS (Ortho)", 9, "Spine surgeon and trauma specialist.",
     "AK", 650, ["Tue", "Thu", "Sat"], ["Hindi", "English"], Decimal("4.5"), 143, "orthopedics", "regency-gorakhpur"),

    # Gastroenterology
    ("Dr. Meena Saxena", "MD, DM (Gastroenterology)", 13, "Therapeutic endoscopist with expertise in ERCP and EUS.",
     "MS", 850, ["Mon", "Wed", "Fri"], ["Hindi", "English"], Decimal("4.7"), 212, "gastroenterology", "regency-kanpur"),
    ("Dr. Deepak Pandey", "MD, DM (Gastroenterology)", 10, "Specialist in inflammatory bowel disease and liver disorders.",
     "DP", 800, ["Tue", "Thu", "Sat"], ["Hindi", "English"], Decimal("4.6"), 178, "gastroenterology", "regency-lucknow"),

    # Pulmonology
    ("Dr. Kavita Dubey", "MD (Pulmonology), FCCP", 12, "Interventional pulmonologist specializing in bronchoscopy and sleep disorders.",
     "KD", 750, ["Mon", "Tue", "Thu"], ["Hindi", "English"], Decimal("4.8"), 234, "pulmonology", "regency-kanpur"),

    # Endocrinology
    ("Dr. Sanjay Srivastava", "MD, DM (Endocrinology)", 15, "Expert in diabetes management, thyroid disorders, and metabolic syndrome.",
     "SS", 800, ["Mon", "Wed", "Fri"], ["Hindi", "English"], Decimal("4.7"), 298, "endocrinology", "regency-kanpur"),
    ("Dr. Rekha Patel", "MD, DM (Endocrinology)", 8, "Specialist in PCOS, infertility, and hormonal disorders.",
     "RP", 700, ["Tue", "Thu", "Sat"], ["Hindi", "English", "Gujarati"], Decimal("4.6"), 156, "endocrinology", "regency-lucknow"),

    # Nephrology
    ("Dr. Mahesh Joshi", "MD, DM (Nephrology)", 17, "Expert in chronic kidney disease management and peritoneal dialysis.",
     "MJ", 850, ["Mon", "Wed", "Fri"], ["Hindi", "English"], Decimal("4.8"), 267, "nephrology", "regency-kanpur"),

    # Oncology
    ("Dr. Pooja Shukla", "MD, DM (Medical Oncology)", 14, "Medical oncologist specializing in breast, lung, and GI cancers.",
     "PS", 1200, ["Mon", "Tue", "Thu"], ["Hindi", "English"], Decimal("4.9"), 389, "oncology", "regency-kanpur"),
    ("Dr. Alok Tripathi", "MS, MCh (Surgical Oncology)", 19, "Surgical oncologist with expertise in laparoscopic and robotic cancer surgery.",
     "AT", 1500, ["Wed", "Fri"], ["Hindi", "English"], Decimal("4.8"), 312, "oncology", "regency-lucknow"),

    # Gynecology
    ("Dr. Shobha Kumari", "MS (Obs & Gynae), FMAS", 15, "Expert in high-risk obstetrics, laparoscopic gynecology, and infertility.",
     "SK", 700, ["Mon", "Wed", "Fri"], ["Hindi", "English"], Decimal("4.8"), 445, "gynecology", "regency-kanpur"),
    ("Dr. Nandini Chauhan", "MS (Gynae), DNB", 9, "Specialist in minimally invasive gynecological procedures.",
     "NC", 600, ["Tue", "Thu", "Sat"], ["Hindi", "English"], Decimal("4.6"), 198, "gynecology", "regency-lucknow"),

    # Pediatrics
    ("Dr. Rohit Bajpai", "MD (Pediatrics), DCH", 12, "Neonatologist and pediatric intensivist.",
     "RB", 600, ["Mon", "Tue", "Wed", "Thu", "Fri"], ["Hindi", "English"], Decimal("4.7"), 334, "pediatrics", "regency-kanpur"),

    # General Medicine
    ("Dr. Geeta Rastogi", "MBBS, MD (General Medicine)", 10, "Primary care physician with interest in preventive medicine and chronic disease management.",
     "GR", 500, ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat"], ["Hindi", "English"], Decimal("4.5"), 521, "general-medicine", "regency-gorakhpur"),
    ("Dr. Harish Awasthi", "MBBS, MD (Internal Medicine)", 13, "Internist specializing in multi-system disorders and complex cases.",
     "HA", 550, ["Mon", "Wed", "Fri"], ["Hindi", "English"], Decimal("4.6"), 289, "general-medicine", "regency-lucknow"),
]

PATIENTS_DATA = [
    dict(
        mobile="9876543210",
        full_name="Ramesh Verma",
        dob=date(1968, 5, 14),
        gender=Gender.male,
        blood_group="B+",
        conditions=["Hypertension", "Type 2 Diabetes"],
        allergies=["Penicillin"],
        ai_health_score=62,
        ai_score_delta=-3,
        vitals=dict(bp_systolic=148, bp_diastolic=92, blood_sugar=186, heart_rate=78, spo2=97, weight_kg=Decimal("82.5")),
    ),
    dict(
        mobile="9876543211",
        full_name="Sunita Gupta",
        dob=date(1975, 11, 3),
        gender=Gender.female,
        blood_group="A+",
        conditions=["Hypothyroidism", "Anemia"],
        allergies=["Sulfa drugs"],
        ai_health_score=74,
        ai_score_delta=+5,
        vitals=dict(bp_systolic=118, bp_diastolic=76, blood_sugar=92, heart_rate=72, spo2=99, weight_kg=Decimal("58.0")),
    ),
    dict(
        mobile="9876543212",
        full_name="Mohan Lal Sharma",
        dob=date(1955, 8, 20),
        gender=Gender.male,
        blood_group="O+",
        conditions=["Coronary Artery Disease", "COPD", "Type 2 Diabetes"],
        allergies=["Aspirin", "NSAIDs"],
        ai_health_score=48,
        ai_score_delta=-8,
        vitals=dict(bp_systolic=162, bp_diastolic=98, blood_sugar=228, heart_rate=88, spo2=94, weight_kg=Decimal("76.0")),
    ),
    dict(
        mobile="9876543213",
        full_name="Priya Singh",
        dob=date(1990, 3, 15),
        gender=Gender.female,
        blood_group="AB+",
        conditions=["PCOS", "Vitamin D Deficiency"],
        allergies=[],
        ai_health_score=82,
        ai_score_delta=+2,
        vitals=dict(bp_systolic=112, bp_diastolic=70, blood_sugar=88, heart_rate=68, spo2=99, weight_kg=Decimal("63.5")),
    ),
    dict(
        mobile="9876543214",
        full_name="Kavya Agarwal",
        dob=date(1985, 7, 28),
        gender=Gender.female,
        blood_group="B-",
        conditions=["Migraine", "Anxiety"],
        allergies=["Codeine"],
        ai_health_score=71,
        ai_score_delta=0,
        vitals=dict(bp_systolic=124, bp_diastolic=80, blood_sugar=96, heart_rate=74, spo2=98, weight_kg=Decimal("55.0")),
    ),
]


async def clear_tables(db: AsyncSession) -> None:
    # Delete in reverse dependency order
    tables = [
        "ai_alerts", "department_loads", "operations_metrics",
        "soap_notes", "reports", "health_records",
        "medications", "appointments", "slots",
        "vitals", "consents", "audit_logs",
        "grievance_tickets", "patients", "doctors",
        "specialties", "hospitals", "users",
    ]
    for t in tables:
        await db.execute(text(f"DELETE FROM {t}"))
    await db.commit()
    print("✓ Cleared existing data")


async def seed_hospitals(db: AsyncSession) -> dict[str, Hospital]:
    hospitals = {}
    for h in HOSPITALS:
        obj = Hospital(**h)
        db.add(obj)
        await db.flush()
        hospitals[h["slug"]] = obj
    print(f"✓ Seeded {len(hospitals)} hospitals")
    return hospitals


async def seed_specialties(db: AsyncSession) -> dict[str, Specialty]:
    specs = {}
    for s in SPECIALTIES:
        obj = Specialty(**s)
        db.add(obj)
        await db.flush()
        specs[s["slug"]] = obj
    print(f"✓ Seeded {len(specs)} specialties")
    return specs


async def seed_doctors(
    db: AsyncSession,
    specs: dict[str, Specialty],
    hospitals: dict[str, Hospital],
) -> list[Doctor]:
    doctors = []
    for row in DOCTORS_DATA:
        name, qual, exp, bio, initials, fee, days, langs, rating, reviews, spec_slug, hosp_slug = row
        doc = Doctor(
            specialty_id=specs[spec_slug].id,
            hospital_id=hospitals[hosp_slug].id,
            full_name=name,
            qualification=qual,
            experience_years=exp,
            bio_en=bio,
            bio_hi=None,
            photo_initials=initials,
            consultation_fee_inr=fee,
            available_days=days,
            languages=langs,
            rating=rating,
            total_reviews=reviews,
            is_active=True,
        )
        db.add(doc)
        await db.flush()
        doctors.append(doc)
    print(f"✓ Seeded {len(doctors)} doctors")
    return doctors


async def seed_slots(db: AsyncSession, doctors: list[Doctor]) -> list[Slot]:
    slots: list[Slot] = []
    slot_times = [
        (t(9, 0), t(9, 30)),
        (t(9, 30), t(10, 0)),
        (t(10, 0), t(10, 30)),
        (t(10, 30), t(11, 0)),
        (t(11, 0), t(11, 30)),
        (t(14, 0), t(14, 30)),
        (t(14, 30), t(15, 0)),
        (t(15, 0), t(15, 30)),
        (t(15, 30), t(16, 0)),
        (t(16, 0), t(16, 30)),
    ]
    day_names = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

    for doc in doctors:
        for offset in range(14):
            slot_date = d(offset)
            weekday = day_names[slot_date.weekday()]
            if weekday not in (doc.available_days or []):
                continue
            for start, end in slot_times:
                slot = Slot(
                    doctor_id=doc.id,
                    date=slot_date,
                    start_time=start,
                    end_time=end,
                    is_booked=False,
                )
                db.add(slot)
                slots.append(slot)
    await db.flush()
    print(f"✓ Seeded {len(slots)} slots (14-day window)")
    return slots


async def seed_patients(db: AsyncSession) -> list[Patient]:
    patients = []
    for pd in PATIENTS_DATA:
        user = User(mobile=pd["mobile"], role=UserRole.patient, is_active=True)
        db.add(user)
        await db.flush()

        patient = Patient(
            user_id=user.id,
            full_name=pd["full_name"],
            date_of_birth=pd["dob"],
            gender=pd["gender"],
            blood_group=pd["blood_group"],
            conditions=pd["conditions"],
            allergies=pd["allergies"],
            ai_health_score=pd["ai_health_score"],
            ai_score_delta=pd["ai_score_delta"],
            ai_score_updated_at=dt(1),
        )
        db.add(patient)
        await db.flush()

        v = pd["vitals"]
        vital = Vital(
            patient_id=patient.id,
            recorded_at=dt(0),
            bp_systolic=v.get("bp_systolic"),
            bp_diastolic=v.get("bp_diastolic"),
            blood_sugar=v.get("blood_sugar"),
            heart_rate=v.get("heart_rate"),
            spo2=v.get("spo2"),
            weight_kg=v.get("weight_kg"),
        )
        db.add(vital)

        # Consent
        consent = Consent(
            patient_id=patient.id,
            purpose="medical_care",
            version="1.0",
            granted_at=dt(30),
            ip_address="127.0.0.1",
        )
        db.add(consent)

        patients.append(patient)
    print(f"✓ Seeded {len(patients)} patients with vitals and consents")
    return patients


async def seed_appointments_and_medications(
    db: AsyncSession,
    patients: list[Patient],
    doctors: list[Doctor],
    slots: list[Slot],
) -> None:
    # Build slot lookup: doctor_id → list of free slots
    from collections import defaultdict
    slot_map: dict = defaultdict(list)
    for s in slots:
        if not s.is_booked:
            slot_map[s.doctor_id].append(s)

    def next_free_slot(doctor: Doctor) -> Slot | None:
        avail = slot_map.get(doctor.id, [])
        for s in avail:
            if not s.is_booked:
                return s
        return None

    # Patient 0 (Ramesh) — cardiologist + endocrinologist
    cardio = next((d for d in doctors if d.full_name == "Dr. Rajesh Sharma"), None)
    endo = next((d for d in doctors if d.full_name == "Dr. Sanjay Srivastava"), None)

    if cardio and (slot := next_free_slot(cardio)):
        appt = Appointment(
            patient_id=patients[0].id,
            doctor_id=cardio.id,
            slot_id=slot.id,
            hospital_id=cardio.hospital_id,
            type=AppointmentType.opd,
            status=AppointmentStatus.confirmed,
            chief_complaint="Chest discomfort and breathlessness on exertion",
            appointment_date=slot.date,
            appointment_time=slot.start_time,
        )
        db.add(appt)
        await db.flush()
        slot.is_booked = True
        slot.appointment_id = appt.id

    if endo and (slot := next_free_slot(endo)):
        appt = Appointment(
            patient_id=patients[0].id,
            doctor_id=endo.id,
            slot_id=slot.id,
            hospital_id=endo.hospital_id,
            type=AppointmentType.opd,
            status=AppointmentStatus.confirmed,
            chief_complaint="Uncontrolled blood sugar",
            appointment_date=slot.date,
            appointment_time=slot.start_time,
        )
        db.add(appt)
        await db.flush()
        slot.is_booked = True
        slot.appointment_id = appt.id

    # Medications for patient 0
    db.add(Medication(
        patient_id=patients[0].id,
        prescribed_by=cardio.id if cardio else None,
        name="Metoprolol Succinate",
        generic_name="Metoprolol",
        dose="50mg",
        frequency="Once daily (morning)",
        with_food=True,
        status=MedicationStatus.active,
        refill_due=True,
        prescribed_at=d(-30),
        valid_until=d(60),
    ))
    db.add(Medication(
        patient_id=patients[0].id,
        prescribed_by=endo.id if endo else None,
        name="Metformin",
        generic_name="Metformin HCl",
        dose="500mg",
        frequency="Twice daily (with meals)",
        with_food=True,
        status=MedicationStatus.active,
        refill_due=False,
        prescribed_at=d(-60),
        valid_until=d(90),
    ))
    db.add(Medication(
        patient_id=patients[0].id,
        prescribed_by=cardio.id if cardio else None,
        name="Amlodipine",
        generic_name="Amlodipine Besylate",
        dose="5mg",
        frequency="Once daily",
        with_food=False,
        status=MedicationStatus.active,
        refill_due=False,
        prescribed_at=d(-30),
        valid_until=d(60),
    ))

    # Patient 1 (Sunita)
    db.add(Medication(
        patient_id=patients[1].id,
        prescribed_by=None,
        name="Levothyroxine",
        generic_name="Thyroxine",
        dose="50mcg",
        frequency="Once daily (empty stomach)",
        with_food=False,
        status=MedicationStatus.active,
        refill_due=False,
        prescribed_at=d(-90),
        valid_until=d(90),
    ))
    db.add(Medication(
        patient_id=patients[1].id,
        prescribed_by=None,
        name="Ferrous Sulphate",
        generic_name="Iron Supplement",
        dose="200mg",
        frequency="Once daily",
        with_food=True,
        status=MedicationStatus.active,
        refill_due=False,
        prescribed_at=d(-45),
        valid_until=d(45),
    ))

    # Patient 2 (Mohan) — cardio appointment (past/completed)
    if cardio and slots:
        past_slots = [s for s in slots if s.doctor_id == cardio.id and not s.is_booked]
        if past_slots:
            slot = past_slots[0]
            past_date = d(-7)
            appt = Appointment(
                patient_id=patients[2].id,
                doctor_id=cardio.id,
                slot_id=slot.id,
                hospital_id=cardio.hospital_id,
                type=AppointmentType.opd,
                status=AppointmentStatus.completed,
                chief_complaint="Severe chest pain and shortness of breath",
                appointment_date=past_date,
                appointment_time=slot.start_time,
                notes="Patient presented with unstable angina. Started on dual antiplatelet therapy.",
            )
            db.add(appt)
            await db.flush()
            slot.is_booked = True
            slot.appointment_id = appt.id

    db.add(Medication(
        patient_id=patients[2].id,
        prescribed_by=cardio.id if cardio else None,
        name="Aspirin",
        generic_name="Acetylsalicylic Acid",
        dose="75mg",
        frequency="Once daily",
        with_food=True,
        status=MedicationStatus.active,
        refill_due=False,
        prescribed_at=d(-7),
        valid_until=d(83),
    ))
    db.add(Medication(
        patient_id=patients[2].id,
        prescribed_by=cardio.id if cardio else None,
        name="Clopidogrel",
        generic_name="Clopidogrel Bisulfate",
        dose="75mg",
        frequency="Once daily",
        with_food=False,
        status=MedicationStatus.active,
        refill_due=True,
        prescribed_at=d(-7),
        valid_until=d(353),
    ))

    # Health records for patient 2
    db.add(HealthRecord(
        patient_id=patients[2].id,
        record_type=RecordType.diagnosis,
        title="Coronary Artery Disease (CAD)",
        description="Severe three-vessel coronary artery disease. Left main disease. LVEF 40%.",
        recorded_by=cardio.id if cardio else None,
        recorded_date=d(-90),
    ))
    db.add(HealthRecord(
        patient_id=patients[2].id,
        record_type=RecordType.procedure,
        title="Coronary Angiography",
        description="Right femoral approach. LAD 80% stenosis, RCA 70% stenosis, LCx 60% stenosis.",
        recorded_by=cardio.id if cardio else None,
        recorded_date=d(-90),
    ))

    # Patient 3 (Priya) — gynecology appointment
    gynae = next((d for d in doctors if d.full_name == "Dr. Shobha Kumari"), None)
    if gynae and (slot := next_free_slot(gynae)):
        appt = Appointment(
            patient_id=patients[3].id,
            doctor_id=gynae.id,
            slot_id=slot.id,
            hospital_id=gynae.hospital_id,
            type=AppointmentType.opd,
            status=AppointmentStatus.confirmed,
            chief_complaint="Irregular menstrual cycle and weight gain",
            appointment_date=slot.date,
            appointment_time=slot.start_time,
        )
        db.add(appt)
        await db.flush()
        slot.is_booked = True
        slot.appointment_id = appt.id

    # Patient 4 (Kavya) — neurology
    neuro = next((d for d in doctors if d.full_name == "Dr. Anita Verma"), None)
    if neuro and (slot := next_free_slot(neuro)):
        appt = Appointment(
            patient_id=patients[4].id,
            doctor_id=neuro.id,
            slot_id=slot.id,
            hospital_id=neuro.hospital_id,
            type=AppointmentType.opd,
            status=AppointmentStatus.confirmed,
            chief_complaint="Recurring severe headache with nausea and photophobia",
            appointment_date=slot.date,
            appointment_time=slot.start_time,
        )
        db.add(appt)
        await db.flush()
        slot.is_booked = True
        slot.appointment_id = appt.id

    await db.flush()
    print("✓ Seeded appointments, medications, and health records")


async def seed_operations(
    db: AsyncSession, hospitals: dict[str, Hospital]
) -> None:
    metric_templates = [
        ("bed_occupancy", "Beds", "%", 82, 100, TrendDirection.up, Decimal("2.5"), AlertLevel.warn),
        ("icu_occupancy", "ICU Beds", "%", 75, 100, TrendDirection.stable, Decimal("0.0"), AlertLevel.ok),
        ("opd_today", "OPD Today", "patients", 145, None, TrendDirection.up, Decimal("12.0"), AlertLevel.ok),
        ("surgery_today", "Surgeries Today", "cases", 8, None, TrendDirection.stable, Decimal("0.0"), AlertLevel.ok),
        ("avg_wait_time", "Avg OPD Wait", "min", 38, None, TrendDirection.up, Decimal("5.0"), AlertLevel.warn),
        ("er_load", "ER Load", "%", 68, 100, TrendDirection.down, Decimal("-3.0"), AlertLevel.ok),
    ]

    dept_templates = [
        ("Cardiology", 88),
        ("Neurology", 72),
        ("Orthopedics", 65),
        ("General Medicine", 90),
        ("Emergency", 78),
        ("Oncology", 55),
        ("Gynecology", 80),
    ]

    alert_templates = [
        (AlertLevel.warn, "High Bed Occupancy", "Bed occupancy at 82%. Consider discharge reviews.", "Review eligible patients for early discharge."),
        (AlertLevel.ok, "OPD Running Smoothly", "Average wait time within acceptable range.", None),
    ]

    for hosp in hospitals.values():
        for mt, disp, unit, val, tot, trend, tval, level in metric_templates:
            db.add(OperationsMetric(
                hospital_id=hosp.id,
                metric_type=mt,
                value_current=Decimal(str(val)),
                value_total=Decimal(str(tot)) if tot else None,
                unit=unit,
                trend_direction=trend,
                trend_value=tval,
                alert_level=level,
            ))

        for dept, load in dept_templates:
            db.add(DepartmentLoad(
                hospital_id=hosp.id,
                department_name=dept,
                load_percent=load,
            ))

        for level, title, desc, action in alert_templates:
            db.add(AIAlert(
                hospital_id=hosp.id,
                alert_level=level,
                title=title,
                description=desc,
                action_required=action,
                is_active=True,
            ))

    await db.flush()
    print(f"✓ Seeded operations metrics, department loads, and alerts for {len(hospitals)} hospitals")


async def main() -> None:
    print("\n" + "=" * 60)
    print("  Regency Healthcare — Seed Script")
    print("=" * 60 + "\n")

    async with AsyncSessionLocal() as db:
        print("Clearing existing data...")
        await clear_tables(db)

        print("\nSeeding reference data...")
        hospitals = await seed_hospitals(db)
        specs = await seed_specialties(db)

        print("\nSeeding doctors and slots...")
        doctors = await seed_doctors(db, specs, hospitals)
        slots = await seed_slots(db, doctors)

        print("\nSeeding patients...")
        patients = await seed_patients(db)

        print("\nSeeding appointments and clinical data...")
        await seed_appointments_and_medications(db, patients, doctors, slots)

        print("\nSeeding operations data...")
        await seed_operations(db, hospitals)

        await db.commit()
        print("\n✓ All data committed to database")

    print("\nSyncing doctors to Meilisearch...")
    async with AsyncSessionLocal() as db:
        try:
            from app.services.search_service import sync_doctors_to_search
            await sync_doctors_to_search(db)
        except Exception as exc:
            print(f"  ⚠ Meilisearch sync skipped: {exc}")

    print("\n" + "=" * 60)
    print("  Seed complete!")
    print("  Demo OTP for any mobile: 1234")
    print("  Demo patients:")
    for pd in PATIENTS_DATA:
        print(f"    {pd['mobile']}  →  {pd['full_name']}")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    asyncio.run(main())
