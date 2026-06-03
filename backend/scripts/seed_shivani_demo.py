"""Seed the patient portal with realistic demo data for Shivani Khanna.

Run with:
    backend/venv/Scripts/python.exe scripts/seed_shivani_demo.py

Idempotent: wipes Shivani's old portal rows (vitals, medications, prescriptions,
labs, encounters, appointments, invoices, payments, notifications) before
re-inserting fresh data. Patient + User rows are preserved.

Persona — medically coherent ("truthfulness maintained")
--------------------------------------------------------
* 32 years old, female, B+, hypertensive borderline.
* Pre-existing: well-controlled Type 2 Diabetes Mellitus, Hypothyroidism.
* Allergies: Sulfa drugs, Peanuts.
* Sees Dr. Arvind Patel (Endocrinology) routinely at Regency Hospital Kanpur.
* Recent acute episode: viral fever 7 days ago (different GP).

Every entry below is **derived from this persona**:
    - Vitals reflect a controlled DM patient (FBS 95-130, BP 118-128/76-84).
    - Medications are the standard Indian DM-2 + hypothyroid combo.
    - Lab values fall in realistic ranges with one borderline lipid
      flag that justifies adding Atorvastatin recently.
    - Appointment history + invoices line up by date so "invoice for
      consult on 12 Apr" actually corresponds to an appointment on
      12 Apr.
    - Notifications reference events that exist (don't say "lab report
      ready" if the report wasn't generated).
"""

from __future__ import annotations

import sys
import uuid
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from pathlib import Path

# Allow running as `python scripts/seed_shivani_demo.py` from any cwd.
BACKEND_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_ROOT))

import sqlite3  # noqa: E402

DB_PATH = BACKEND_ROOT / "regency.db"
PATIENT_PHONE = "6387675925"

NOW = datetime.now(timezone.utc).replace(microsecond=0)
TODAY = date.today()


def _new_id() -> str:
    """32-char hex UUID matching the format SQLAlchemy stores."""
    return uuid.uuid4().hex


def _dt(days_offset: int, hour: int = 9, minute: int = 0) -> datetime:
    """Datetime ``days_offset`` days from now at the given hour."""
    base = NOW + timedelta(days=days_offset)
    return base.replace(hour=hour, minute=minute, second=0, microsecond=0)


def _d(days_offset: int) -> date:
    """Date ``days_offset`` days from today."""
    return TODAY + timedelta(days=days_offset)


def main() -> None:
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    cur = con.cursor()

    # ── Resolve patient + reference rows ──────────────────────────────
    row = cur.execute(
        "SELECT u.id AS uid, p.id AS pid FROM users u "
        "JOIN patients p ON p.user_id = u.id WHERE u.mobile = ?",
        (PATIENT_PHONE,),
    ).fetchone()
    if not row:
        print(f"Patient with mobile {PATIENT_PHONE} not found. Creating user and patient profiles...")
        new_uid = _new_id()
        new_pid = _new_id()
        # Default password '1234' hash
        pwd_hash = "$2b$12$Prsu4mHei37QYdKigZtKDullMUZgq7vkHzwMzgMbcYanQ6POylH1C"
        cur.execute(
            """
            INSERT INTO users (id, mobile, role, is_active, password_hash, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?)
            """,
            (new_uid, PATIENT_PHONE, "patient", 1, pwd_hash, NOW.isoformat(), NOW.isoformat())
        )
        cur.execute(
            """
            INSERT INTO patients (
                id, user_id, full_name, date_of_birth, gender, blood_group,
                conditions, allergies, emergency_contact, ai_health_score, ai_score_delta,
                ai_score_updated_at, created_at, updated_at, consent_data_processing,
                consent_data_processing_at, consent_policy_version
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                new_pid, new_uid, "Shivani Khanna", "1993-04-18", "female", "B+",
                '["Type 2 Diabetes Mellitus","Hypothyroidism","Borderline Hypertension"]',
                '["Sulfa drugs","Peanuts"]',
                '{"name":"Rohit Khanna","relation":"Spouse","phone":"9450012345"}',
                78, +3, NOW.isoformat(), NOW.isoformat(), NOW.isoformat(),
                1, NOW.isoformat(), "1.0"
            )
        )
        con.commit()
        row = {"uid": new_uid, "pid": new_pid}
    uid, pid = row["uid"], row["pid"]
    print(f"Patient: Shivani Khanna · user_id={uid[:8]}… · patient_id={pid[:8]}…")

    endo_doc = cur.execute(
        "SELECT d.id, h.id AS hid FROM doctors d "
        "JOIN specialties s ON d.specialty_id = s.id "
        "JOIN hospitals h ON d.hospital_id = h.id "
        "WHERE s.slug='endocrinology' AND h.city='Kanpur' "
        "ORDER BY d.full_name LIMIT 1"
    ).fetchone()
    gp_doc = cur.execute(
        "SELECT d.id, h.id AS hid FROM doctors d "
        "JOIN specialties s ON d.specialty_id = s.id "
        "JOIN hospitals h ON d.hospital_id = h.id "
        "WHERE s.slug='general-medicine' "
        "ORDER BY d.full_name LIMIT 1"
    ).fetchone()
    if not (endo_doc and gp_doc):
        print("ERROR: reference doctors missing (endocrinology in Kanpur / general-medicine anywhere)")
        sys.exit(1)
    endo_doc_id, hospital_id = endo_doc["id"], endo_doc["hid"]
    gp_doc_id              = gp_doc["id"]

    # ── 1. Wipe existing portal data for this patient ────────────────
    print("\n[1/9] Clearing Shivani's existing portal data…")
    # Order matters — children first to avoid FK violations.
    cur.execute(
        "DELETE FROM payments WHERE invoice_id IN "
        "(SELECT id FROM invoices WHERE patient_id = ?)",
        (pid,),
    )
    cur.execute(
        "DELETE FROM invoice_line_items WHERE invoice_id IN "
        "(SELECT id FROM invoices WHERE patient_id = ?)",
        (pid,),
    )
    cur.execute("DELETE FROM invoices WHERE patient_id = ?", (pid,))

    cur.execute(
        "DELETE FROM lab_result_items WHERE lab_report_id IN "
        "(SELECT id FROM lab_reports WHERE patient_id = ?)",
        (pid,),
    )
    cur.execute(
        "DELETE FROM lab_report_summaries WHERE lab_report_id IN "
        "(SELECT id FROM lab_reports WHERE patient_id = ?)",
        (pid,),
    )
    cur.execute("DELETE FROM lab_reports WHERE patient_id = ?", (pid,))

    cur.execute(
        "DELETE FROM prescription_items WHERE prescription_id IN "
        "(SELECT id FROM prescriptions WHERE patient_id = ?)",
        (pid,),
    )
    cur.execute(
        "DELETE FROM refill_requests WHERE prescription_id IN "
        "(SELECT id FROM prescriptions WHERE patient_id = ?)",
        (pid,),
    )
    cur.execute("DELETE FROM prescriptions WHERE patient_id = ?", (pid,))

    cur.execute("DELETE FROM medications WHERE patient_id = ?", (pid,))
    cur.execute("DELETE FROM vitals WHERE patient_id = ?", (pid,))

    # Release any slots Shivani's old appointments held.
    cur.execute(
        "UPDATE slots SET is_booked=0, appointment_id=NULL WHERE appointment_id IN "
        "(SELECT id FROM appointments WHERE patient_id = ?)",
        (pid,),
    )
    cur.execute("DELETE FROM appointments WHERE patient_id = ?", (pid,))

    cur.execute(
        "DELETE FROM diagnoses WHERE encounter_id IN "
        "(SELECT id FROM encounters WHERE patient_id = ?)",
        (pid,),
    )
    cur.execute("DELETE FROM encounters WHERE patient_id = ?", (pid,))
    cur.execute("DELETE FROM notifications WHERE user_id = ?", (uid,))
    con.commit()

    # ── 2. Patient profile (conditions, allergies, AI health score) ─
    print("[2/9] Updating patient profile…")
    cur.execute(
        """
        UPDATE patients SET
            full_name = ?,
            date_of_birth = ?,
            gender = ?,
            blood_group = ?,
            conditions = ?,
            allergies = ?,
            emergency_contact = ?,
            ai_health_score = ?,
            ai_score_delta = ?,
            ai_score_updated_at = ?,
            updated_at = ?
        WHERE id = ?
        """,
        (
            "Shivani Khanna",
            "1993-04-18",
            "female",
            "B+",
            '["Type 2 Diabetes Mellitus","Hypothyroidism","Borderline Hypertension"]',
            '["Sulfa drugs","Peanuts"]',
            '{"name":"Rohit Khanna","relation":"Spouse","phone":"9450012345"}',
            78,
            +3,
            NOW.isoformat(),
            NOW.isoformat(),
            pid,
        ),
    )

    # ── 3. Vitals — 10 self-recorded + nurse-recorded readings ──────
    print("[3/9] Seeding 10 vitals readings…")
    vitals_plan = [
        # (days_ago, sys, dia, sugar, hr, spo2, weight, recorded_by)
        (88, 132, 86, 162, 78, 97, 63.2, "nurse"),
        (76, 128, 84, 148, 76, 98, 63.0, "nurse"),
        (62, 126, 82, 138, 74, 98, 62.7, "patient"),
        (48, 124, 82, 132, 74, 98, 62.5, "nurse"),
        (35, 122, 80, 124, 72, 99, 62.4, "patient"),
        (24, 120, 78, 118, 72, 98, 62.2, "patient"),
        (16, 118, 78, 112, 70, 99, 62.0, "patient"),
        ( 9, 120, 80, 108, 71, 99, 62.0, "patient"),
        ( 4, 122, 80, 116, 73, 98, 62.1, "patient"),
        ( 1, 120, 78, 104, 70, 99, 61.9, "patient"),
    ]
    for days_ago, sys_bp, dia_bp, sugar, hr, spo2, weight, who in vitals_plan:
        cur.execute(
            """
            INSERT INTO vitals (
              id, patient_id, recorded_at, bp_systolic, bp_diastolic,
              blood_sugar, heart_rate, spo2, weight_kg, recorded_by,
              created_at, updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                _new_id(), pid, _dt(-days_ago, 7, 30).isoformat(),
                sys_bp, dia_bp, sugar, hr, spo2,
                float(weight), who,
                NOW.isoformat(), NOW.isoformat(),
            ),
        )

    # ── 4. Encounters (3 past visits to anchor everything else) ─────
    print("[4/9] Seeding 3 encounters + diagnoses…")
    enc_90  = _new_id()
    enc_45  = _new_id()
    enc_7   = _new_id()
    encounters = [
        # (enc_id, doc_id, days_ago, kind, primary_dx_code, primary_dx_en)
        (enc_90, endo_doc_id, 90, "opd", "E11.9",  "Type 2 Diabetes Mellitus, follow-up"),
        (enc_45, endo_doc_id, 45, "opd", "E03.9",  "Hypothyroidism, controlled"),
        (enc_7,  gp_doc_id,    7, "opd", "J11.1",  "Acute viral upper respiratory infection"),
    ]
    for enc_id, doc_id, days_ago, kind, dx_code, dx_en in encounters:
        started = _dt(-days_ago, 10, 30)
        ended   = started + timedelta(minutes=25)
        cur.execute(
            """
            INSERT INTO encounters (
              id, patient_id, doctor_id, appointment_id, hospital_id,
              encounter_type, status, started_at, ended_at,
              created_at, updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?)
            """,
            (enc_id, pid, doc_id, None, hospital_id,
             kind.lower(), "completed", started.isoformat(), ended.isoformat(),
             NOW.isoformat(), NOW.isoformat()),
        )
        cur.execute(
            """
            INSERT INTO diagnoses (
              id, encounter_id, icd10_code, description_en, is_primary,
              created_at, updated_at
            ) VALUES (?,?,?,?,?,?,?)
            """,
            (_new_id(), enc_id, dx_code, dx_en, 1, NOW.isoformat(), NOW.isoformat()),
        )

    # ── 5. Active + historical medications (7 total) ────────────────
    print("[5/9] Seeding 7 medications (5 active + 2 completed)…")
    meds = [
        # (name, generic, dose, freq, with_food, status, refill_due, days_prescribed_ago, valid_days)
        ("Metformin",      "Metformin HCl",      "500 mg", "Twice daily",  1, "active",    0, 90, 180),
        ("Eltroxin",       "Levothyroxine Na",   "50 mcg", "Once daily — morning, empty stomach", 0, "active", 0, 90, 180),
        ("Atorvastatin",   "Atorvastatin Ca",    "10 mg",  "Once daily — bedtime", 0, "active", 1, 45, 90),
        ("Calcirol",       "Cholecalciferol",    "60,000 IU", "Once weekly", 1, "active",  0, 45, 90),
        ("Becosules Z",    "Vitamin B complex",  "1 cap",  "Once daily",   1, "active",   0, 45, 90),
        ("Paracetamol",    "Paracetamol",        "650 mg", "Three times daily (SOS)", 1, "completed", 0,  7,  5),
        ("Cetirizine",     "Cetirizine HCl",     "10 mg",  "Once daily — bedtime", 0, "completed", 0,  7,  5),
    ]
    for name, generic, dose, freq, with_food, status, refill_due, prescribed_ago, valid_days in meds:
        cur.execute(
            """
            INSERT INTO medications (
              id, patient_id, prescribed_by, name, generic_name,
              dose, frequency, with_food, status, refill_due,
              prescribed_at, valid_until, created_at, updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                _new_id(), pid,
                gp_doc_id if status == "completed" else endo_doc_id,
                name, generic, dose, freq,
                int(with_food), status, int(refill_due),
                _d(-prescribed_ago).isoformat(),
                _d(-prescribed_ago + valid_days).isoformat(),
                NOW.isoformat(), NOW.isoformat(),
            ),
        )

    # ── 6. Prescriptions + items (3 total, one per encounter) ────────
    print("[6/9] Seeding 3 prescriptions (linked to encounters)…")
    prescriptions = [
        {
            "enc": enc_90, "doc": endo_doc_id, "days_ago": 90,
            "items": [
                ("Metformin",    "Metformin HCl",    "500 mg", "Twice daily — with breakfast and dinner", 180, "ORAL", True),
                ("Eltroxin",     "Levothyroxine Na", "50 mcg", "Once daily — morning, empty stomach",     180, "ORAL", False),
            ],
            "notes": "Continue current regimen. Repeat HbA1c after 3 months. Maintain low-carb dinner.",
        },
        {
            "enc": enc_45, "doc": endo_doc_id, "days_ago": 45,
            "items": [
                ("Atorvastatin", "Atorvastatin Ca",  "10 mg",  "Once daily — bedtime",          90, "ORAL", False),
                ("Calcirol",     "Cholecalciferol",  "60,000 IU", "Once weekly — Sunday morning", 90, "ORAL", True),
                ("Becosules Z",  "Vitamin B complex", "1 cap", "Once daily — after lunch",       90, "ORAL", True),
            ],
            "notes": "Borderline LDL — start statin. Vitamin D was deficient; supplement weekly.",
        },
        {
            "enc": enc_7,  "doc": gp_doc_id,   "days_ago": 7,
            "items": [
                ("Paracetamol", "Paracetamol",    "650 mg", "Every 6 hours if fever > 100°F", 5, "ORAL", True),
                ("Cetirizine",  "Cetirizine HCl", "10 mg",  "Once daily at bedtime",          5, "ORAL", False),
            ],
            "notes": "Viral URI. Plenty of fluids, rest. Return if fever > 3 days or breathing difficulty.",
        },
    ]
    for p in prescriptions:
        pres_id = _new_id()
        cur.execute(
            """
            INSERT INTO prescriptions (
              id, patient_id, doctor_id, encounter_id, hospital_id,
              status, refills_remaining, valid_until, notes,
              prescribed_at, created_at, updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (pres_id, pid, p["doc"], p["enc"], hospital_id,
             "active", 2, _d(-p["days_ago"] + 90).isoformat(),
             p["notes"], _d(-p["days_ago"]).isoformat(),
             NOW.isoformat(), NOW.isoformat()),
        )
        for drug, generic, dosage, freq, dur, route, food in p["items"]:
            cur.execute(
                """
                INSERT INTO prescription_items (
                  id, prescription_id, drug_name, generic_name,
                  dosage, frequency, duration_days, route, with_food,
                  instructions_en, created_at, updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (_new_id(), pres_id, drug, generic, dosage, freq,
                 dur, route, int(food),
                 "Take as prescribed. Contact us if side effects.",
                 NOW.isoformat(), NOW.isoformat()),
            )

    # ── 7. Lab Reports (4 reports, results, AI summaries) ───────────
    print("[7/9] Seeding 4 lab reports + result items…")
    lab_plan = [
        {
            "panel": "Comprehensive Metabolic Panel + HbA1c",
            "panel_hi": "व्यापक मेटाबोलिक पैनल + HbA1c",
            "days_ago": 90, "ordered_by": endo_doc_id,
            "items": [
                ("4548-4",  "HbA1c",                  "%",    7.4,  4.0, 5.6,  "HIGH"),
                ("1558-6",  "Fasting Blood Sugar",    "mg/dL",148, 70,  100, "HIGH"),
                ("2093-3",  "Total Cholesterol",      "mg/dL",212, 0,   200, "HIGH"),
                ("13457-7", "LDL Cholesterol",        "mg/dL",138, 0,   100, "HIGH"),
                ("2085-9",  "HDL Cholesterol",        "mg/dL",46,  40,  60,  "NORMAL"),
                ("2571-8",  "Triglycerides",          "mg/dL",172, 0,   150, "HIGH"),
                ("2160-0",  "Serum Creatinine",       "mg/dL",0.8, 0.6, 1.1, "NORMAL"),
                ("1742-6",  "ALT (SGPT)",             "U/L",  28,  0,   40,  "NORMAL"),
            ],
            "summary_en": (
                "HbA1c 7.4% — needs tighter control. Cholesterol panel flags "
                "borderline LDL and triglycerides. Liver + kidney function "
                "within range. Action: continue Metformin, low-carb dinners, "
                "consider statin at next visit."
            ),
            "summary_hi": (
                "HbA1c 7.4% — और बेहतर नियंत्रण आवश्यक। कोलेस्ट्रॉल और "
                "ट्राइग्लिसराइड्स थोड़े बढ़े हैं। लिवर व किडनी सामान्य। "
                "मेटफॉर्मिन जारी रखें; रात का खाना कम कार्ब्स का लें।"
            ),
            "has_critical": False,
        },
        {
            "panel": "Thyroid Profile",
            "panel_hi": "थायरॉइड प्रोफाइल",
            "days_ago": 45, "ordered_by": endo_doc_id,
            "items": [
                ("3016-3", "TSH",          "µIU/mL",  3.2,  0.4, 4.5, "NORMAL"),
                ("3053-6", "Free T3",      "pg/mL",   3.1,  2.3, 4.2, "NORMAL"),
                ("3024-7", "Free T4",      "ng/dL",   1.2,  0.8, 1.8, "NORMAL"),
                ("83107-0","Vitamin D",    "ng/mL",   18,   30,  100, "LOW"),
                ("2284-8", "Vitamin B12",  "pg/mL",   312,  200, 900, "NORMAL"),
            ],
            "summary_en": (
                "Thyroid stable on Levothyroxine 50 mcg. Vitamin D is "
                "deficient — start Calcirol 60,000 IU weekly. B12 within range."
            ),
            "summary_hi": (
                "Levothyroxine 50 mcg पर थायरॉइड स्थिर। विटामिन डी कम है — "
                "Calcirol 60,000 IU सप्ताह में एक बार लें। B12 सामान्य।"
            ),
            "has_critical": False,
        },
        {
            "panel": "HbA1c + Lipid Repeat",
            "panel_hi": "HbA1c + लिपिड पुनः",
            "days_ago": 14, "ordered_by": endo_doc_id,
            "items": [
                ("4548-4",  "HbA1c",                "%",    6.6, 4.0, 5.6,  "HIGH"),
                ("1558-6",  "Fasting Blood Sugar",  "mg/dL", 112, 70, 100, "HIGH"),
                ("13457-7", "LDL Cholesterol",      "mg/dL", 108, 0,  100, "HIGH"),
                ("2571-8",  "Triglycerides",        "mg/dL", 142, 0,  150, "NORMAL"),
            ],
            "summary_en": (
                "Excellent improvement! HbA1c dropped from 7.4% → 6.6% in "
                "3 months. LDL nearly at target with Atorvastatin. Maintain "
                "current regimen."
            ),
            "summary_hi": (
                "बहुत अच्छा सुधार! HbA1c 7.4% → 6.6% तीन महीनों में। "
                "Atorvastatin से LDL लगभग लक्ष्य पर। दवाएँ जारी रखें।"
            ),
            "has_critical": False,
        },
        {
            "panel": "CBC + CRP",
            "panel_hi": "सम्पूर्ण रक्त गणना + CRP",
            "days_ago": 3, "ordered_by": gp_doc_id,
            "items": [
                ("789-8",   "Haemoglobin",            "g/dL", 12.4, 12.0, 15.5, "NORMAL"),
                ("6690-2",  "Total WBC",              "/µL",  9800, 4000, 11000, "NORMAL"),
                ("777-3",   "Platelet Count",         "/µL",  238000, 150000, 450000, "NORMAL"),
                ("1988-5",  "C-Reactive Protein",     "mg/L", 12.4, 0,    5,   "HIGH"),
            ],
            "summary_en": (
                "Mildly elevated CRP consistent with the recent viral "
                "infection. Haematology counts are normal. No bacterial "
                "infection markers — continue symptomatic treatment."
            ),
            "summary_hi": (
                "हाल के वायरल संक्रमण के अनुरूप CRP थोड़ा बढ़ा है। "
                "रक्त गणना सामान्य। बैक्टीरियल संक्रमण नहीं — लक्षणानुसार "
                "इलाज जारी रखें।"
            ),
            "has_critical": False,
        },
    ]
    for lab in lab_plan:
        lab_id = _new_id()
        report_date = _d(-lab["days_ago"]).isoformat()
        released_dt = _dt(-lab["days_ago"] + 1, 14, 0).isoformat()
        cur.execute(
            """
            INSERT INTO lab_reports (
              id, patient_id, encounter_id, ordered_by, hospital_id,
              panel_name, panel_name_hi, status, report_date,
              released_at, released_by, has_critical,
              created_at, updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (lab_id, pid, None, lab["ordered_by"], hospital_id,
             lab["panel"], lab["panel_hi"], "released",
             report_date, released_dt, lab["ordered_by"],
             int(lab["has_critical"]),
             NOW.isoformat(), NOW.isoformat()),
        )
        for loinc, name, unit, value, rmin, rmax, status in lab["items"]:
            cur.execute(
                """
                INSERT INTO lab_result_items (
                  id, lab_report_id, loinc_code, test_name_en,
                  value, unit, reference_min, reference_max, status,
                  method, created_at, updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (_new_id(), lab_id, loinc, name,
                 float(value), unit, rmin, rmax, status.lower(),
                 "Automated analyser",
                 NOW.isoformat(), NOW.isoformat()),
            )
        cur.execute(
            """
            INSERT INTO lab_report_summaries (
              id, lab_report_id, summary_en, summary_hi,
              generated_at, source_hash, created_at, updated_at
            ) VALUES (?,?,?,?,?,?,?,?)
            """,
            (_new_id(), lab_id, lab["summary_en"], lab["summary_hi"],
             released_dt, None, NOW.isoformat(), NOW.isoformat()),
        )

    # ── 8. Appointments (3 past + 1 upcoming) + grab a real slot ─────
    print("[8/9] Seeding 4 appointments…")
    # For each appointment we either book an existing free slot or
    # synthesize a slot row so the FK is real.
    def _book_slot(doctor_id: str, on_date: date, hh: int, mm: int) -> str:
        slot = cur.execute(
            "SELECT id FROM slots WHERE doctor_id = ? AND date = ? "
            "AND is_booked = 0 LIMIT 1",
            (doctor_id, on_date.isoformat()),
        ).fetchone()
        if slot:
            return slot["id"]
        # Synthesize a slot — needed only for past dates that the seeder
        # never generated. Bound to the doctor + date so it never collides.
        sid = _new_id()
        start_t = time(hh, mm).strftime("%H:%M:%S")
        end_t   = time(hh, mm + 15 if mm < 45 else 0).strftime("%H:%M:%S")
        cur.execute(
            """
            INSERT INTO slots (
              id, doctor_id, date, start_time, end_time,
              is_booked, appointment_id, created_at, updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?)
            """,
            (sid, doctor_id, on_date.isoformat(), start_t, end_t,
             0, None, NOW.isoformat(), NOW.isoformat()),
        )
        return sid

    appt_plan = [
        # (days_offset, doc_id, type, status, chief_complaint, hh, mm)
        (-90, endo_doc_id, "opd", "completed", "Diabetes follow-up & HbA1c review",          10, 30),
        (-45, endo_doc_id, "opd", "completed", "Thyroid + lipid review; vitamin D deficiency", 11, 0),
        ( -7, gp_doc_id,   "opd", "completed", "Fever, body ache, sore throat — 3 days",      16, 15),
        (+10, endo_doc_id, "opd", "confirmed", "Quarterly HbA1c review",                       9, 30),
    ]
    for days_offset, doc_id, atype, status, complaint, hh, mm in appt_plan:
        appt_id = _new_id()
        slot_id = _book_slot(doc_id, _d(days_offset), hh, mm)
        cur.execute(
            """
            INSERT INTO appointments (
              id, patient_id, doctor_id, slot_id, hospital_id,
              type, status, chief_complaint, appointment_date,
              appointment_time, created_at, updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (appt_id, pid, doc_id, slot_id, hospital_id,
             atype, status, complaint,
             _d(days_offset).isoformat(),
             time(hh, mm).strftime("%H:%M:%S"),
             NOW.isoformat(), NOW.isoformat()),
        )
        cur.execute(
            "UPDATE slots SET is_booked=1, appointment_id=? WHERE id=?",
            (appt_id, slot_id),
        )

    # ── 9. Invoices + line items + payments + notifications ──────────
    print("[9/9] Seeding invoices, payments, and notifications…")
    # Six invoices — three paid, two pending, one partially-paid
    inv_plan = [
        {
            "days_ago": 90, "status": "paid",
            "items": [("OPD Consultation — Endocrinology", "consultation", 1, 800.0)],
            "discount": 0, "tax": 0, "paid_method": "upi",
        },
        {
            "days_ago": 89, "status": "paid",
            "items": [
                ("Comprehensive Metabolic Panel + HbA1c", "lab", 1, 2200.0),
                ("Lipid Profile", "lab", 1, 950.0),
                ("Sample collection charge", "lab", 1, 100.0),
            ],
            "discount": 0, "tax": 0, "paid_method": "upi",
        },
        {
            "days_ago": 45, "status": "paid",
            "items": [
                ("OPD Consultation — Endocrinology (follow-up)", "consultation", 1, 600.0),
                ("Thyroid Profile", "lab", 1, 950.0),
                ("Vitamin D + B12", "lab", 1, 1450.0),
            ],
            "discount": 100, "tax": 0, "paid_method": "card",
        },
        {
            "days_ago": 14, "status": "paid",
            "items": [
                ("HbA1c repeat", "lab", 1, 650.0),
                ("Lipid Profile repeat", "lab", 1, 950.0),
            ],
            "discount": 0, "tax": 0, "paid_method": "upi",
        },
        {
            "days_ago": 7, "status": "partial",
            "items": [
                ("OPD Consultation — General Medicine", "consultation", 1, 500.0),
                ("Pharmacy — Paracetamol, Cetirizine", "pharmacy", 1, 180.0),
            ],
            "discount": 0, "tax": 0, "paid_method": "cash", "partial_amt": 200.0,
        },
        {
            "days_ago": 3, "status": "unpaid",
            "items": [
                ("CBC + CRP panel", "lab", 1, 1100.0),
                ("Sample collection charge", "lab", 1, 100.0),
            ],
            "discount": 0, "tax": 0, "paid_method": None,
        },
    ]
    # Money invariant (E1): store integer paise. Plan figures are in rupees.
    def _p(rupees: float) -> int:
        return round(rupees * 100)

    inv_counter = 1
    for plan in inv_plan:
        inv_id = _new_id()
        subtotal = sum(qty * price for _, _, qty, price in plan["items"])
        total = subtotal - plan["discount"] + plan["tax"]
        amount_paid = (
            total            if plan["status"] == "paid"    else
            plan.get("partial_amt", 0) if plan["status"] == "partial" else
            0
        )
        invoice_number = f"INV-2026-{inv_counter:05d}"
        cur.execute(
            """
            INSERT INTO invoices (
              id, patient_id, hospital_id, status, subtotal,
              discount, tax, total, amount_paid, due_date,
              invoice_date, invoice_number, created_at, updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (inv_id, pid, hospital_id, plan["status"], _p(subtotal),
             _p(plan["discount"]), _p(plan["tax"]), _p(total), _p(amount_paid),
             _d(-plan["days_ago"] + 15).isoformat(),
             _d(-plan["days_ago"]).isoformat(),
             invoice_number, NOW.isoformat(), NOW.isoformat()),
        )
        for desc, cat, qty, price in plan["items"]:
            cur.execute(
                """
                INSERT INTO invoice_line_items (
                  id, invoice_id, description, category, quantity,
                  unit_price, total, created_at, updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?)
                """,
                (_new_id(), inv_id, desc, cat, qty, _p(price), _p(qty * price),
                 NOW.isoformat(), NOW.isoformat()),
            )
        if plan["status"] in ("paid", "partial") and plan["paid_method"]:
            cur.execute(
                """
                INSERT INTO payments (
                  id, invoice_id, amount, method, reference_no,
                  receipt_no, paid_at, created_at, updated_at
                ) VALUES (?,?,?,?,?,?,?,?,?)
                """,
                (_new_id(), inv_id, _p(amount_paid), plan["paid_method"],
                 f"REF{uuid.uuid4().hex[:10].upper()}",
                 f"RCPT-{inv_counter:05d}",
                 _dt(-plan["days_ago"] + 1, 12, 30).isoformat(),
                 NOW.isoformat(), NOW.isoformat()),
            )
        inv_counter += 1

    # Notifications — 10 entries spanning recent events.
    notif_plan = [
        # (days_ago, event_type, title_en, message_en, action_url, read?)
        ( 0, "appointment_reminder",
         "Upcoming endocrinology appointment in 10 days",
         "Reminder: HbA1c follow-up with Dr. Arvind Patel on " + _d(10).strftime("%d %b") + " at 09:30 AM.",
         "/portal/appointments", False),
        ( 1, "lab_report_ready",
         "Your CBC + CRP report is ready",
         "Results from your recent panel are available. AI summary suggests viral infection markers only.",
         "/portal/reports", False),
        ( 2, "ai_health_summary",
         "Your AI health score improved by +3",
         "Great progress! HbA1c dropped from 7.4% to 6.6%. Keep up the low-carb dinners.",
         "/portal", False),
        ( 4, "refill_reminder",
         "Atorvastatin refill due in 7 days",
         "Tap to request a refill via your endocrinologist or visit any Regency pharmacy.",
         "/portal/medications", True),
        ( 7, "invoice_pending",
         "Invoice INV-2026-00005 needs ₹480 payment",
         "Partial payment received. Please complete the balance to avoid follow-up calls.",
         "/portal/billing", True),
        ( 8, "prescription_ready",
         "New prescription added to your records",
         "Dr. Sunita Sharma prescribed Paracetamol + Cetirizine for your recent visit.",
         "/portal/prescriptions", True),
        (14, "lab_report_ready",
         "Your HbA1c repeat result is ready",
         "Excellent — HbA1c is now 6.6%, down from 7.4%. Continue current regimen.",
         "/portal/reports", True),
        (20, "medication_reminder",
         "Did you take your evening Metformin?",
         "Daily reminder for 8:00 PM dose. Tap to confirm in the medications screen.",
         "/portal/medications", True),
        (45, "appointment_completed",
         "Visit with Dr. Arvind Patel completed",
         "Your follow-up on " + _d(-45).strftime("%d %b") + " is on record. Prescription updated.",
         "/portal/appointments", True),
        (60, "welcome",
         "Welcome to Regency Patient Portal",
         "Hi Shivani — track your vitals, prescriptions, and bookings all in one place.",
         "/portal", True),
    ]
    for days_ago, etype, title, msg, url, read in notif_plan:
        sent_at = _dt(-days_ago, 9, 0)
        cur.execute(
            """
            INSERT INTO notifications (
              id, user_id, event_type, channel, title_en, message_en,
              status, sent_at, read_at, action_url, created_at, updated_at
            ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (_new_id(), uid, etype, "in_app", title, msg,
             "read" if read else "sent",
             sent_at.isoformat(),
             sent_at.isoformat() if read else None,
             url, NOW.isoformat(), NOW.isoformat()),
        )

    con.commit()

    # ── Summary ──────────────────────────────────────────────────────
    counts = {
        "vitals":         cur.execute("SELECT COUNT(*) FROM vitals WHERE patient_id=?", (pid,)).fetchone()[0],
        "medications":    cur.execute("SELECT COUNT(*) FROM medications WHERE patient_id=?", (pid,)).fetchone()[0],
        "prescriptions":  cur.execute("SELECT COUNT(*) FROM prescriptions WHERE patient_id=?", (pid,)).fetchone()[0],
        "lab_reports":    cur.execute("SELECT COUNT(*) FROM lab_reports WHERE patient_id=?", (pid,)).fetchone()[0],
        "appointments":   cur.execute("SELECT COUNT(*) FROM appointments WHERE patient_id=?", (pid,)).fetchone()[0],
        "encounters":     cur.execute("SELECT COUNT(*) FROM encounters WHERE patient_id=?", (pid,)).fetchone()[0],
        "invoices":       cur.execute("SELECT COUNT(*) FROM invoices WHERE patient_id=?", (pid,)).fetchone()[0],
        "notifications":  cur.execute("SELECT COUNT(*) FROM notifications WHERE user_id=?", (uid,)).fetchone()[0],
    }
    print("\n== Seeded counts for Shivani Khanna ==")
    for k, v in counts.items():
        print(f"  {k:15s} {v}")
    con.close()
    print("\nDone.")


if __name__ == "__main__":
    main()
