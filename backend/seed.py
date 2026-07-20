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

import sqlalchemy as sa
from sqlalchemy import delete, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import AsyncSessionLocal, engine
from app.models.appointment import Appointment, AppointmentStatus, AppointmentType
from app.models.consent import Consent
from app.models.doctor import Doctor
from app.models.hospital import Hospital
from app.models.medication import Medication, MedicationStatus
from app.models.operations_metric import AIAlert, AlertLevel, DepartmentLoad, OperationsMetric, TrendDirection
from app.models.patient import Gender, Patient, RecordedBy, Vital
from app.models.record import HealthRecord, RecordType
from app.models.report import Report, ReportStatus
from app.models.slot import Slot
from app.models.specialty import Specialty
from app.models.user import User, UserRole
# M19.9 P2A — dual-mode scheduling
from app.models.doctor_availability import DoctorAvailability, AvailabilityMode
from app.models.doctor_analytics import DoctorAnalytics
from app.models.opd_session import OpdSession, OpdSessionStatus
from app.services.auth_service import hash_password
from app.models.employee import (
    Department,
    Designation,
    Employee,
    EmployeeLicense,
    EmploymentType,
    EmployeeStatus,
    LicenseStatus,
    LicenseType,
)
from app.models.attendance import (
    AttendanceRecord,
    AttendanceSource,
    AttendanceStatus,
    Shift,
    ShiftAssignment,
)
from app.models.leave import LeaveBalance, LeaveRequest, LeaveRequestStatus, LeaveType
from app.models.payroll import (
    CalcType,
    ComponentType,
    SalaryComponent,
    SalaryStructure,
)
from app.models.statutory import Statute, StatutoryConfig
from app.models.credentialing import (
    ClinicalPrivilege,
    CredentialingRecord,
    CredentialingStatus,
    GrantStatus,
    PrivilegeCategory,
    PrivilegeGrant,
)
from app.models.rostering import StaffingRequirement
from app.models.duty import CmeCategory, CmeRecord, OnCallAssignment, OnCallRole
from app.models.locum import LocumEngagement, LocumSession, LocumStatus, RateBasis
from app.services import payroll_service
from app.schemas.payroll import PayrollRunRequest

# Default password baked into every seeded patient. Documented to the user
# on the login screen; safe because seed data is never used in production.
DEFAULT_PATIENT_PASSWORD = "1234"
_DEFAULT_PASSWORD_HASH = hash_password(DEFAULT_PATIENT_PASSWORD)
from app.models.encounter import Encounter, EncounterStatus, EncounterType, ConsultationNote, Diagnosis
from app.models.ipd import (
    Ward, Bed, Admission, WardType, BedStatus, AdmissionStatus, DischargeType,
    AdmissionType, AdmissionSource, PayerMode,
)
from app.models.nursing import (
    NursingTask, NursingTaskType, TaskPriority, NursingTaskStatus,
    CarePlanItem, CarePlanCategory, CarePlanStatus,
    IntakeOutputEvent, IOKind,
    ClinicalEscalation, EscalationSeverity, EscalationStatus,
)
from app.models.lab_report import LabReport, LabReportStatus, LabResultItem, LabResultStatus, LabReportSummary
from app.models.prescription import (
    Prescription, PrescriptionStatus, PrescriptionItem,
    PrescriptionFulfillment, FulfillmentStatus,
)
from app.models.invoice import Invoice, InvoiceStatus, InvoiceLineItem, LineItemCategory, Payment, PaymentMethod
from app.services.billing.money import to_paise
from app.models.notification import Notification, NotificationEventType, NotificationChannel, NotificationStatus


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
        mobile="7986125870",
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

# ── IPD-only patient pool ───────────────────────────────────────────────────
# Lightweight patients used purely to fill wards/beds across all 3 hospitals
# in ``seed_ipd`` — no ``User``/login, no vitals/consent at seed time (the
# admit loop adds its own nurse-recorded vitals for whoever is admitted).
# (full_name, dob, gender, blood_group, conditions)
IPD_EXTRA_PATIENTS_DATA = [
    ("Anil Chaturvedi", date(1962, 2, 11), Gender.male, "O+", ["Hypertension"]),
    ("Rekha Bhatnagar", date(1979, 6, 23), Gender.female, "B+", ["Type 2 Diabetes"]),
    ("Suresh Pandey", date(1958, 9, 4), Gender.male, "A+", ["Coronary Artery Disease"]),
    ("Meera Tiwari", date(1988, 12, 30), Gender.female, "AB-", []),
    ("Om Prakash Yadav", date(1970, 4, 17), Gender.male, "B-", ["COPD"]),
    ("Kiran Devi", date(1965, 8, 9), Gender.female, "O-", ["Hypertension", "Osteoarthritis"]),
    ("Vinod Kumar Srivastava", date(1982, 1, 25), Gender.male, "A-", []),
    ("Shalini Chauhan", date(1994, 5, 6), Gender.female, "B+", ["Anemia"]),
    ("Devendra Nath Mishra", date(1954, 11, 14), Gender.male, "O+", ["Chronic Kidney Disease"]),
    ("Poonam Rawat", date(1976, 3, 2), Gender.female, "A+", ["Hypothyroidism"]),
    ("Ashok Kumar Dwivedi", date(1968, 7, 19), Gender.male, "AB+", ["Type 2 Diabetes", "Hypertension"]),
    ("Nirmala Devi", date(1960, 10, 28), Gender.female, "B+", ["Osteoporosis"]),
    ("Rajendra Prasad Tripathi", date(1973, 2, 8), Gender.male, "O+", []),
    ("Sarita Singh", date(1985, 9, 21), Gender.female, "A-", ["Migraine"]),
    ("Manoj Kumar Yadav", date(1991, 6, 13), Gender.male, "B+", []),
    ("Usha Rani", date(1957, 12, 5), Gender.female, "O+", ["Hypertension", "Cataract"]),
    ("Brijesh Kumar Awasthi", date(1980, 4, 30), Gender.male, "A+", ["Asthma"]),
    ("Geeta Devi Maurya", date(1969, 8, 16), Gender.female, "B-", ["Type 2 Diabetes"]),
    ("Ram Naresh Chaudhary", date(1951, 5, 27), Gender.male, "O-", ["Coronary Artery Disease", "COPD"]),
    ("Anjali Srivastava", date(1998, 1, 9), Gender.female, "AB+", []),
    ("Harish Chandra Pandey", date(1964, 11, 2), Gender.male, "A+", ["Hypertension"]),
    ("Vandana Mishra", date(1977, 7, 24), Gender.female, "B+", ["PCOS"]),
    ("Sanjay Kumar Verma", date(1986, 3, 15), Gender.male, "O+", []),
    ("Pushpa Devi Yadav", date(1959, 9, 30), Gender.female, "A-", ["Type 2 Diabetes", "Hypertension"]),
    ("Dinesh Chandra Joshi", date(1971, 12, 19), Gender.male, "B+", ["Chronic Kidney Disease"]),
    ("Kavita Rani Gupta", date(1993, 5, 11), Gender.female, "O+", []),
    ("Yogendra Singh", date(1966, 2, 27), Gender.male, "AB-", ["Coronary Artery Disease"]),
    ("Radha Kishori Devi", date(1955, 10, 8), Gender.female, "B+", ["Osteoarthritis", "Hypertension"]),
    ("Arvind Kumar Pathak", date(1989, 8, 3), Gender.male, "A+", []),
    ("Sushma Lata", date(1974, 4, 22), Gender.female, "O-", ["Hypothyroidism"]),
]


async def seed_extra_ipd_patients(db: AsyncSession) -> list[Patient]:
    """Lightweight ``Patient`` rows (no ``User``) purely to fill IPD wards.

    Kept separate from :func:`seed_patients` because these never need to
    log in — ``Patient.user_id`` is nullable precisely for this
    (caregiver-dependent) case.
    """
    patients = []
    for full_name, dob, gender, blood_group, conditions in IPD_EXTRA_PATIENTS_DATA:
        patient = Patient(
            full_name=full_name,
            date_of_birth=dob,
            gender=gender,
            blood_group=blood_group,
            conditions=conditions,
        )
        db.add(patient)
        patients.append(patient)
    await db.flush()
    print(f"✓ Seeded {len(patients)} lightweight patients for IPD census")
    return patients


def _foreign_key_graph(sync_session) -> tuple[list[str], list[tuple[str, str]]]:
    """Inspect the live schema for table names + FK edges (child, parent).

    Dialect-portable (works on Postgres and SQLite) via SQLAlchemy's
    reflection API instead of hand-maintaining a table list that silently
    falls behind every new migration.
    """
    inspector = sa.inspect(sync_session.connection())
    names = inspector.get_table_names()
    edges: list[tuple[str, str]] = []
    for t in names:
        for fk in inspector.get_foreign_keys(t):
            ref = fk.get("referred_table")
            if ref and ref in names and ref != t:
                edges.append((t, ref))
    return names, edges


def _delete_order(names: list[str], edges: list[tuple[str, str]]) -> list[str]:
    """Topologically sort tables so a child (FK-referencing table) is always
    deleted before the parent it references — Kahn's algorithm. Any leftover
    cycle (rare — would need deferred constraints to resolve perfectly) is
    appended in arbitrary order; a single bad delete is caught and rolled
    back by the caller without aborting the rest of the wipe.
    """
    children_of: dict[str, set[str]] = {t: set() for t in names}
    for child, parent in edges:
        children_of[parent].add(child)
    remaining = set(names)
    order: list[str] = []
    while remaining:
        # A table is safe to delete once none of its remaining children
        # (tables with an FK pointing at it) still need deleting first.
        ready = [t for t in remaining if not (children_of[t] & remaining)]
        if not ready:
            order.extend(remaining)  # cycle — best-effort fallback
            break
        ready.sort()  # deterministic order for readability/debugging
        order.extend(ready)
        remaining -= set(ready)
    return order


async def clear_tables(db: AsyncSession, *, preserve_doctors: bool = False) -> None:
    """Wipe domain tables in dependency order, derived from the live FK graph.

    ``preserve_doctors=True`` (M19.10 preserve mode) keeps the real, CSV-
    imported clinical roster intact: the ``doctors``, ``specialties`` and
    ``hospitals`` tables are skipped, and the ``users`` wipe spares
    ``role='doctor'`` logins. Everything else (patients, appointments,
    slots, availability, billing, lab, pharmacy, operations, HR, staff
    logins, etc.) is cleared so it can be re-seeded against the preserved
    roster — including any table added by a future migration, since the
    delete order is computed from the schema itself rather than a
    hand-maintained list.
    """
    names, edges = await db.run_sync(_foreign_key_graph)
    keep = {"doctors", "specialties", "hospitals"} if preserve_doctors else set()
    for t in _delete_order(names, edges):
        if t in keep or t == "alembic_version":
            continue
        # Commit (or roll back) after every table individually — a single
        # FK failure (e.g. an unresolved cycle) must not abort the whole
        # transaction and silently discard the deletes that already
        # succeeded earlier in the loop.
        try:
            if preserve_doctors and t == "users":
                # Spare the real doctors' sign-in accounts; everything else goes.
                await db.execute(text("DELETE FROM users WHERE role <> 'doctor'"))
            else:
                await db.execute(text(f"DELETE FROM {t}"))
            await db.commit()
        except Exception:
            await db.rollback()
    print(
        "✓ Cleared support data (real doctors + hospitals + specialties preserved)"
        if preserve_doctors else "✓ Cleared existing data"
    )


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


def _doctor_credentials(full_name: str) -> tuple[str, str]:
    """Generate the (email, plaintext password) for a doctor by name.

    Strips the ``Dr.`` honorific, lowercases all remaining name parts and
    joins them with dots for the email; the first non-honorific word is
    used (capitalised) as the password prefix:

        "Dr. Ramesh Kumar"        → ramesh.kumar@regencyhealth.co.in / Ramesh@4321
        "Dr. Anil Kumar Tiwari"   → anil.kumar.tiwari@regencyhealth.co.in / Anil@4321
    """
    parts = [p for p in full_name.replace(".", "").split() if p.lower() != "dr"]
    if not parts:
        # Defensive fallback — should never trigger with seeded names.
        return ("doctor@regencyhealth.co.in", "Doctor@4321")
    email = ".".join(p.lower() for p in parts) + "@regencyhealth.co.in"
    password = parts[0].capitalize() + "@4321"
    return email, password


async def seed_doctors(
    db: AsyncSession,
    specs: dict[str, Specialty],
    hospitals: dict[str, Hospital],
) -> list[Doctor]:
    """Seed the 21 demo doctors AND a matching User row for each so the
    doctor portal sign-in works against the real backend.

    Username/password pattern:
        ``firstname.middlename.lastname@regencyhealth.co.in`` / ``Firstname@4321``

    The full credential list is printed at the end of the seed script run
    so QA can copy-paste accounts without going back into the DB.
    """
    doctors = []
    credentials: list[tuple[str, str, str]] = []  # (full_name, email, password)
    for row in DOCTORS_DATA:
        name, qual, exp, bio, initials, fee, days, langs, rating, reviews, spec_slug, hosp_slug = row

        # Create the auth identity first so we can link the Doctor row to it.
        email, plaintext = _doctor_credentials(name)
        user = User(
            mobile=None,
            email=email,
            role=UserRole.doctor,
            is_active=True,
            password_hash=hash_password(plaintext),
        )
        db.add(user)
        await db.flush()

        doc = Doctor(
            user_id=user.id,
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
        credentials.append((name, email, plaintext))

    # Stash credentials on the module so the runner can print them once seed
    # is complete — avoids cluttering the per-loop output.
    global SEEDED_DOCTOR_CREDENTIALS
    SEEDED_DOCTOR_CREDENTIALS = credentials
    print(f"✓ Seeded {len(doctors)} doctors (with sign-in credentials)")
    return doctors


# Captured by ``seed_doctors`` so the final summary can list every account.
SEEDED_DOCTOR_CREDENTIALS: list[tuple[str, str, str]] = []


# Non-doctor staff accounts — shared logins for admin / pharmacist / nurse.
# Mirrors the per-doctor pattern but keeps a single account per role.
STAFF_ACCOUNTS: list[tuple[UserRole, str, str]] = [
    (UserRole.admin,             "admin@regencyhealth.co.in",             "Admin@4321"),
    (UserRole.nurse,             "nurse@regencyhealth.co.in",             "Nurse@4321"),
    (UserRole.pharmacist,        "pharmacist@regencyhealth.co.in",        "Pharmacist@4321"),
    # Pharmacy-MVP escalation + inventory roles (see app/models/user.UserRole).
    (UserRole.senior_pharmacist, "senior.pharmacist@regencyhealth.co.in", "SrPharm@4321"),
    (UserRole.inventory_manager, "inventory@regencyhealth.co.in",         "Inventory@4321"),
    # Front Desk / Reception — M19.10 Front Desk Portal MVP.
    (UserRole.front_desk,        "reception@regencyhealth.co.in",         "Reception@4321"),
    # Billing & Payments programme (Epic E2+). Finance owns catalogue config.
    (UserRole.finance,           "finance@regencyhealth.co.in",           "Finance@4321"),
    (UserRole.billing_exec,      "billing@regencyhealth.co.in",           "Billing@4321"),
    (UserRole.cashier,           "cashier@regencyhealth.co.in",           "Cashier@4321"),
    # Lab & Pathology portal (M19.11).
    (UserRole.lab_technician,    "labtech@regencyhealth.co.in",           "LabTech@4321"),
    (UserRole.pathologist,       "pathologist@regencyhealth.co.in",       "Patho@4321"),
    # Employee / HR & Workforce ERP portal (HR programme S0).
    (UserRole.employee,          "employee@regencyhealth.co.in",          "Employee@4321"),
    (UserRole.hr_manager,        "hr@regencyhealth.co.in",                "HrManager@4321"),
    (UserRole.payroll_admin,     "payroll@regencyhealth.co.in",           "Payroll@4321"),
    # Blood Bank portal (Phase 1). Technician enters results; officer releases.
    (UserRole.blood_bank_technician, "bloodbank.tech@regencyhealth.co.in", "BloodTech@4321"),
    (UserRole.blood_bank_officer,    "bloodbank@regencyhealth.co.in",      "BloodBank@4321"),
]


async def seed_staff_accounts(db: AsyncSession) -> None:
    """Insert shared admin / nurse / pharmacist demo accounts.

    Defense-in-depth: clear_tables wipes non-doctor ``users`` rows before
    this runs, but skip existing emails anyway in case a stray FK (e.g. an
    unresolved dependency cycle) keeps one alive across a re-run.
    """
    existing_emails = set(
        (await db.execute(select(User.email).where(User.email.is_not(None)))).scalars().all()
    )
    added = 0
    for role, email, plaintext in STAFF_ACCOUNTS:
        if email in existing_emails:
            continue
        user = User(
            mobile=None,
            email=email,
            role=role,
            is_active=True,
            password_hash=hash_password(plaintext),
        )
        db.add(user)
        added += 1
    await db.flush()
    print(f"✓ Seeded {added} shared staff accounts ({len(STAFF_ACCOUNTS) - added} already existed)")


async def seed_hr(
    db: AsyncSession, hospitals: dict[str, Hospital], doctors: list[Doctor]
) -> None:
    """Seed the Employee/HR domain (HR programme S1).

    Builds departments + designations, then employee records — clinicians are
    linked to their existing :class:`Doctor` row (never duplicated) and carry
    an NMC licence with a staggered expiry so the licence-expiry tracker has a
    live "expiring soon" hook for the demo. Also links the seeded
    ``employee@`` login to one nurse so ESS my-profile works end-to-end.
    """
    hosp_list = list(hospitals.values())
    if not hosp_list:
        print("✗ Skipped HR seed (no hospitals)")
        return
    primary = hosp_list[0]

    # Departments (a couple per hospital branch).
    dept_names = [("Nursing", "नर्सिंग"), ("Administration", "प्रशासन"), ("ICU", "आईसीयू")]
    departments: list[Department] = []
    for hosp in hosp_list:
        for name_en, name_hi in dept_names:
            dept = Department(hospital_id=hosp.id, name_en=name_en, name_hi=name_hi)
            db.add(dept)
            departments.append(dept)

    # Designations (grade bands).
    desig_specs = [
        ("Consultant", "परामर्शदाता", "C1"),
        ("Resident Doctor", "रेजिडेंट डॉक्टर", "R1"),
        ("Staff Nurse", "स्टाफ नर्स", "N2"),
        ("Administrator", "प्रशासक", "A1"),
    ]
    designations: dict[str, Designation] = {}
    for name_en, name_hi, grade in desig_specs:
        d = Designation(name_en=name_en, name_hi=name_hi, grade=grade)
        db.add(d)
        designations[name_en] = d
    await db.flush()

    consultant_desig = designations["Consultant"]
    nursing_dept_by_hosp = {
        hosp.id: next((d for d in departments if d.hospital_id == hosp.id and d.name_en == "Nursing"), None)
        for hosp in hosp_list
    }

    seq = 1
    licence_rows: list[EmployeeLicense] = []
    # Clinicians → Employee linked by doctor_id, with an NMC licence.
    for idx, doc in enumerate(doctors[:12]):
        emp = Employee(
            employee_code=f"REG-{seq:04d}",
            doctor_id=doc.id,
            user_id=doc.user_id,
            full_name=doc.full_name,
            hospital_id=doc.hospital_id,
            designation_id=consultant_desig.id,
            employment_type=EmploymentType.consultant,
            status=EmployeeStatus.active,
            date_of_joining=date.today() - timedelta(days=365 * 2 + idx * 30),
            qualifications=[doc.qualification] if doc.qualification else [],
            immunizations=["Hepatitis B", "COVID-19"],
        )
        db.add(emp)
        await db.flush()
        # Stagger expiries: first few expire within 30 days → demo hook.
        # Seed as ``active`` (the raw entered state) and let the P3.S5 alert
        # scanner classify expiring_soon/expired + emit notifications at startup.
        days = 18 + idx * 60
        licence_rows.append(
            EmployeeLicense(
                employee_id=emp.id,
                license_type=LicenseType.nmc,
                license_number=doc.registration_number or f"NMC{10000 + idx}",
                issuing_authority="National Medical Commission",
                issued_on=date.today() - timedelta(days=365 * 5),
                expires_on=date.today() + timedelta(days=days),
                status=LicenseStatus.active,
            )
        )
        seq += 1

    for lic in licence_rows:
        db.add(lic)

    # Link the seeded `employee@` login to a Staff Nurse so ESS works.
    ess_user = (
        await db.execute(select(User).where(User.email == "employee@regencyhealth.co.in"))
    ).scalar_one_or_none()
    nurse_emp = Employee(
        employee_code=f"REG-{seq:04d}",
        user_id=ess_user.id if ess_user else None,
        full_name="Anita Verma",
        hospital_id=primary.id,
        department_id=nursing_dept_by_hosp.get(primary.id).id if nursing_dept_by_hosp.get(primary.id) else None,
        designation_id=designations["Staff Nurse"].id,
        employment_type=EmploymentType.full_time,
        status=EmployeeStatus.active,
        date_of_joining=date.today() - timedelta(days=540),
        blood_group="B+",
        personal_email="anita.verma@example.com",
        immunizations=["Hepatitis B", "Tetanus", "COVID-19"],
        last_health_check=date.today() - timedelta(days=120),
    )
    db.add(nurse_emp)
    await db.flush()
    db.add(
        EmployeeLicense(
            employee_id=nurse_emp.id,
            license_type=LicenseType.nursing_council,
            license_number="UPN-44521",
            issuing_authority="UP Nurses & Midwives Council",
            issued_on=date.today() - timedelta(days=365 * 3),
            expires_on=date.today() + timedelta(days=25),
            status=LicenseStatus.active,  # scanner classifies → expiring_soon + alert
        )
    )
    seq += 1
    await db.flush()
    print(f"✓ Seeded HR: {len(departments)} departments, {len(designations)} designations, {seq - 1} employees")

    # ── S2: shifts, leave policy, balances, sample attendance + leave ──
    shifts = [
        Shift(name_en="Morning", name_hi="सुबह", code="M", start_time=time(8, 0), end_time=time(16, 0)),
        Shift(name_en="Evening", name_hi="शाम", code="E", start_time=time(16, 0), end_time=time(0, 0)),
        Shift(name_en="Night", name_hi="रात", code="N", start_time=time(0, 0), end_time=time(8, 0)),
    ]
    for s in shifts:
        db.add(s)
    await db.flush()

    leave_type_specs = [
        ("CL", "Casual Leave", "आकस्मिक अवकाश", 12.0, True, False),
        ("SL", "Sick Leave", "बीमारी अवकाश", 12.0, True, False),
        ("PL", "Privilege Leave", "विशेषाधिकार अवकाश", 18.0, True, True),
        ("COMP", "Compensatory Off", "प्रतिकर अवकाश", 0.0, True, False),
    ]
    leave_types: dict[str, LeaveType] = {}
    for code, en, hi, quota, paid, cf in leave_type_specs:
        lt = LeaveType(code=code, name_en=en, name_hi=hi, annual_quota=quota, is_paid=paid, carry_forward=cf)
        db.add(lt)
        leave_types[code] = lt
    await db.flush()

    year = date.today().year
    # Opening balances for the demo nurse (some leave already used).
    for code, used in (("CL", 3.0), ("SL", 1.0), ("PL", 5.0), ("COMP", 0.0)):
        db.add(
            LeaveBalance(
                employee_id=nurse_emp.id,
                leave_type_id=leave_types[code].id,
                year=year,
                allocated=leave_types[code].annual_quota,
                used=used,
            )
        )

    # A week of recent attendance + a rolling roster for the nurse.
    statuses = [
        AttendanceStatus.present, AttendanceStatus.present, AttendanceStatus.late,
        AttendanceStatus.present, AttendanceStatus.on_leave, AttendanceStatus.week_off,
        AttendanceStatus.present,
    ]
    for i, st in enumerate(statuses):
        day = date.today() - timedelta(days=i + 1)
        db.add(
            AttendanceRecord(
                employee_id=nurse_emp.id, date=day, status=st,
                source=AttendanceSource.imported,
            )
        )
    for i in range(7):
        db.add(
            ShiftAssignment(
                employee_id=nurse_emp.id,
                shift_id=shifts[i % 3].id,
                date=date.today() + timedelta(days=i),
            )
        )

    # One pending leave request awaiting manager approval (demo queue item).
    db.add(
        LeaveRequest(
            employee_id=nurse_emp.id,
            leave_type_id=leave_types["CL"].id,
            start_date=date.today() + timedelta(days=10),
            end_date=date.today() + timedelta(days=11),
            days=2.0,
            reason="Family function",
            status=LeaveRequestStatus.pending,
        )
    )
    await db.flush()
    print(f"✓ Seeded workforce: {len(shifts)} shifts, {len(leave_types)} leave types, sample attendance + leave")

    # ── S4: statutory config (effective-dated, table-driven) — seed FIRST
    # so the payroll engine run below applies PF/ESIC/PT/LWF/TDS. ──
    # ⚠️ Verify all rates/slabs against EPFO/ESIC/state/IT portals before use.
    last = date.today().replace(day=1) - timedelta(days=1)
    fy_start = date(last.year, 4, 1) if last.month >= 4 else date(last.year - 1, 4, 1)
    statutory_specs = [
        (Statute.pf, None, "EPF — central (12%, ceiling ₹15,000)",
         {"employee_pct": 12, "employer_pct": 12, "wage_ceiling_paise": to_paise(15000)}),
        (Statute.esic, None, "ESIC — central (0.75% / 3.25%, ≤ ₹21,000)",
         {"employee_pct": 0.75, "employer_pct": 3.25, "wage_ceiling_paise": to_paise(21000)}),
        # Sample state (Maharashtra) PT slabs — demonstrates configurability.
        # Regency's UP cities have no PT, so no UP row is seeded.
        (Statute.pt, "Maharashtra", "Professional Tax — Maharashtra (sample)",
         {"slabs": [
             {"upto_paise": to_paise(7500), "amount_paise": 0},
             {"upto_paise": to_paise(10000), "amount_paise": to_paise(175)},
             {"upto_paise": None, "amount_paise": to_paise(200)},
         ]}),
        (Statute.lwf, "Maharashtra", "Labour Welfare Fund — Maharashtra (sample)",
         {"employee_paise": to_paise(25), "employer_paise": to_paise(75), "months": [6, 12]}),
        # TDS (S4.1) — illustrative FY24-25-style slabs; VERIFY vs IT portal.
        # 87A rebate zeroes tax up to ₹7L taxable (new) / ₹5L (old); 4% cess.
        (Statute.tds, None, "TDS — regime slabs (illustrative)", {
            "enabled": True,
            "new": {
                "std_deduction_paise": to_paise(75000),
                "rebate_taxable_upto_paise": to_paise(700000),
                "cess_pct": 4,
                "slabs": [
                    {"upto_paise": to_paise(300000), "rate": 0},
                    {"upto_paise": to_paise(700000), "rate": 5},
                    {"upto_paise": to_paise(1000000), "rate": 10},
                    {"upto_paise": to_paise(1200000), "rate": 15},
                    {"upto_paise": to_paise(1500000), "rate": 20},
                    {"upto_paise": None, "rate": 30},
                ],
            },
            "old": {
                "std_deduction_paise": to_paise(50000),
                "rebate_taxable_upto_paise": to_paise(500000),
                "cess_pct": 4,
                "slabs": [
                    {"upto_paise": to_paise(250000), "rate": 0},
                    {"upto_paise": to_paise(500000), "rate": 5},
                    {"upto_paise": to_paise(1000000), "rate": 20},
                    {"upto_paise": None, "rate": 30},
                ],
            },
        }),
    ]
    for statute, st, label, params in statutory_specs:
        db.add(StatutoryConfig(
            statute=statute, state=st, label=label, params=params, effective_from=fy_start,
        ))
    await db.flush()
    print(f"✓ Seeded statutory config: {len(statutory_specs)} rows")

    # ── S3: salary structures (earnings only — statutory is auto-injected) ──
    # Nurse (low earner → no TDS) + consultants (high earner → TDS applies),
    # so the demo payroll shows PF/ESIC + TDS + Form 16 / 24Q with real data.
    def _add_structure(emp_id, name, ctc):
        s = SalaryStructure(employee_id=emp_id, name=name, ctc_monthly_paise=ctc)
        db.add(s)
        return s

    nurse_struct = _add_structure(nurse_emp.id, "Staff Nurse — Default", to_paise(35000))
    await db.flush()
    nurse_comps = [
        ("BASIC", "Basic", "मूल", CalcType.fixed, to_paise(20000), 0.0, 1),
        ("HRA", "House Rent Allowance", "मकान किराया भत्ता", CalcType.percent_of_basic, 0, 40.0, 2),
        ("DA", "Dearness Allowance", "महंगाई भत्ता", CalcType.fixed, to_paise(2000), 0.0, 3),
        ("SPECIAL", "Special Allowance", "विशेष भत्ता", CalcType.fixed, to_paise(5000), 0.0, 4),
    ]
    for code, en, hi, calc, amt, pct, seqn in nurse_comps:
        db.add(SalaryComponent(
            structure_id=nurse_struct.id, code=code, name_en=en, name_hi=hi,
            component_type=ComponentType.earning, calc_type=calc, amount_paise=amt,
            percent=pct, sequence=seqn,
        ))

    # Consultant structures for the clinician employees (gross ≈ ₹1.5L/mo).
    clinical = (
        await db.execute(select(Employee).where(Employee.doctor_id.is_not(None)))
    ).scalars().all()
    cons_comps = [
        ("BASIC", "Basic", "मूल", CalcType.fixed, to_paise(80000), 0.0, 1),
        ("HRA", "House Rent Allowance", "मकान किराया भत्ता", CalcType.percent_of_basic, 0, 40.0, 2),
        ("DA", "Dearness Allowance", "महंगाई भत्ता", CalcType.fixed, to_paise(8000), 0.0, 3),
        ("SPECIAL", "Special Allowance", "विशेष भत्ता", CalcType.fixed, to_paise(30000), 0.0, 4),
    ]
    for emp in clinical:
        cs = _add_structure(emp.id, "Consultant — Default", to_paise(150000))
        await db.flush()
        for code, en, hi, calc, amt, pct, seqn in cons_comps:
            db.add(SalaryComponent(
                structure_id=cs.id, code=code, name_en=en, name_hi=hi,
                component_type=ComponentType.earning, calc_type=calc, amount_paise=amt,
                percent=pct, sequence=seqn,
            ))
    await db.flush()

    # A couple of absent days last month for the nurse → LOP proration on her
    # payslip (the engine prorates earnings by paid days).
    for d in (5, 6):
        db.add(AttendanceRecord(
            employee_id=nurse_emp.id, date=date(last.year, last.month, d),
            status=AttendanceStatus.absent, source=AttendanceSource.imported,
        ))
    await db.flush()

    # Run + finalise last month's payroll through the real engine so HR
    # payroll, statutory summary, Form 16 and 24Q all show genuine data.
    run = await payroll_service.run_payroll(
        db, PayrollRunRequest(period_month=last.month, period_year=last.year), actor_id=None
    )
    await payroll_service.finalise_run(db, run["id"], actor_id=None)
    print(
        f"✓ Seeded payroll: {1 + len(clinical)} salary structures + finalised run "
        f"for {last.month:02d}/{last.year} ({run['employee_count']} payslips)"
    )

    # ── P3.S1: Credentialing & Privileging (healthcare moat) ──
    # A small privilege catalogue, then a realistic review board: most
    # clinicians fully credentialed + privileged, one dossier still under
    # review, and one privilege awaiting grant — so the demo queue has live
    # items. Verification is signed off by the seeded `hr@` user (HITL).
    hr_user = (
        await db.execute(select(User).where(User.email == "hr@regencyhealth.co.in"))
    ).scalar_one_or_none()
    reviewer_id = hr_user.id if hr_user else None

    icu_dept_by_hosp = {
        h.id: next((d for d in departments if d.hospital_id == h.id and d.name_en == "ICU"), None)
        for h in hosp_list
    }
    priv_specs = [
        ("ADM-ICU", "Admit & manage ICU patients", "आईसीयू रोगियों को भर्ती करें", PrivilegeCategory.admission),
        ("SURG-APPEND", "Perform appendectomy", "अपेंडेक्टॉमी करें", PrivilegeCategory.surgical),
        ("PROC-CVLINE", "Central line insertion", "सेंट्रल लाइन डालना", PrivilegeCategory.procedural),
        ("ANES-GA", "Administer general anaesthesia", "जनरल एनेस्थीसिया देना", PrivilegeCategory.anaesthesia),
        ("RX-HIGHRISK", "Prescribe high-risk medication", "उच्च जोखिम दवा लिखना", PrivilegeCategory.prescribing),
    ]
    privileges: list[ClinicalPrivilege] = []
    for code, en, hi, cat in priv_specs:
        p = ClinicalPrivilege(
            code=code, name_en=en, name_hi=hi, category=cat,
            department_id=(icu_dept_by_hosp.get(primary.id).id
                           if code == "ADM-ICU" and icu_dept_by_hosp.get(primary.id) else None),
        )
        db.add(p)
        privileges.append(p)
    await db.flush()

    now = datetime.now(timezone.utc)
    for idx, emp in enumerate(clinical):
        if idx >= 8:  # leave a couple of clinicians un-credentialed (realism)
            break
        # Most are verified; the 8th is still under review (queue item).
        under_review = idx == 7
        rec = CredentialingRecord(
            employee_id=emp.id,
            status=CredentialingStatus.under_review if under_review else CredentialingStatus.verified,
            verified_qualifications=list(emp.qualifications or []) or ["MBBS"],
            primary_source_verified=not under_review,
            reviewed_by=None if under_review else reviewer_id,
            reviewed_at=None if under_review else now,
            valid_until=None if under_review else date.today() + timedelta(days=365 + idx * 20),
            notes="Pending registration confirmation from council" if under_review else None,
        )
        db.add(rec)
        if under_review:
            continue
        # Verified clinicians get 1–2 granted privileges + one pending request.
        granted = privileges[idx % len(privileges)]
        db.add(PrivilegeGrant(
            employee_id=emp.id, privilege_id=granted.id, status=GrantStatus.granted,
            requested_by=reviewer_id, decided_by=reviewer_id, decided_at=now,
            granted_on=date.today() - timedelta(days=30),
            expires_on=date.today() + timedelta(days=365 + idx * 15),
        ))
        if idx % 3 == 0:  # a request awaiting the medical director's decision
            pending = privileges[(idx + 1) % len(privileges)]
            db.add(PrivilegeGrant(
                employee_id=emp.id, privilege_id=pending.id, status=GrantStatus.requested,
                requested_by=reviewer_id,
            ))
    await db.flush()
    print(f"✓ Seeded credentialing: {len(privileges)} privileges + dossiers/grants for clinicians")

    # ── P3.S2: Clinical rostering & skill-mix safety ──
    # One ICU ward with two staffing rules and a roster that demonstrates both
    # a SAFE night shift (privilege covered + head-count met) and an UNSAFE
    # evening shift (required surgical privilege not held by anyone on duty) —
    # the moat: the roster is checked against P3.S1 credentialing data.
    icu = icu_dept_by_hosp.get(primary.id)
    if icu and len(shifts) >= 3 and len(clinical) >= 4 and len(privileges) >= 2:
        today = date.today()
        evening, night = shifts[1], shifts[2]
        # Rules: Night needs ≥2 staff incl. a doctor holding ADM-ICU; Evening
        # needs someone holding SURG-APPEND.
        db.add(StaffingRequirement(
            department_id=icu.id, shift_id=night.id, min_total=2, min_doctors=1,
            required_privilege_id=privileges[0].id, notes="24×7 ICU cover",
        ))
        db.add(StaffingRequirement(
            department_id=icu.id, shift_id=evening.id, min_total=1,
            required_privilege_id=privileges[1].id, notes="On-call surgical cover",
        ))
        # Safe night: clinical[0] holds ADM-ICU (privileges[0]) + clinical[1].
        for emp in (clinical[0], clinical[1]):
            db.add(ShiftAssignment(
                employee_id=emp.id, shift_id=night.id, department_id=icu.id, date=today,
            ))
        # Unsafe evening: clinical[3] holds privileges[3], NOT SURG-APPEND.
        db.add(ShiftAssignment(
            employee_id=clinical[3].id, shift_id=evening.id, department_id=icu.id, date=today,
        ))
        await db.flush()
        print("✓ Seeded rostering: 2 staffing rules + ICU roster (1 safe, 1 unsafe shift)")

        # ── P3.S3: On-call rota + CME/CPD tracking ──
        # On-call cover for the ICU today (primary + backup), and CME credit
        # logs — one clinician already over the renewal target, one short of
        # it — so the CME dashboard shows both an eligible and a shortfall case.
        db.add(OnCallAssignment(
            department_id=icu.id, employee_id=clinical[0].id, date=today,
            role=OnCallRole.primary, contact_phone="9000000001",
        ))
        db.add(OnCallAssignment(
            department_id=icu.id, employee_id=clinical[1].id, date=today,
            role=OnCallRole.backup, contact_phone="9000000002",
        ))
        # clinical[0]: 33 credits in the last year → eligible for renewal.
        cme_specs = [
            (clinical[0], "Critical Care Update 2026", "Indian Society of CCM", CmeCategory.conference, 18.0, 40),
            (clinical[0], "Ventilator Management Workshop", "Regency Academy", CmeCategory.workshop, 15.0, 120),
            # clinical[2]: only 8 credits → short of the 30-credit target.
            (clinical[2], "Antimicrobial Stewardship", "NABH", CmeCategory.online, 8.0, 90),
        ]
        for emp, title, provider, cat, credits, days_ago in cme_specs:
            db.add(CmeRecord(
                employee_id=emp.id, title=title, provider=provider, category=cat,
                credits=credits, activity_date=today - timedelta(days=days_ago),
                license_type=LicenseType.nmc, is_verified=True,
            ))
        await db.flush()
        print("✓ Seeded duty: on-call rota (primary+backup) + CME records (1 eligible, 1 shortfall)")

        # ── P3.S4: Locum / contract clinician management ──
        # One credentialed locum on an ACTIVE per-shift engagement with two
        # worked sessions (so the payable roll-up has real numbers), plus a
        # second locum on a PROPOSED engagement still awaiting credentialing —
        # the activation queue item that demonstrates the credential gate.
        locum_a = Employee(
            employee_code="LOC-0001", full_name="Dr. Sameer Khan (Locum)",
            hospital_id=primary.id, department_id=icu.id,
            employment_type=EmploymentType.locum, status=EmployeeStatus.active,
            qualifications=["MBBS", "MD (Anaesthesia)"],
        )
        locum_b = Employee(
            employee_code="LOC-0002", full_name="Dr. Priya Das (Locum)",
            hospital_id=primary.id, employment_type=EmploymentType.locum,
            status=EmployeeStatus.active, qualifications=["MBBS"],
        )
        db.add_all([locum_a, locum_b])
        await db.flush()
        # Credential locum A (verified) so the engagement can be active.
        db.add(CredentialingRecord(
            employee_id=locum_a.id, status=CredentialingStatus.verified,
            verified_qualifications=list(locum_a.qualifications), primary_source_verified=True,
            reviewed_by=reviewer_id, reviewed_at=now,
            valid_until=date.today() + timedelta(days=400),
        ))
        eng_a = LocumEngagement(
            employee_id=locum_a.id, department_id=icu.id, agency="MedStaff Locums",
            start_date=today - timedelta(days=7), rate_basis=RateBasis.per_shift,
            rate_paise=to_paise(8000), status=LocumStatus.active, activated_at=now,
            created_by=reviewer_id,
        )
        db.add(eng_a)
        await db.flush()
        for d in (1, 4):
            db.add(LocumSession(
                engagement_id=eng_a.id, date=today - timedelta(days=d),
                units=1.0, amount_paise=to_paise(8000),
            ))
        # Locum B: proposed engagement, not yet credentialed → activation blocked.
        db.add(LocumEngagement(
            employee_id=locum_b.id, agency="Apollo Bridge Staffing",
            start_date=today + timedelta(days=3), rate_basis=RateBasis.per_day,
            rate_paise=to_paise(12000), status=LocumStatus.proposed, created_by=reviewer_id,
        ))
        await db.flush()
        print("✓ Seeded locum: 2 engagements (1 active+credentialed w/ sessions, 1 proposed)")


async def seed_billing_catalog(db: AsyncSession) -> None:
    """Seed the E2 billing catalogue: a self-pay rate plan, a starter tariff
    set, and the self-pay payer. Prices are integer paise (E1 invariant).

    This gives the Billing & Payments programme a priced source of truth out
    of the box; production tariffs are managed via the admin config screen.
    """
    from app.models.billing_catalog import Payer, PayerType, RatePlan, Tariff, TariffCategory

    selfpay_plan = RatePlan(
        code="SELF_PAY",
        name="Self-Pay (Standard)",
        description="Default cash/self-pay price list.",
        is_default=True,
        is_active=True,
    )
    db.add(selfpay_plan)

    # (code, name_en, name_hi, category, base_price_rupees, hsn_sac, gst_rate, taxable)
    tariffs = [
        ("CONS-GEN", "General OPD Consultation", "सामान्य ओपीडी परामर्श", TariffCategory.consultation, 600, None, 0.0, False),
        ("CONS-SPEC", "Specialist Consultation", "विशेषज्ञ परामर्श", TariffCategory.consultation, 900, None, 0.0, False),
        ("CONS-FOLLOW", "Follow-up Consultation", "अनुवर्ती परामर्श", TariffCategory.consultation, 300, None, 0.0, False),
        ("PROC-DRESS", "Dressing (Minor)", "ड्रेसिंग (छोटी)", TariffCategory.procedure, 250, "999319", 0.0, False),
        ("PROC-INJ", "Injection Administration", "इंजेक्शन", TariffCategory.procedure, 100, "999319", 0.0, False),
        ("PROC-NEB", "Nebulisation", "नेबुलाइजेशन", TariffCategory.procedure, 200, "999319", 0.0, False),
        ("INV-CBC", "Complete Blood Count (CBC)", "पूर्ण रक्त गणना", TariffCategory.lab, 350, "999316", 0.0, False),
        ("INV-LIPID", "Lipid Profile", "लिपिड प्रोफ़ाइल", TariffCategory.lab, 800, "999316", 0.0, False),
        ("INV-HBA1C", "HbA1c", "एचबीए1सी", TariffCategory.lab, 550, "999316", 0.0, False),
        ("RAD-XRAY", "X-Ray (Single View)", "एक्स-रे", TariffCategory.radiology, 450, "999316", 0.0, False),
        # IPD bed-class rates — D2 locked reference rate card
        # (docs/ipd-portal-design.md §9): Gen/Semi/Pvt/HDU/ICU per day.
        ("BED-GEN", "General Ward Bed / Day", "जनरल वार्ड बेड / दिन", TariffCategory.bed, 1500, None, 0.0, False),
        ("BED-SEMI", "Semi-Private Room / Day", "सेमी-प्राइवेट रूम / दिन", TariffCategory.bed, 2500, None, 0.0, False),
        ("BED-PVT", "Private Room / Day", "प्राइवेट रूम / दिन", TariffCategory.bed, 4000, None, 0.0, False),
        ("BED-HDU", "HDU Bed / Day", "एचडीयू बेड / दिन", TariffCategory.bed, 6000, None, 0.0, False),
        ("BED-ICU", "ICU Bed / Day", "आईसीयू बेड / दिन", TariffCategory.bed, 8500, None, 0.0, False),
        ("NURS-DAY", "Nursing Charges / Day", "नर्सिंग शुल्क / दिन", TariffCategory.nursing, 500, None, 0.0, False),
        ("CONS-GLOVE", "Sterile Gloves (Pair)", "स्टेराइल दस्ताने", TariffCategory.consumable, 30, "401519", 12.0, True),
        ("CONS-SYRINGE", "Disposable Syringe", "डिस्पोजेबल सिरिंज", TariffCategory.consumable, 20, "901831", 12.0, True),
    ]
    for code, name_en, name_hi, category, rupees, hsn, gst, taxable in tariffs:
        db.add(Tariff(
            code=code, name_en=name_en, name_hi=name_hi, category=category,
            base_price_paise=to_paise(rupees), hsn_sac=hsn, gst_rate=gst,
            is_taxable=taxable, is_active=True,
        ))

    db.add(Payer(
        code="SELF_PAY", type=PayerType.self_pay, name="Self-Pay / Cash",
        rate_plan_id=None, is_active=True,
    ))
    # TPA / corporate / government payers for the cashless-claims flow (E6).
    db.add(Payer(
        code="STAR_TPA", type=PayerType.tpa, name="Star Health TPA",
        rate_plan_id=None, credit_terms_days=45, contact_person="Claims Desk",
        contact_phone="18001020", is_active=True,
    ))
    db.add(Payer(
        code="ACME_CORP", type=PayerType.corporate, name="ACME Industries Ltd",
        rate_plan_id=None, credit_terms_days=30, is_active=True,
    ))
    db.add(Payer(
        code="PMJAY", type=PayerType.government, name="Ayushman Bharat (PM-JAY)",
        rate_plan_id=None, is_active=True,
    ))

    # Fixed-price packages (E5). (code, name_en, name_hi, category, rupees, gst, taxable)
    from app.models.package import Package, PackageCategory
    packages = [
        ("PKG-NVD", "Normal Delivery Package", "सामान्य प्रसव पैकेज", PackageCategory.maternity, 35000, 0.0, False),
        ("PKG-LSCS", "Caesarean (LSCS) Package", "सिज़ेरियन पैकेज", PackageCategory.maternity, 55000, 0.0, False),
        ("PKG-HEALTH", "Master Health Check-up", "मास्टर स्वास्थ्य जांच", PackageCategory.health_check, 4500, 0.0, False),
        ("PKG-APPENDIX", "Appendectomy Package", "अपेंडिक्स सर्जरी पैकेज", PackageCategory.surgery, 48000, 0.0, False),
    ]
    for code, name_en, name_hi, category, rupees, gst, taxable in packages:
        db.add(Package(
            code=code, name_en=name_en, name_hi=name_hi, category=category,
            price_paise=to_paise(rupees), gst_rate=gst, is_taxable=taxable, is_active=True,
        ))

    await db.flush()
    print(
        f"✓ Seeded billing catalogue: 1 rate plan, {len(tariffs)} tariffs, "
        f"4 payers, {len(packages)} packages"
    )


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


# M19.9 P2A — dual-mode scheduling seed.
#
# Backfills the new tables from each doctor's existing `available_days`
# JSON list so the doctor portal's Availability editor + the OPD/
# Teleconsult split have realistic data on a fresh seed:
#
#   - DoctorAvailability: per working weekday, one OPD window
#     (09:00-11:00, cap 30) + one Teleconsult window (16:00-18:00, 15-min
#     slots). This mirrors what a typical OPD doctor's day looks like.
#   - OpdSession: materialise the OPD windows for the next 14 days so
#     P2B token booking + the queue tracker have sessions to point at.
#   - DoctorAnalytics: one cold-start row per doctor (avg 10 min, n=0).
_DAY_NAME_TO_WEEKDAY = {"Mon": 0, "Tue": 1, "Wed": 2, "Thu": 3, "Fri": 4, "Sat": 5, "Sun": 6}


async def seed_doctor_availability_and_analytics(
    db: AsyncSession, doctors: list[Doctor]
) -> None:
    avail_count = 0
    session_count = 0
    today = date.today()

    # Defense-in-depth: clear_tables wipes doctor_analytics before this
    # runs, but skip existing rows anyway so a partial/repeated run never
    # hits the doctor_id unique constraint.
    existing_analytics_ids = set(
        (await db.execute(select(DoctorAnalytics.doctor_id))).scalars().all()
    )

    for doc in doctors:
        # Cold-start analytics row — skip doctors that already have one.
        if doc.id not in existing_analytics_ids:
            db.add(DoctorAnalytics(doctor_id=doc.id))

        working_weekdays = sorted(
            _DAY_NAME_TO_WEEKDAY[d_]
            for d_ in (doc.available_days or [])
            if d_ in _DAY_NAME_TO_WEEKDAY
        )
        for wd in working_weekdays:
            # OPD window — doctor's capacity is the binding token cap.
            db.add(DoctorAvailability(
                doctor_id=doc.id, weekday=wd, mode=AvailabilityMode.OPD,
                start_time=t(9, 0), end_time=t(11, 0),
                slot_duration_minutes=None, max_capacity=30, is_active=True,
            ))
            # Teleconsult window — fixed 15-min slots.
            db.add(DoctorAvailability(
                doctor_id=doc.id, weekday=wd, mode=AvailabilityMode.TELECONSULT,
                start_time=t(16, 0), end_time=t(18, 0),
                slot_duration_minutes=15, max_capacity=None, is_active=True,
            ))
            avail_count += 2

        # Materialise OPD sessions for the next 14 days on working weekdays.
        for offset in range(14):
            sdate = today + timedelta(days=offset)
            if sdate.weekday() in working_weekdays:
                db.add(OpdSession(
                    doctor_id=doc.id, session_date=sdate,
                    start_time=t(9, 0), end_time=t(11, 0),
                    max_capacity=30, tokens_issued=0, tokens_completed=0,
                    status=OpdSessionStatus.SCHEDULED,
                ))
                session_count += 1

    await db.flush()
    print(
        f"✓ Seeded {avail_count} availability windows + {session_count} OPD sessions "
        f"+ {len(doctors)} analytics rows"
    )


async def seed_patients(db: AsyncSession) -> list[Patient]:
    patients = []
    for pd in PATIENTS_DATA:
        # Every seeded patient logs in with mobile + "1234" (see login screen
        # helper text). Hash is computed once at module load and reused —
        # bcrypt's per-call cost is non-trivial at 12 rounds.
        user = User(
            mobile=pd["mobile"],
            role=UserRole.patient,
            is_active=True,
            password_hash=_DEFAULT_PASSWORD_HASH,
        )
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

    # ── Department Load Today — (name, load_percent, current_patients, avg_wait_minutes) ──
    # Hand-tuned per hospital rather than shared across all three: Kanpur is
    # the tertiary flagship (busiest across the board), Gorakhpur is the
    # smaller, non-NABH facility — thin specialist depth shows up as a
    # strained General Medicine ward and a nearly-idle Oncology service,
    # which is what actually happens at a smaller regional hospital.
    dept_templates_by_hospital = {
        "regency-kanpur": [
            ("Cardiology", 88, 24, 35),
            ("Neurology", 72, 15, 28),
            ("Orthopedics", 65, 18, 22),
            ("General Medicine", 90, 38, 42),
            ("Emergency", 78, 21, 15),
            ("Oncology", 55, 12, 30),
            ("Gynecology", 80, 22, 25),
        ],
        "regency-lucknow": [
            ("Cardiology", 74, 16, 26),
            ("Neurology", 60, 10, 20),
            ("Orthopedics", 70, 14, 24),
            ("General Medicine", 82, 27, 33),
            ("Emergency", 66, 14, 12),
            ("Oncology", 45, 8, 22),
            ("Gynecology", 85, 19, 20),
        ],
        "regency-gorakhpur": [
            ("Cardiology", 58, 9, 18),
            ("Neurology", 48, 6, 15),
            ("Orthopedics", 76, 12, 26),
            ("General Medicine", 92, 22, 48),
            ("Emergency", 70, 10, 20),
            ("Oncology", 30, 3, 15),
            ("Gynecology", 68, 11, 18),
        ],
    }

    # ── AI Operational Alerts — distinct per hospital, mixed severity, some
    # already resolved (so the Alert Centre's resolved history isn't empty).
    # ``hours_ago`` is when it fired; ``resolved_hours_ago`` (if set) is when
    # it closed — both render via ``generated_at``/``resolved_at``.
    alert_templates_by_hospital = {
        "regency-kanpur": [
            (AlertLevel.critical, "ICU Near Capacity", "ICU occupancy at 75% with 2 pending admission requests from the ER.", "Coordinate with bed management on step-down transfers.", 1, None),
            (AlertLevel.warn, "High Bed Occupancy", "Bed occupancy at 82%. Consider discharge reviews.", "Review eligible patients for early discharge.", 3, None),
            (AlertLevel.warn, "ER Wait Time Rising", "Average ER wait has climbed to 42 minutes over the last 2 hours.", "Pull in the on-call triage nurse.", 2, None),
            (AlertLevel.warn, "Discharge Backlog", "12 patients cleared for discharge are awaiting final billing sign-off.", "Escalate to billing desk for same-day clearance.", 6, None),
            (AlertLevel.critical, "Ventilator Utilisation High", "7 of 8 ICU ventilators in use; 1 spare unit under maintenance.", "Confirm backup ventilator availability with biomedical engineering.", 26, 20),
            (AlertLevel.warn, "Staffing Shortfall — Night Shift", "General Ward 2 is short 1 nurse for the 8 PM–8 AM shift.", "Request on-call float staff from HR roster.", 14, 9),
            (AlertLevel.ok, "Ambulance Diversion Lifted", "ER diversion status cleared after bed availability improved.", None, 30, 27),
            (AlertLevel.ok, "Medication Stockout — Restocked", "Ceftriaxone 1g stockout in pharmacy resolved via emergency purchase.", None, 48, 44),
            (AlertLevel.ok, "OPD Running Smoothly", "Average wait time within acceptable range.", None, 5, None),
        ],
        "regency-lucknow": [
            (AlertLevel.warn, "High Bed Occupancy", "Bed occupancy at 74%. Monitor admission pace through the evening.", "Review eligible patients for early discharge.", 4, None),
            (AlertLevel.warn, "Housekeeping Turnaround Delayed", "3 beds pending terminal cleaning for over 90 minutes.", "Follow up with housekeeping shift lead.", 3, None),
            (AlertLevel.critical, "Blood Bank O- Stock Low", "O-negative units below reorder threshold (4 units remaining).", "Trigger emergency request to the regional blood bank.", 10, None),
            (AlertLevel.ok, "Infection Control — Isolation Bed Freed", "Isolation bed GW2-04 cleared after negative repeat culture.", None, 20, 16),
            (AlertLevel.ok, "OT Utilisation Normalised", "OT turnover time back to target after morning backlog.", None, 15, 11),
            (AlertLevel.ok, "OPD Running Smoothly", "Average wait time within acceptable range.", None, 7, None),
            (AlertLevel.warn, "Cold Chain Excursion — Vaccine Fridge", "Pharmacy fridge #2 briefly exceeded 8°C during a power flicker.", "Verify vaccine stock integrity with pharmacy in-charge.", 36, 33),
        ],
        "regency-gorakhpur": [
            (AlertLevel.warn, "General Medicine Overloaded", "General Medicine census at 92% — limited specialist backup on-site.", "Consider tele-consult support from Kanpur specialists.", 2, None),
            (AlertLevel.warn, "Staffing Shortfall — Night Shift", "Emergency ward short-staffed for tonight's shift.", "Request on-call float staff from HR roster.", 5, None),
            (AlertLevel.ok, "Ambulance Diversion Lifted", "ER diversion status cleared after bed availability improved.", None, 22, 18),
            (AlertLevel.ok, "Medication Stockout — Restocked", "Paracetamol IV stockout resolved via inter-facility transfer from Lucknow.", None, 40, 34),
            (AlertLevel.ok, "OPD Running Smoothly", "Average wait time within acceptable range.", None, 6, None),
            (AlertLevel.warn, "Oncology Referral Queue Building", "4 patients awaiting onward referral to Kanpur's oncology service.", "Coordinate transfer scheduling with Kanpur front desk.", 12, None),
        ],
    }

    for slug, hosp in hospitals.items():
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

        dept_templates = dept_templates_by_hospital.get(slug, dept_templates_by_hospital["regency-kanpur"])
        for dept, load, patients, wait_min in dept_templates:
            db.add(DepartmentLoad(
                hospital_id=hosp.id,
                department_name=dept,
                load_percent=load,
                current_patients=patients,
                average_wait_minutes=wait_min,
            ))

        alert_templates = alert_templates_by_hospital.get(slug, alert_templates_by_hospital["regency-kanpur"])
        for level, title, desc, action, hours_ago, resolved_hours_ago in alert_templates:
            db.add(AIAlert(
                hospital_id=hosp.id,
                alert_level=level,
                title=title,
                description=desc,
                action_required=action,
                is_active=True,
                generated_at=dt(hours_ago / 24),
                resolved_at=dt(resolved_hours_ago / 24) if resolved_hours_ago is not None else None,
            ))

    await db.flush()
    print(f"✓ Seeded operations metrics, department loads, and alerts for {len(hospitals)} hospitals")


async def seed_patient_lifecycle(
    db: AsyncSession, patients: list[Patient], doctors: list[Doctor], hospitals: dict[str, Hospital]
) -> None:
    """Seed encounters, lab reports, prescriptions, invoices, and notifications."""
    hosp = list(hospitals.values())[0]

    for i, patient in enumerate(patients[:3]):
        doctor = doctors[i % len(doctors)]
        user_id = patient.user_id

        # --- Encounter ---
        encounter = Encounter(
            patient_id=patient.id,
            doctor_id=doctor.id,
            hospital_id=hosp.id,
            encounter_type=EncounterType.opd,
            status=EncounterStatus.completed,
            started_at=dt(14 + i * 5),
            ended_at=dt(14 + i * 5),
        )
        db.add(encounter)
        await db.flush()

        note = ConsultationNote(
            encounter_id=encounter.id,
            doctor_id=doctor.id,
            full_note=f"Patient presented with routine follow-up for {', '.join(str(c) for c in patient.conditions[:2]) or 'general wellness'}.",
            patient_visible_summary=f"Routine follow-up. Continue current medications. Next review in 3 months.",
            chief_complaint="Follow-up",
        )
        db.add(note)

        dx = Diagnosis(
            encounter_id=encounter.id,
            icd10_code="Z09" if i == 0 else ("E11.9" if i == 1 else "I10"),
            description_en="Encounter for follow-up" if i == 0 else ("Type 2 diabetes mellitus" if i == 1 else "Essential hypertension"),
            description_hi="अनुवर्ती परीक्षण" if i == 0 else ("टाइप 2 मधुमेह" if i == 1 else "आवश्यक उच्च रक्तचाप"),
            is_primary=True,
        )
        db.add(dx)

        # --- Lab Reports ---
        panels = [
            ("Complete Blood Count", "पूर्ण रक्त गणना", [
                ("718-7", "Hemoglobin", "हीमोग्लोबिन", 13.5 + i * 0.2, "g/dL", 12.0, 17.5, "normal"),
                ("6690-2", "WBC Count", "श्वेत रक्त कणिका", 7200 + i * 300, "/µL", 4000, 11000, "normal"),
                ("26515-7", "Platelet Count", "प्लेटलेट", 250000 - i * 10000, "/µL", 150000, 400000, "normal"),
            ]),
            ("Lipid Profile", "लिपिड प्रोफ़ाइल", [
                ("2093-3", "Total Cholesterol", "कुल कोलेस्ट्रॉल", 195 + i * 15, "mg/dL", 0, 200, "normal" if i == 0 else "high"),
                ("2571-8", "Triglycerides", "ट्राइग्लिसराइड्स", 140 + i * 20, "mg/dL", 0, 150, "normal" if i == 0 else "high"),
                ("2085-9", "HDL Cholesterol", "HDL कोलेस्ट्रॉल", 52 - i * 3, "mg/dL", 40, 999, "normal"),
                ("13457-7", "LDL Cholesterol", "LDL कोलेस्ट्रॉल", 118 + i * 12, "mg/dL", 0, 130, "normal" if i < 2 else "high"),
            ]),
        ]

        for pi, (panel_en, panel_hi, items) in enumerate(panels):
            has_crit = any(s == "critical" for *_, s in items)
            lab = LabReport(
                patient_id=patient.id,
                encounter_id=encounter.id,
                ordered_by=doctor.id,
                hospital_id=hosp.id,
                panel_name=panel_en,
                panel_name_hi=panel_hi,
                status=LabReportStatus.released,
                report_date=d(-10 - pi * 7),
                released_at=dt(9 + pi * 7),
                released_by=doctor.id,
                has_critical=has_crit,
            )
            db.add(lab)
            await db.flush()

            for loinc, name_en, name_hi, val, unit, ref_min, ref_max, st in items:
                db.add(LabResultItem(
                    lab_report_id=lab.id,
                    loinc_code=loinc,
                    test_name_en=name_en,
                    test_name_hi=name_hi,
                    value=val,
                    unit=unit,
                    reference_min=ref_min,
                    reference_max=ref_max,
                    status=LabResultStatus(st),
                ))

            db.add(LabReportSummary(
                lab_report_id=lab.id,
                summary_en=f"Your {panel_en} results are mostly within normal range. {'Some values are slightly elevated — consult your doctor.' if has_crit or any(s in ('high', 'low') for *_, s in items) else 'No immediate concerns.'}",
                summary_hi=f"आपकी {panel_hi} रिपोर्ट सामान्य सीमा में है। {'कुछ मान थोड़े ऊपर हैं — अपने डॉक्टर से संपर्क करें।' if has_crit or any(s in ('high', 'low') for *_, s in items) else 'कोई तत्काल चिंता नहीं है।'}",
                generated_at=dt(9 + pi * 7),
                source_hash=f"seed_{patient.id}_{pi}",
            ))

        # --- Prescriptions ---
        rx = Prescription(
            patient_id=patient.id,
            doctor_id=doctor.id,
            encounter_id=encounter.id,
            hospital_id=hosp.id,
            status=PrescriptionStatus.active,
            refills_remaining=2,
            valid_until=d(60),
            prescribed_at=d(-14),
            notes="Continue for 3 months, review HbA1c",
        )
        db.add(rx)
        await db.flush()

        rx_items = [
            ("Metformin 500mg", "Metformin", "500mg", "Twice daily", 90, "oral", True, "Take with meals", "भोजन के साथ लें"),
            ("Amlodipine 5mg", "Amlodipine", "5mg", "Once daily", 30, "oral", False, "Take in the morning", "सुबह लें"),
        ]
        for drug, generic, dose, freq, dur, route, food, inst_en, inst_hi in rx_items:
            db.add(PrescriptionItem(
                prescription_id=rx.id,
                drug_name=drug,
                generic_name=generic,
                dosage=dose,
                frequency=freq,
                duration_days=dur,
                route=route,
                with_food=food,
                instructions_en=inst_en,
                instructions_hi=inst_hi,
            ))

        fulfillment = PrescriptionFulfillment(
            prescription_id=rx.id,
            hospital_id=hosp.id,
            status=FulfillmentStatus.ready if i == 0 else FulfillmentStatus.pending,
        )
        db.add(fulfillment)

        # --- Invoices (money in integer paise — E1 invariant) ---
        subtotal_r = 1500 + i * 500
        discount_r = 100 if i == 0 else 0
        net_r = subtotal_r - discount_r
        inv = Invoice(
            patient_id=patient.id,
            encounter_id=encounter.id,
            hospital_id=hosp.id,
            status=InvoiceStatus.paid if i == 0 else InvoiceStatus.unpaid,
            subtotal=to_paise(subtotal_r),
            discount=to_paise(discount_r),
            tax=to_paise(net_r * 0.05),
            total=to_paise(net_r * 1.05),
            amount_paid=to_paise(net_r * 1.05) if i == 0 else 0,
            invoice_date=d(-14),
            due_date=d(-7 + i * 7),
            invoice_number=f"INV-2026-{1001 + i}",
        )
        db.add(inv)
        await db.flush()

        line_items_data = [
            ("OPD Consultation", "ओपीडी परामर्श", "consultation", 800 + i * 200),
            ("Blood Tests", "रक्त जांच", "lab", 500 + i * 200),
            ("Medicines", "दवाइयां", "pharmacy", 200 + i * 100),
        ]
        for desc_en, desc_hi, cat, price in line_items_data:
            db.add(InvoiceLineItem(
                invoice_id=inv.id,
                description=desc_en,
                description_hi=desc_hi,
                category=LineItemCategory(cat),
                quantity=1,
                unit_price=to_paise(price),
                total=to_paise(price),
            ))

        if i == 0:
            db.add(Payment(
                invoice_id=inv.id,
                amount=inv.total,
                method=PaymentMethod.card,
                reference_no="TXN-98765",
                receipt_no=f"RCP-{1001}",
                paid_at=dt(13),
            ))

        # --- Notifications ---
        notif_data = [
            (NotificationEventType.appointment_confirmed, "Appointment Confirmed", "अपॉइंटमेंट कन्फ़र्म", f"Your appointment with Dr. {doctor.full_name} is confirmed.", f"डॉ. {doctor.full_name} के साथ आपकी अपॉइंटमेंट कन्फ़र्म है।", "/portal/appointments"),
            (NotificationEventType.lab_report_released, "Lab Report Ready", "लैब रिपोर्ट तैयार", "Your Complete Blood Count report is now available.", "आपकी पूर्ण रक्त गणना रिपोर्ट अब उपलब्ध है।", "/portal/reports"),
            (NotificationEventType.prescription_ready, "Prescription Ready", "दवाइयां तैयार", "Your medications are ready for collection at the pharmacy.", "आपकी दवाइयां फार्मेसी से लेने के लिए तैयार हैं।", "/portal/prescriptions"),
        ]

        for evt, title_en, title_hi, msg_en, msg_hi, url in notif_data:
            db.add(Notification(
                user_id=user_id,
                event_type=evt,
                channel=NotificationChannel.in_app,
                title_en=title_en,
                title_hi=title_hi,
                message_en=msg_en,
                message_hi=msg_hi,
                status=NotificationStatus.sent,
                sent_at=dt(10 - i),
                read_at=dt(9 - i) if i == 0 else None,
                action_url=url,
            ))

    await db.flush()
    print(f"✓ Seeded encounters, lab reports, prescriptions, invoices, and notifications for {min(3, len(patients))} patients")


async def _has_real_doctors(db: AsyncSession) -> int:
    """Return the count of doctors that carry a state-medical-council
    registration number.

    Demo rows seeded by this script never set ``registration_number`` — only
    rows inserted by ``scripts/import_doctors_csv.py`` (real onboarded
    clinicians) do. A non-zero count therefore means a destructive re-seed
    would erase production-grade data, which is virtually never the intent.
    """
    row = await db.execute(
        text("SELECT COUNT(*) FROM doctors WHERE registration_number IS NOT NULL")
    )
    return int(row.scalar() or 0)


async def _load_hospitals_by_slug(db: AsyncSession) -> dict[str, Hospital]:
    """Load existing hospitals keyed by slug — the shape the downstream
    seeders expect from ``seed_hospitals`` (preserve mode)."""
    rows = (await db.execute(select(Hospital))).scalars().all()
    return {h.slug: h for h in rows}


async def _load_doctors(db: AsyncSession) -> list[Doctor]:
    """Load the preserved real-doctor roster for support-data seeding."""
    return list((await db.execute(select(Doctor))).scalars().all())


async def seed_today_appointments_for_real_doctors(
    db: AsyncSession, patients: list[Patient], doctors: list[Doctor]
) -> None:
    """Book a handful of TODAY OPD tokens against the real roster (preserve
    mode only).

    ``seed_appointments_and_medications`` only books for four hard-coded demo
    doctor names, which never match the real CSV roster — so without this the
    reception dashboard / check-in / billing boards would be empty. We issue a
    few tokens across the first real doctors that have a session today, with a
    mix of arrived / waiting / one paid so every board has realistic data.
    """
    if not patients:
        print("  (no patients — skipped demo appointments)")
        return

    today = date.today()
    sessions = (
        await db.execute(
            select(OpdSession)
            .where(
                OpdSession.session_date == today,
                OpdSession.status == OpdSessionStatus.SCHEDULED,
            )
            .order_by(OpdSession.doctor_id)
            .limit(4)
        )
    ).scalars().all()
    if not sessions:
        print("  (no OPD sessions scheduled today — skipped demo appointments)")
        return

    doc_by_id = {d.id: d for d in doctors}
    now = datetime.now(timezone.utc)
    created = 0
    for i, sess in enumerate(sessions):
        doc = doc_by_id.get(sess.doctor_id)
        if doc is None:
            continue
        for j in range(2):  # two tokens per session
            patient = patients[(i * 2 + j) % len(patients)]
            token = sess.tokens_issued + 1
            sess.tokens_issued = token
            # First token of each session is "arrived" so the check-in board
            # shows both states and the dashboard checked-in KPI is non-zero.
            checked_in = now if j == 0 else None
            db.add(Appointment(
                patient_id=patient.id,
                doctor_id=doc.id,
                slot_id=None,
                session_id=sess.id,
                hospital_id=doc.hospital_id,
                type=AppointmentType.opd,
                status=AppointmentStatus.waiting,
                chief_complaint="Routine consultation",
                appointment_date=today,
                appointment_time=sess.start_time,
                token_number=token,
                checked_in_at=checked_in,
            ))
            created += 1
    await db.flush()
    print(f"✓ Seeded {created} today OPD appointments across {len(sessions)} real doctors")


async def seed_support_data_preserving_doctors() -> None:
    """Re-seed all demo *support* data against the existing real-doctor
    roster (M19.10 preserve mode).

    Keeps ``doctors`` / ``specialties`` / ``hospitals`` (and doctor logins)
    untouched; wipes + re-seeds everything else so the app is fully usable
    without inserting the 21 demo doctors or rotating hospital UUIDs.
    """
    async with AsyncSessionLocal() as db:
        print("Preserve mode — keeping the real doctor roster.\n")
        print("Clearing support data...")
        await clear_tables(db, preserve_doctors=True)

        hospitals = await _load_hospitals_by_slug(db)
        doctors = await _load_doctors(db)
        print(f"✓ Preserved {len(doctors)} real doctors across {len(hospitals)} hospitals")

        print("\nSeeding slots + availability for the real roster...")
        slots = await seed_slots(db, doctors)
        await seed_doctor_availability_and_analytics(db, doctors)

        print("\nSeeding staff accounts...")
        await seed_staff_accounts(db)

        print("\nSeeding HR (departments, designations, employees)...")
        await seed_hr(db, hospitals, doctors)

        print("\nSeeding billing catalogue...")
        await seed_billing_catalog(db)

        print("\nSeeding patients...")
        patients = await seed_patients(db)

        print("\nSeeding appointments and clinical data...")
        await seed_appointments_and_medications(db, patients, doctors, slots)
        await seed_today_appointments_for_real_doctors(db, patients, doctors)

        print("\nSeeding patient lifecycle data...")
        await seed_patient_lifecycle(db, patients, doctors, hospitals)

        print("\nSeeding IPD wards, beds, and admissions...")
        ipd_extra_patients = await seed_extra_ipd_patients(db)
        await seed_ipd(db, patients + ipd_extra_patients, doctors, hospitals)

        print("\nSeeding operations data...")
        await seed_operations(db, hospitals)

        print("\nSeeding pharmacy MVP data...")
        from seed_pharmacy import seed_pharmacy
        await seed_pharmacy(db, hospitals)

        print("\nSeeding lab catalogue...")
        from seed_lab import seed_lab_catalog
        await seed_lab_catalog(db, hospitals)

        print("\nSeeding blood bank (donors, donations, screening, units)...")
        from seed_blood_bank import seed_blood_bank
        await seed_blood_bank(db, hospitals, patients, doctors)

        print("\nSeeding inventory portal data...")
        from seed_inventory import seed_inventory
        await seed_inventory(db, hospitals)

        await db.commit()
        print("\n✓ Support data committed (real doctors preserved)")

    print("\nSyncing doctors to Meilisearch...")
    async with AsyncSessionLocal() as db:
        try:
            from app.services.search_service import sync_doctors_to_search
            await sync_doctors_to_search(db)
        except Exception as exc:
            print(f"  ⚠ Meilisearch sync skipped: {exc}")

    print("\n" + "=" * 60)
    print("  Seed complete (preserve mode — real doctors kept)!")
    print("=" * 60)
    print("  Patient login (mobile + password 1234 + OTP 1234):")
    for pd in PATIENTS_DATA:
        print(f"    {pd['mobile']}  →  {pd['full_name']}")
    print("\n  Shared staff accounts:")
    for role, email, plaintext in STAFF_ACCOUNTS:
        print(f"    {email:<48}  {plaintext:<14}  →  {role.value}")
    print("\n  Doctor logins are unchanged (real CSV roster — email pattern")
    print("  firstname.lastname@regencyhealth.co.in / Firstname@4321).")
    print("=" * 60 + "\n")



# Per-hospital ward layout + bed-status plan for ``seed_ipd``. Ward sizes
# scale with hospital size (Kanpur is the tertiary flagship, Gorakhpur the
# smallest); each hospital keeps ICU running near-full (realistic — ICUs
# rarely sit empty) while GW/PVT carry the vacant/cleaning/blocked spread
# so the bed board shows every status, not just occupied/vacant.
#   ward_beds:  (icu, gw2, pvt) bed counts
#   occupy:     [(ward_code, bed_idx), …] beds to admit a patient into
#   special:    [(ward_code, bed_idx, BedStatus), …] non-vacant, non-admitted
#   n_discharged: historical discharged admissions to backfill for ALOS
_HOSPITAL_IPD_PLAN = {
    "regency-kanpur": dict(
        ward_beds=(4, 6, 4),
        occupy=[("ICU", 0), ("ICU", 1), ("ICU", 2), ("ICU", 3),
                ("GW2", 0), ("GW2", 1), ("GW2", 2), ("GW2", 3), ("GW2", 4),
                ("PVT", 0), ("PVT", 1)],
        special=[("PVT", 3, BedStatus.blocked)],
        n_discharged=5,
    ),
    "regency-lucknow": dict(
        ward_beds=(3, 5, 3),
        occupy=[("ICU", 0), ("ICU", 1), ("ICU", 2),
                ("GW2", 0), ("GW2", 1), ("GW2", 2),
                ("PVT", 0)],
        special=[("GW2", 3, BedStatus.cleaning)],
        n_discharged=4,
    ),
    "regency-gorakhpur": dict(
        ward_beds=(2, 4, 2),
        occupy=[("ICU", 0), ("ICU", 1), ("GW2", 0), ("PVT", 0)],
        special=[("GW2", 1, BedStatus.cleaning)],
        n_discharged=3,
    ),
}
_DEFAULT_IPD_PLAN = dict(
    ward_beds=(4, 6, 4),
    occupy=[("ICU", 0), ("GW2", 0), ("GW2", 1), ("PVT", 0)],
    special=[("PVT", 3, BedStatus.blocked)],
    n_discharged=0,
)

_ICU_DIAGNOSES = [
    "Acute coronary syndrome — NSTEMI", "Post-cardiac arrest care", "Septic shock",
    "Diabetic ketoacidosis", "Severe pneumonia with respiratory failure",
    "Post-op cardiac surgery monitoring",
]
_GW_DIAGNOSES = [
    "Community-acquired pneumonia", "Acute gastroenteritis with dehydration",
    "Cellulitis — IV antibiotics", "Chronic kidney disease — fluid management",
    "Urinary tract infection with sepsis workup", "Dengue fever with thrombocytopenia",
    "COPD exacerbation",
]
_PVT_DIAGNOSES = [
    "Post-operative recovery — cholecystectomy", "Elective knee replacement — POD2",
    "Post-operative recovery — appendectomy", "Cardiac catheterization — observation",
    "Post-operative recovery — hysterectomy",
]
_DEFAULT_DIAGNOSES = {
    ("ICU", 0): "Acute coronary syndrome — NSTEMI",
    ("GW2", 0): "Community-acquired pneumonia",
    ("GW2", 1): "Acute gastroenteritis with dehydration",
    ("PVT", 0): "Post-operative recovery — cholecystectomy",
}
_MED_SPECS = [
    ("Ceftriaxone 1g", "1 g", "Twice daily"),
    ("Paracetamol 650mg", "650 mg", "Three times daily"),
    ("Metronidazole 400mg", "400 mg", "Thrice daily"),
    ("Insulin Regular", "6 units", "Before meals"),
    ("Amlodipine 5mg", "5 mg", "Once daily"),
    ("Salbutamol Nebulization", "2.5 mg", "Four times daily"),
]


def _ipd_diagnosis(ward_code: str, bed_idx: int, plan_key: str) -> str:
    if plan_key not in _HOSPITAL_IPD_PLAN:
        return _DEFAULT_DIAGNOSES.get((ward_code, bed_idx), "General observation")
    pool = {"ICU": _ICU_DIAGNOSES, "GW2": _GW_DIAGNOSES, "PVT": _PVT_DIAGNOSES}[ward_code]
    return pool[bed_idx % len(pool)]


def _ipd_flavor(ward_code: str, i: int) -> tuple[AdmissionType, AdmissionSource, PayerMode]:
    """Deterministic, ward-appropriate (type, source, payer) mix."""
    if ward_code == "ICU":
        return (
            AdmissionType.emergency, AdmissionSource.er,
            [PayerMode.insurance, PayerMode.tpa_cashless, PayerMode.self_pay][i % 3],
        )
    if ward_code == "PVT":
        return (
            AdmissionType.planned,
            [AdmissionSource.opd, AdmissionSource.direct][i % 2],
            [PayerMode.tpa_cashless, PayerMode.corporate, PayerMode.insurance][i % 3],
        )
    return (
        AdmissionType.emergency if i % 3 == 0 else AdmissionType.planned,
        [AdmissionSource.opd, AdmissionSource.referral, AdmissionSource.er][i % 3],
        [PayerMode.self_pay, PayerMode.insurance][i % 2],
    )


async def seed_ipd(
    db: AsyncSession,
    patients: list[Patient],
    doctors: list[Doctor],
    hospitals: dict[str, Hospital],
) -> None:
    """Seed IPD wards, beds, and both live and discharged admissions across
    every hospital (nurse-portal Phase 0 + IPD-portal Phase 2 bed-class/
    tariff additions).

    Ward layout scales with hospital size (see ``_HOSPITAL_IPD_PLAN``); each
    hospital gets its own occupancy mix (ICU near-full, GW/PVT carrying the
    vacant/cleaning/blocked spread) plus a handful of already-discharged
    admissions in the trailing 30 days so ``ipd_analytics_service``'s ALOS
    query has real data, and ``expected_discharge_at`` set on a few current
    admissions so the today/tomorrow EDD counts aren't always zero.

    A shared ``patients`` pool is consumed hospital-by-hospital (advancing a
    cursor) so no patient is "admitted" at two hospitals at once; when the
    pool runs out (as in the single-patient unit test), later slots are
    simply skipped rather than erroring.

    Also assigns a :class:`BedClass` to every seeded bed and maps the
    hospital's bed classes to the D2 reference tariff rows (BED-GEN/…) via
    :class:`BedClassTariff` — the "reference bed map, seeded via script"
    decision (D1/D2, docs/ipd-portal-design.md §9). The full per-hospital
    D1 bed counts (Gen ×30 / Semi ×12 / Pvt ×8 / ICU ×8 / HDU ×4 / …) stay a
    follow-up seed-data pass.
    """
    from app.models.billing_catalog import Tariff
    from app.models.ipd import BedClass, BedClassTariff

    class_tariff_codes = {
        BedClass.general: "BED-GEN",
        BedClass.semi_private: "BED-SEMI",
        BedClass.private: "BED-PVT",
        BedClass.hdu: "BED-HDU",
        BedClass.icu: "BED-ICU",
    }
    tariff_rows = (
        await db.execute(select(Tariff).where(Tariff.code.in_(class_tariff_codes.values())))
    ).scalars().all()
    tariff_by_code = {t.code: t for t in tariff_rows}

    cursor = 0  # advances across the whole shared patient pool
    total_admitted = 0
    total_discharged = 0

    for slug, hosp in hospitals.items():
        plan = _HOSPITAL_IPD_PLAN.get(slug, _DEFAULT_IPD_PLAN)
        icu_n, gw_n, pvt_n = plan["ward_beds"]

        # ── Ward + bed layout ────────────────────────────────────────────
        ward_specs = [
            ("ICU", "Intensive Care Unit", "गहन चिकित्सा इकाई", WardType.icu, "2", icu_n, BedClass.icu),
            ("GW2", "General Ward 2", "जनरल वार्ड 2", WardType.general, "1", gw_n, BedClass.general),
            ("PVT", "Private Rooms", "निजी कमरे", WardType.private, "3", pvt_n, BedClass.private),
        ]
        beds_by_ward: dict[str, list[Bed]] = {}
        for code, name_en, name_hi, wtype, floor, n_beds, bed_class in ward_specs:
            ward = Ward(
                hospital_id=hosp.id, code=code, name_en=name_en, name_hi=name_hi,
                ward_type=wtype, floor=floor, is_active=True,
            )
            db.add(ward)
            await db.flush()
            beds: list[Bed] = []
            for i in range(1, n_beds + 1):
                bed = Bed(
                    ward_id=ward.id,
                    bed_number=f"{code}-{i:02d}",
                    status=BedStatus.vacant,
                    bed_class=bed_class,
                )
                db.add(bed)
                beds.append(bed)
            await db.flush()
            beds_by_ward[code] = beds

        for ward_code, bed_idx, status in plan["special"]:
            if bed_idx < len(beds_by_ward[ward_code]):
                beds_by_ward[ward_code][bed_idx].status = status

        # ── Bed-class → tariff mapping (D2 reference rate card) ─────────────
        for bed_class, code in class_tariff_codes.items():
            tariff = tariff_by_code.get(code)
            if tariff is None:
                continue
            db.add(BedClassTariff(hospital_id=hosp.id, bed_class=bed_class, tariff_id=tariff.id))
        await db.flush()

        # ── Active admissions ────────────────────────────────────────────
        occupy = plan["occupy"]
        n_edd_today = min(3, max(1, len(occupy) // 4)) if occupy else 0
        n_edd_tomorrow = min(2, max(1, len(occupy) // 5)) if occupy else 0

        for i, (ward_code, bed_idx) in enumerate(occupy):
            if cursor >= len(patients):
                break
            patient = patients[cursor]
            cursor += 1

            hosp_doctors = [doc for doc in doctors if getattr(doc, "hospital_id", None) == hosp.id] or doctors
            doctor = hosp_doctors[i % len(hosp_doctors)]
            bed = beds_by_ward[ward_code][bed_idx]
            bed.status = BedStatus.occupied
            diagnosis = _ipd_diagnosis(ward_code, bed_idx, slug)
            adm_type, adm_source, payer = _ipd_flavor(ward_code, i)

            expected_discharge_at = None
            if i < n_edd_today:
                expected_discharge_at = datetime.now(timezone.utc) + timedelta(hours=3 + i * 2)
            elif i < n_edd_today + n_edd_tomorrow:
                expected_discharge_at = datetime.now(timezone.utc) + timedelta(days=1, hours=i)

            admission = Admission(
                patient_id=patient.id,
                hospital_id=hosp.id,
                bed_id=bed.id,
                attending_doctor_id=doctor.id,
                status=AdmissionStatus.admitted,
                admission_diagnosis=diagnosis,
                admitted_at=dt(0.3 if i == 0 else (i % 6) + 0.5),
                admission_type=adm_type,
                admission_source=adm_source,
                payer_mode=payer,
                expected_discharge_at=expected_discharge_at,
            )
            db.add(admission)
            await db.flush()  # populate admission.id before tasks FK into it
            total_admitted += 1

            sidx = i % 6  # bounded severity index so vitals stay plausible

            med_name, med_dose, med_freq = _MED_SPECS[i % len(_MED_SPECS)]
            db.add(
                Medication(
                    patient_id=patient.id,
                    prescribed_by=doctor.id,
                    name=med_name,
                    dose=med_dose,
                    frequency=med_freq,
                    with_food=False,
                    status=MedicationStatus.active,
                    prescribed_at=d(-1 if i == 0 else -((i % 4) + 1)),
                )
            )

            # A couple of nursing tasks per admitted patient (Phase 2 demo).
            task_specs = [
                ("Administer IV antibiotics", NursingTaskType.medication, TaskPriority.high, 1),
                ("4-hourly vitals monitoring", NursingTaskType.vitals, TaskPriority.medium, 3),
            ]
            for desc, ttype, prio, due_h in task_specs:
                db.add(
                    NursingTask(
                        admission_id=admission.id,
                        patient_id=patient.id,
                        description=desc,
                        task_type=ttype,
                        priority=prio,
                        status=NursingTaskStatus.pending,
                        due_at=datetime.now(timezone.utc) + timedelta(hours=due_h),
                    )
                )

            # Two nurse-recorded vitals per admitted patient (most recent last).
            for h_ago in (6, 2):
                db.add(
                    Vital(
                        patient_id=patient.id,
                        recorded_at=datetime.now(timezone.utc) - timedelta(hours=h_ago),
                        bp_systolic=118 + sidx * 4,
                        bp_diastolic=76 + sidx,
                        heart_rate=72 + sidx * 3,
                        spo2=97 - (sidx % 4),
                        temperature_c=Decimal(str(round(36.8 + sidx * 0.15, 1))),
                        blood_sugar=110 + sidx * 8,
                        recorded_by=RecordedBy.nurse,
                    )
                )

            # Phase 4 demo — care plan, intake/output, and (for the sickest
            # ICU patient in each hospital) an open escalation to the attending.
            for cat, desc in [
                (CarePlanCategory.goal, "Maintain SpO₂ above 94%"),
                (CarePlanCategory.intervention, "2-hourly position change to prevent pressure sores"),
            ]:
                db.add(
                    CarePlanItem(
                        admission_id=admission.id, patient_id=patient.id,
                        category=cat, description=desc, status=CarePlanStatus.open,
                    )
                )
            for kind, etype, vol, h_ago in [
                (IOKind.intake, "iv", 500, 5),
                (IOKind.intake, "oral", 200, 2),
                (IOKind.output, "urine", 350, 3),
            ]:
                db.add(
                    IntakeOutputEvent(
                        admission_id=admission.id, patient_id=patient.id,
                        kind=kind, event_type=etype, volume_ml=vol,
                        recorded_at=datetime.now(timezone.utc) - timedelta(hours=h_ago),
                    )
                )
            if ward_code == "ICU" and bed_idx == 0:
                db.add(
                    ClinicalEscalation(
                        admission_id=admission.id, patient_id=patient.id,
                        attending_doctor_id=doctor.id,
                        severity=EscalationSeverity.high,
                        reason="Rising heart rate and dropping SpO₂ — please review.",
                        vitals_summary="BP 130/85, HR 110, SpO₂ 93% (NEWS2≈5)",
                        status=EscalationStatus.open,
                    )
                )

        # ── Discharged history (trailing 30 days) — feeds the ALOS query ──
        for j in range(plan["n_discharged"]):
            if cursor >= len(patients):
                break
            patient = patients[cursor]
            cursor += 1

            hosp_doctors = [doc for doc in doctors if getattr(doc, "hospital_id", None) == hosp.id] or doctors
            doctor = hosp_doctors[j % len(hosp_doctors)]
            ward_code = ["ICU", "GW2", "PVT"][j % 3]
            diagnosis = _ipd_diagnosis(ward_code, j, slug)
            los_days = 2 + (j % 4) * 2  # 2, 4, 6, 8 day stays
            discharged_days_ago = 1 + j * 5  # spread across the trailing month
            admitted_days_ago = discharged_days_ago + los_days
            discharge_type = DischargeType.lama if (slug == "regency-gorakhpur" and j == 0) else DischargeType.routine
            adm_type, adm_source, payer = _ipd_flavor(ward_code, j + 1)

            db.add(
                Admission(
                    patient_id=patient.id,
                    hospital_id=hosp.id,
                    attending_doctor_id=doctor.id,
                    status=AdmissionStatus.discharged,
                    admission_diagnosis=diagnosis,
                    admitted_at=dt(admitted_days_ago),
                    discharged_at=dt(discharged_days_ago),
                    admission_type=adm_type,
                    admission_source=adm_source,
                    payer_mode=payer,
                    discharge_type=discharge_type,
                    discharge_notes=(
                        "Left against medical advice — counselled on risks."
                        if discharge_type == DischargeType.lama
                        else "Discharged in stable condition with follow-up advice."
                    ),
                )
            )
            total_discharged += 1

        await db.flush()

    print(
        f"✓ Seeded IPD wards/beds for {len(hospitals)} hospitals "
        f"({total_admitted} active admissions, {total_discharged} discharged)"
    )


async def main() -> None:
    print("\n" + "=" * 60)
    print("  Regency Healthcare — Seed Script")
    print("=" * 60 + "\n")

    # ── Real-data guard ────────────────────────────────────────────────
    # ``backend/seed.py`` is destructive — it wipes every domain table and
    # re-inserts the 21 demo doctors. After ``scripts/import_doctors_csv.py``
    # has loaded real onboarded clinicians (each with a non-null
    # ``registration_number``), running this script unguarded would silently
    # destroy that work and rotate every hospital UUID, which in turn breaks
    # the CSV-id → hospital mapping on a subsequent re-import.
    #
    # The opt-out is ``REGENCY_SEED_FORCE=1`` so automation pipelines that
    # explicitly want a clean wipe can still do so.
    force = os.environ.get("REGENCY_SEED_FORCE") == "1"
    preserve = os.environ.get("REGENCY_SEED_PRESERVE_DOCTORS") == "1"
    async with AsyncSessionLocal() as probe:
        real_count = await _has_real_doctors(probe)

    # Preserve mode — keep the real roster, re-seed only the support data.
    if preserve and real_count:
        await seed_support_data_preserving_doctors()
        return

    if real_count and not force:
        print(
            f"✗ Refusing to seed: {real_count} doctor row(s) carry a "
            "registration_number (real onboarded data).\n"
            "  Running seed.py would wipe them and rotate hospital UUIDs,\n"
            "  breaking the CSV → DB hospital mapping for re-imports.\n\n"
            "  ▶ Keep the real doctors, re-seed only demo support data\n"
            "    (patients, staff, slots, appointments) — recommended:\n"
            "    bash:        REGENCY_SEED_PRESERVE_DOCTORS=1 python seed.py\n"
            "    make:        make seed-keep\n\n"
            "  ▶ Or, for a full clean wipe (DESTROYS the real doctors —\n"
            "    only do this if you can re-import the CSV afterwards):\n"
            "    PowerShell:  $env:REGENCY_SEED_FORCE=1; python -m seed\n"
            "    bash:        REGENCY_SEED_FORCE=1 python seed.py\n"
            "    then:        python -m scripts.import_doctors_csv (real doctors)\n"
        )
        raise SystemExit(1)

    async with AsyncSessionLocal() as db:
        print("Clearing existing data...")
        await clear_tables(db)

        print("\nSeeding reference data...")
        hospitals = await seed_hospitals(db)
        specs = await seed_specialties(db)

        print("\nSeeding doctors and slots...")
        doctors = await seed_doctors(db, specs, hospitals)
        slots = await seed_slots(db, doctors)
        # M19.9 P2A — availability template + OPD sessions + analytics.
        await seed_doctor_availability_and_analytics(db, doctors)

        print("\nSeeding staff accounts...")
        await seed_staff_accounts(db)

        print("\nSeeding HR (departments, designations, employees)...")
        await seed_hr(db, hospitals, doctors)

        print("\nSeeding billing catalogue...")
        await seed_billing_catalog(db)

        print("\nSeeding patients...")
        patients = await seed_patients(db)

        print("\nSeeding appointments and clinical data...")
        await seed_appointments_and_medications(db, patients, doctors, slots)

        print("\nSeeding patient lifecycle data...")
        await seed_patient_lifecycle(db, patients, doctors, hospitals)

        print("\nSeeding IPD wards, beds, and admissions...")
        ipd_extra_patients = await seed_extra_ipd_patients(db)
        await seed_ipd(db, patients + ipd_extra_patients, doctors, hospitals)

        print("\nSeeding operations data...")
        await seed_operations(db, hospitals)

        print("\nSeeding pharmacy MVP data (drugs, interactions, batches, counters)...")
        from seed_pharmacy import seed_pharmacy
        await seed_pharmacy(db, hospitals)

        print("\nSeeding lab catalogue (tests, panels, worklists)...")
        from seed_lab import seed_lab_catalog
        await seed_lab_catalog(db, hospitals)

        print("\nSeeding blood bank (donors, donations, screening, units)...")
        from seed_blood_bank import seed_blood_bank
        await seed_blood_bank(db, hospitals, patients, doctors)

        print("\nSeeding inventory portal (items, stores, supply batches)...")
        from seed_inventory import seed_inventory
        await seed_inventory(db, hospitals)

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
    print("=" * 60)
    print("  Patient login (mobile + password 1234 + OTP 1234):")
    for pd in PATIENTS_DATA:
        print(f"    {pd['mobile']}  →  {pd['full_name']}")
    print("\n  Doctor portal sign-in (email + password):")
    for full_name, email, plaintext in SEEDED_DOCTOR_CREDENTIALS:
        print(f"    {email:<48}  {plaintext:<14}  →  {full_name}")
    print("\n  Shared staff accounts:")
    for role, email, plaintext in STAFF_ACCOUNTS:
        print(f"    {email:<48}  {plaintext:<14}  →  {role.value}")
    print("=" * 60 + "\n")


if __name__ == "__main__":
    asyncio.run(main())
