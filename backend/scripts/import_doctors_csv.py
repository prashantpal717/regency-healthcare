"""One-shot importer: replace the seeded doctor roster with a real-world CSV.

Run from the backend directory:

    python -m scripts.import_doctors_csv "C:\\Users\\<you>\\Downloads\\regency_doctors_dataset_hindi.csv"

What it does (in a single transaction wherever the dialect allows):

  1. **Resolves every CSV row**
     - Hospital ID: accepted as-is if it exists in the DB; CSV typos
       (e.g. Lucknow's 33-char ID) are remapped to the matching real ID by
       slug.
     - Specialty ID: accepted as-is if it exists; otherwise the
       parenthetical in `qualification` (e.g. `"MD, DM (Cardiology)"`) is
       parsed and matched against either an existing DB specialty
       (case-insensitive, with synonym table) or queued as a NEW specialty
       row to insert. Rows whose qualification has no parenthetical hint
       are dropped — they cannot be safely classified.

  2. **Wipes everything that depends on doctors**
     - appointments + slots
     - prescription_fulfillments + prescription_items + refill_requests + prescriptions
     - encounters (consultation_notes + diagnoses cascade via FKs)
     - medications.prescribed_by → NULL (medication rows themselves preserved)
     - users with role=doctor (the staff portal accounts seeded earlier)
     - doctors rows themselves

  3. **Inserts new specialty rows** for unknown CSV IDs (Plastic Surgery,
     Dermatology, Neurosurgery, ENT, etc.). Slug + icon assigned from a
     curated table; bilingual name + sort_order auto-filled.

  4. **Creates one User + Doctor per CSV row**
     - User: role=doctor, email=`first.last@regencyhealth.co.in`,
       password=bcrypt(`First@4321`). The CSV's own `user_id` column is
       ignored because those UUIDs don't exist in our users table.
     - Doctor: copies every CSV field, generates a unique 5-digit
       `registration_number` (10000-99999, retries on collision).

  5. **Regenerates a 14-day slot window** for every imported doctor, using
     the same time-slot grid as seed.py so the booking flow keeps working.

The script is destructive — it deletes seeded appointments + slots
before reloading. It is **safe to re-run**: each run rebuilds the
doctor roster from scratch.

After running, re-seed credentials are printed to stdout (one block per
hospital) so QA can copy-paste doctor logins.
"""
from __future__ import annotations

import argparse
import asyncio
import csv
import io
import json
import os
import random
import re
import sys
import uuid
from collections import defaultdict
from datetime import date, time, timedelta
from typing import Any

# UTF-8 console on Windows so Hindi bio text doesn't blow up the print loop
if sys.platform == "win32":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

# Bootstrap so `app.*` imports resolve when running from backend/.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import delete, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import AsyncSessionLocal
from app.models.appointment import Appointment
from app.models.doctor import Doctor
from app.models.hospital import Hospital
from app.models.medication import Medication
from app.models.slot import Slot
from app.models.specialty import Specialty
from app.models.user import User, UserRole
from app.services.auth_service import hash_password


# ── Configuration ──────────────────────────────────────────────────────────

DEFAULT_DOCTOR_PASSWORD_SUFFIX = "@4321"  # `Firstname@4321`

# Specialty-name normaliser: the value (slug) is looked up against the DB.
# Anything not in this map is treated as a brand-new specialty.
QUAL_TO_DB_SLUG: dict[str, str] = {
    # Cardiology family
    "cardiology": "cardiology",
    "interventional cardiology": "cardiology",
    # Neurology family
    "neurology": "neurology",
    # Orthopedics family
    "orthopedics": "orthopedics",
    "orthopaedics": "orthopedics",
    # Gastro family (medical, not surgical)
    "gastroenterology": "gastroenterology",
    # Pulmonary family
    "pulmonology": "pulmonology",
    "pulmonary medicine": "pulmonology",
    "respiratory diseases": "pulmonology",
    # Endocrinology
    "endocrinology": "endocrinology",
    # Nephrology
    "nephrology": "nephrology",
    # Oncology family
    "oncology": "oncology",
    "medical oncology": "oncology",
    "radiation oncology": "oncology",
    # Gynecology family
    "gynecology": "gynecology",
    "gynaecology": "gynecology",
    "obstetrics & gynecology": "gynecology",
    "obstetrics and gynecology": "gynecology",
    "o&g": "gynecology",
    # Pediatrics
    "pediatrics": "pediatrics",
    "paediatrics": "pediatrics",
    "dch": "pediatrics",  # Diploma in Child Health
    # General medicine
    "general medicine": "general-medicine",
    "internal medicine": "general-medicine",
    "medicine": "general-medicine",
    # Emergency
    "emergency medicine": "emergency",
}

# Specialties not in the seeded set — these are inserted into `specialties`.
# Keyed by the inferred name (from CSV qualification parenthetical),
# normalised case-insensitively before lookup.
NEW_SPECIALTIES: dict[str, dict[str, Any]] = {
    "plastic surgery": dict(
        slug="plastic-surgery",
        name_en="Plastic Surgery",
        name_hi="प्लास्टिक सर्जरी",
        icon_name="scissors",
        sort_order=13,
        description_en="Reconstructive and cosmetic surgical care.",
        description_hi="पुनर्निर्माण और कॉस्मेटिक शल्य चिकित्सा देखभाल।",
    ),
    "dermatology, venereology & leprosy": dict(
        slug="dermatology",
        name_en="Dermatology",
        name_hi="त्वचा रोग",
        icon_name="hand",
        sort_order=14,
        description_en="Skin, hair and nail conditions, plus venereology.",
        description_hi="त्वचा, बाल और नाखून संबंधी रोग।",
    ),
    "neurosurgery": dict(
        slug="neurosurgery",
        name_en="Neurosurgery",
        name_hi="न्यूरोसर्जरी",
        icon_name="brain",
        sort_order=15,
        description_en="Surgical care for brain, spine and nervous system disorders.",
        description_hi="मस्तिष्क, रीढ़ और तंत्रिका तंत्र विकारों की शल्य चिकित्सा।",
    ),
    "radiodiagnosis": dict(
        slug="radiology",
        name_en="Radiology",
        name_hi="रेडियोलॉजी",
        icon_name="scan",
        sort_order=16,
        description_en="X-ray, CT, MRI and ultrasound imaging.",
        description_hi="एक्स-रे, सीटी, एमआरआई और अल्ट्रासाउंड इमेजिंग।",
    ),
    "ophthalmology": dict(
        slug="ophthalmology",
        name_en="Ophthalmology",
        name_hi="नेत्र रोग",
        icon_name="eye",
        sort_order=17,
        description_en="Eye care, cataract surgery, retinal disease management.",
        description_hi="आंखों की देखभाल, मोतियाबिंद सर्जरी, रेटिना रोग प्रबंधन।",
    ),
    "surgical gastroenterology": dict(
        slug="surgical-gastroenterology",
        name_en="Surgical Gastroenterology",
        name_hi="शल्य जठरांत्र विज्ञान",
        icon_name="activity",
        sort_order=18,
        description_en="Surgical management of GI tract, liver and pancreas.",
        description_hi="जठरांत्र पथ, यकृत और अग्न्याशय की शल्य चिकित्सा।",
    ),
    "clinical immunology & rheumatology": dict(
        slug="rheumatology",
        name_en="Rheumatology",
        name_hi="रूमेटोलॉजी",
        icon_name="bone",
        sort_order=19,
        description_en="Autoimmune, joint and connective-tissue disorders.",
        description_hi="ऑटोइम्यून, जोड़ों और संयोजी ऊतक विकार।",
    ),
    "ent - aiims": dict(
        slug="ent",
        name_en="ENT",
        name_hi="कान, नाक, गला",
        icon_name="ear",
        sort_order=20,
        description_en="Ear, nose, throat and head-and-neck surgery.",
        description_hi="कान, नाक, गला और सिर-गर्दन शल्य चिकित्सा।",
    ),
    "pathology": dict(
        slug="pathology",
        name_en="Pathology",
        name_hi="विकृति विज्ञान",
        icon_name="microscope",
        sort_order=21,
        description_en="Laboratory diagnosis of disease via tissue and fluid analysis.",
        description_hi="ऊतक और तरल विश्लेषण के माध्यम से रोग का प्रयोगशाला निदान।",
    ),
    "urology": dict(
        slug="urology",
        name_en="Urology",
        name_hi="मूत्र रोग",
        icon_name="droplet",
        sort_order=22,
        description_en="Urinary tract and male reproductive surgery and care.",
        description_hi="मूत्र पथ और पुरुष प्रजनन शल्य चिकित्सा और देखभाल।",
    ),
    "laser & aesthetic dentistry": dict(
        slug="dentistry",
        name_en="Dentistry",
        name_hi="दंत चिकित्सा",
        icon_name="smile",
        sort_order=23,
        description_en="Oral health, restorative and aesthetic dental procedures.",
        description_hi="मौखिक स्वास्थ्य, पुनर्स्थापनात्मक और सौंदर्य संबंधी दंत प्रक्रियाएं।",
    ),
}

# Standard time-slot grid (matches seed.py's `seed_slots`).
SLOT_TIMES = [
    (time(9, 0),  time(9, 30)),
    (time(9, 30), time(10, 0)),
    (time(10, 0), time(10, 30)),
    (time(10, 30), time(11, 0)),
    (time(11, 0), time(11, 30)),
    (time(14, 0), time(14, 30)),
    (time(14, 30), time(15, 0)),
    (time(15, 0), time(15, 30)),
    (time(15, 30), time(16, 0)),
    (time(16, 0), time(16, 30)),
]
DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


# ── Helpers ────────────────────────────────────────────────────────────────


def parse_qualification_specialty(qual: str) -> str | None:
    """Pull the parenthetical specialty hint out of `'MD, DM (Cardiology)'`.

    Returns the specialty name as written, or None if no parenthetical exists.
    """
    m = re.search(r"\(([^)]+)\)", qual or "")
    if not m:
        return None
    inner = m.group(1).strip()
    # Some rows say `(MCh)` — a degree, not a specialty. Reject anything
    # that looks like a credential abbreviation (all-caps, short).
    if inner.isupper() and len(inner) <= 5:
        return None
    return inner


def doctor_credentials(full_name: str, taken_emails: set[str]) -> tuple[str, str]:
    """Generate (email, plaintext password) for a doctor, dedup-safe.

    Same pattern as the existing seed.py:
        "Dr. Ramesh Kumar"  →  ramesh.kumar@regencyhealth.co.in / Ramesh@4321

    If the candidate email already exists in `taken_emails`, suffix `-2`,
    `-3`, ... until unique. This handles namesakes (two "Dr. Anjali Sharma").
    """
    parts = [p for p in full_name.replace(".", "").split() if p.lower() != "dr"]
    if not parts:
        parts = ["doctor"]
    base = ".".join(p.lower() for p in parts)
    candidate = f"{base}@regencyhealth.co.in"
    n = 2
    while candidate in taken_emails:
        candidate = f"{base}-{n}@regencyhealth.co.in"
        n += 1
    taken_emails.add(candidate)
    password = parts[0].capitalize() + DEFAULT_DOCTOR_PASSWORD_SUFFIX
    return candidate, password


def parse_json_array(raw: str | None) -> list[str]:
    """CSV cells are JSON-encoded arrays — `'["Mon", "Wed"]'`. Tolerate junk."""
    if not raw:
        return []
    try:
        out = json.loads(raw)
        return [str(x) for x in out] if isinstance(out, list) else []
    except Exception:
        return []


def generate_registration_number(taken: set[str]) -> str:
    """5-digit string, unique against the running `taken` set. Retries on collision."""
    while True:
        candidate = f"{random.randint(10_000, 99_999):05d}"
        if candidate not in taken:
            taken.add(candidate)
            return candidate


# ── Resolvers ──────────────────────────────────────────────────────────────


async def load_hospital_index(db: AsyncSession) -> dict[str, Any]:
    """Return {hospital_id_hex_no_dashes → Hospital ORM object}."""
    hosps = (await db.execute(select(Hospital))).scalars().all()
    out: dict[str, Any] = {}
    for h in hosps:
        key = h.id.hex if hasattr(h.id, "hex") else str(h.id).replace("-", "")
        out[key] = h
    return out


async def load_specialty_index(db: AsyncSession) -> dict[str, Any]:
    """Return {(id|slug|name_en).lower → Specialty} for fast lookup."""
    specs = (await db.execute(select(Specialty))).scalars().all()
    idx: dict[str, Specialty] = {}
    for s in specs:
        sid = s.id.hex if hasattr(s.id, "hex") else str(s.id).replace("-", "")
        idx[sid] = s
        idx[s.slug.lower()] = s
        idx[s.name_en.lower()] = s
    return idx


def _edit_distance_le(a: str, b: str, max_d: int = 2) -> bool:
    """True iff a and b differ by ≤ max_d single-character edits.

    Tiny custom impl (no `Levenshtein` dep). Good enough for the small
    fixed-length UUIDs we compare here.
    """
    if abs(len(a) - len(b)) > max_d:
        return False
    # DP over the shorter dimension to keep memory tiny.
    if len(a) > len(b):
        a, b = b, a
    prev = list(range(len(a) + 1))
    for j, cb in enumerate(b, 1):
        cur = [j] + [0] * len(a)
        for i, ca in enumerate(a, 1):
            cur[i] = min(
                cur[i - 1] + 1,           # insertion
                prev[i] + 1,              # deletion
                prev[i - 1] + (ca != cb), # substitution
            )
        prev = cur
        if min(prev) > max_d:
            return False
    return prev[-1] <= max_d


def resolve_hospital(
    csv_hid: str,
    by_id: dict[str, Any],
    fallback: dict[str, Any] | None = None,
) -> Any:
    """Map CSV hospital_id → real Hospital.

    Resolution order:
      1. Exact 32-char hex match against the live DB.
      2. Levenshtein ≤2 fuzzy match — recovers from CSV typos that
         insert/delete a stray hex char (e.g. Lucknow's 33-char id).
      3. Positional ``fallback`` map — kicks in after the DB has been
         re-seeded with fresh random UUIDs (every ``python -m seed`` run
         rotates hospital IDs). Built once in ``build_hospital_fallback_map``
         by pairing unresolved CSV ids (sorted) with DB hospitals (sorted
         by city) so the assignment is deterministic across reruns.
    """
    cleaned = csv_hid.strip().lower().replace("-", "")
    if cleaned in by_id:
        return by_id[cleaned]
    # Fuzzy match: tolerate up to 2 char inserts / deletes / substitutions.
    # Lucknow's CSV ID has one extra inserted char so this catches it.
    for real_id_hex, real_obj in by_id.items():
        if _edit_distance_le(cleaned, real_id_hex, max_d=2):
            print(f"  [hospital] CSV id {csv_hid!r} → remapped to {real_obj.name_en} ({real_id_hex})")
            return real_obj
    # Positional fallback for re-seeded DBs.
    if fallback and cleaned in fallback:
        return fallback[cleaned]
    raise ValueError(f"Cannot resolve CSV hospital_id {csv_hid!r}")


def build_hospital_fallback_map(
    csv_rows: list[dict[str, str]],
    by_id: dict[str, Any],
) -> dict[str, Any]:
    """Build a deterministic CSV-hospital-id → DB-Hospital fallback map.

    Needed because ``backend/seed.py`` regenerates hospital UUIDs on every
    run, so previously-imported CSV files can no longer match by id or by
    Levenshtein distance. The pairing strategy:

      - Collect every distinct hospital_id in the CSV that does **not**
        resolve via exact-or-fuzzy match against the current DB.
      - Sort those unresolved ids lexicographically.
      - Sort current DB hospitals by ``city`` (alphabetical) — Gorakhpur,
        Kanpur, Lucknow for the three-hospital Regency footprint.
      - Pair them positionally. Result is stable across reruns as long
        as the same CSV and the same three DB hospitals are present.

    Returns ``{cleaned_csv_hid → Hospital}``. Empty if every CSV id
    already resolved.
    """
    # Collect unresolved unique CSV ids.
    unresolved: set[str] = set()
    for row in csv_rows:
        cleaned = (row.get("hospital_id", "") or "").strip().lower().replace("-", "")
        if not cleaned or cleaned in by_id:
            continue
        if any(_edit_distance_le(cleaned, real, max_d=2) for real in by_id):
            continue
        unresolved.add(cleaned)

    if not unresolved:
        return {}

    db_hosps_sorted = sorted(by_id.values(), key=lambda h: (h.city or "").lower())
    csv_ids_sorted = sorted(unresolved)

    if len(csv_ids_sorted) > len(db_hosps_sorted):
        print(
            f"  [hospital] WARNING: {len(csv_ids_sorted)} unresolved CSV "
            f"hospital ids but only {len(db_hosps_sorted)} DB hospitals; "
            "extras will be dropped."
        )

    mapping: dict[str, Any] = {}
    print("  [hospital] positional fallback (DB re-seeded, ids no longer match):")
    for csv_id, db_hosp in zip(csv_ids_sorted, db_hosps_sorted):
        mapping[csv_id] = db_hosp
        print(f"    CSV {csv_id} -> {db_hosp.name_en} ({db_hosp.city})")
    return mapping


def resolve_specialty(
    csv_sid: str,
    qualification: str,
    by_key: dict[str, Any],
) -> tuple[Any | None, str | None]:
    """Return (existing Specialty | None, new-specialty-key | None).

    Resolution order:
      1. Exact CSV specialty_id match in the DB.
      2. Qualification parenthetical hint (e.g. "MD, DM (Cardiology)")
         resolved via ``QUAL_TO_DB_SLUG`` or ``NEW_SPECIALTIES``.
      3. Partial-match the synonym table for noisy hints.
      4. **Fallback to General Medicine.** Real registries contain plenty
         of generalists whose qualifications read "MBBS, MD" with no
         specialty parenthetical at all. Dropping those rows was costing
         us ~23% of the dataset; routing them to General Medicine keeps
         them book-able (they correctly model OP-level GPs) and the
         specialty filter still surfaces them under the right umbrella.
         If the GM row is somehow missing from the DB we fall through to
         the legacy "drop" behaviour so the failure remains visible.
    """
    cleaned = csv_sid.strip().lower().replace("-", "")
    if cleaned in by_key:
        return by_key[cleaned], None

    hint = parse_qualification_specialty(qualification)

    if hint:
        hint_lc = hint.lower().strip()
        # First check the synonym table → existing DB row.
        db_slug = QUAL_TO_DB_SLUG.get(hint_lc)
        if db_slug and db_slug in by_key:
            return by_key[db_slug], None

        # Otherwise this is a NEW specialty — return its catalogue key.
        if hint_lc in NEW_SPECIALTIES:
            return None, hint_lc

        # Last resort — partial-match the synonym table
        # (e.g. "Cardiology, X" → cardiology).
        for synonym, slug in QUAL_TO_DB_SLUG.items():
            if synonym in hint_lc and slug in by_key:
                return by_key[slug], None

    # Default bucket for unknown / missing specialty hints. ``general-medicine``
    # is seeded by ``backend/seed.py`` so it should always be available.
    gm = by_key.get("general-medicine") or by_key.get("general medicine")
    if gm is not None:
        return gm, None

    # GM missing — surface as a drop so the importer log makes it obvious.
    return None, None


# ── Wipe phase ─────────────────────────────────────────────────────────────


async def wipe_dependent_data(db: AsyncSession) -> None:
    """Drop everything that holds a FK into doctors, in safe order."""

    print("  • clearing dependent tables …")
    # Tables that reference doctors directly OR transitively.
    # Order matters: leaves first.
    statements = [
        # Break links from invoices before deleting encounters
        "UPDATE invoices SET encounter_id = NULL WHERE encounter_id IS NOT NULL",
        # Prescription chain (leaves → root)
        "DELETE FROM prescription_fulfillments",
        "DELETE FROM prescription_items",
        "DELETE FROM refill_requests",
        "DELETE FROM prescriptions",
        # Lab reports (ordered_by → doctor)
        "DELETE FROM lab_report_summaries",
        "DELETE FROM lab_result_items",
        "DELETE FROM lab_reports",
        # SOAP notes
        "DELETE FROM soap_notes",
        # Appointment chain
        "DELETE FROM appointments",
        "DELETE FROM slots",
        # Encounter chain
        "DELETE FROM diagnoses",
        "DELETE FROM consultation_notes",
        "DELETE FROM encounters",
    ]
    for stmt in statements:
        try:
            await db.execute(text(stmt))
        except Exception as exc:
            # Some tables may not exist in older deployments — keep going.
            print(f"    (skipped) {stmt}: {exc.__class__.__name__}")

    # Medication.prescribed_by is nullable — relax the FK rather than wipe meds.
    await db.execute(
        text("UPDATE medications SET prescribed_by = NULL WHERE prescribed_by IS NOT NULL")
    )
    await db.execute(
        text("UPDATE health_records SET recorded_by = NULL WHERE recorded_by IS NOT NULL")
    )
    await db.execute(
        text("UPDATE reports SET ordered_by = NULL WHERE ordered_by IS NOT NULL")
    )

    # Delete from doctors first to satisfy foreign key constraints.
    await db.execute(text("DELETE FROM doctors"))

    # Doctor-portal user accounts (role=doctor). Delete by role enum value
    # so we don't accidentally remove patient / admin users.
    await db.execute(
        text("DELETE FROM users WHERE role = :role"),
        {"role": UserRole.doctor.value},
    )
    await db.commit()
    print("  • dependent tables cleared")


# ── Main ───────────────────────────────────────────────────────────────────


async def main(csv_path: str) -> None:
    print(f"\n=== Importing doctors from: {csv_path} ===\n")

    if not os.path.exists(csv_path):
        raise SystemExit(f"CSV not found: {csv_path}")

    # Load + parse all rows up front so we can validate before wiping anything.
    raw_rows: list[dict[str, str]] = []
    with open(csv_path, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            raw_rows.append(row)
    print(f"  read {len(raw_rows)} CSV rows")

    async with AsyncSessionLocal() as db:
        # ── Resolve hospital + specialty mappings ──────────────────────
        hosps_by_id = await load_hospital_index(db)
        specs_by_key = await load_specialty_index(db)

        # Build the positional-fallback hospital map up front. This is a
        # no-op when CSV ids still match the DB (first import); it carries
        # the load after ``seed.py`` has been re-run and rotated UUIDs.
        hospital_fallback = build_hospital_fallback_map(raw_rows, hosps_by_id)

        # Plan the import: for each row, either pick existing FKs or mark
        # it as needing a new-specialty row.
        plan: list[dict[str, Any]] = []
        dropped: list[tuple[str, str]] = []
        new_specs_needed: set[str] = set()
        for row in raw_rows:
            try:
                hosp = resolve_hospital(row["hospital_id"], hosps_by_id, hospital_fallback)
            except ValueError as exc:
                dropped.append((row.get("full_name", "?"), f"hospital: {exc}"))
                continue

            spec_obj, new_key = resolve_specialty(
                row["specialty_id"], row.get("qualification", ""), specs_by_key
            )
            if spec_obj is None and new_key is None:
                dropped.append((row.get("full_name", "?"), "no specialty hint"))
                continue
            if new_key:
                new_specs_needed.add(new_key)

            plan.append({
                "row": row,
                "hospital": hosp,
                "specialty_obj": spec_obj,
                "new_specialty_key": new_key,
            })

        print(f"  planned {len(plan)} rows; dropped {len(dropped)}; "
              f"need to create {len(new_specs_needed)} new specialties")
        if dropped:
            print("  dropped examples:")
            for name, why in dropped[:5]:
                print(f"    - {name}: {why}")
            if len(dropped) > 5:
                print(f"    … and {len(dropped) - 5} more")

        # ── Wipe + insert new specialties ──────────────────────────────
        await wipe_dependent_data(db)

        # Insert any new specialty rows now so we can FK to them.
        for key in sorted(new_specs_needed):
            spec_def = NEW_SPECIALTIES[key]
            # Skip if slug already exists (rerun safety)
            existing = (
                await db.execute(select(Specialty).where(Specialty.slug == spec_def["slug"]))
            ).scalar_one_or_none()
            if existing:
                specs_by_key[key] = existing
                continue
            new_spec = Specialty(**spec_def)
            db.add(new_spec)
            await db.flush()
            specs_by_key[key] = new_spec
            print(f"  + specialty: {new_spec.name_en} ({new_spec.slug})")

        # ── Insert doctors + user accounts ─────────────────────────────
        taken_emails: set[str] = {
            e for e, in await db.execute(
                text("SELECT email FROM users WHERE email IS NOT NULL")
            )
        }
        taken_reg_numbers: set[str] = set()

        random.seed(20260522)  # deterministic registration numbers across reseeds

        credentials_log: list[tuple[str, str, str, str]] = []  # (name, hosp, email, pwd)
        for plan_row in plan:
            row = plan_row["row"]
            hosp = plan_row["hospital"]
            spec = plan_row["specialty_obj"] or specs_by_key[plan_row["new_specialty_key"]]

            full_name = row["full_name"].strip()
            email, plaintext = doctor_credentials(full_name, taken_emails)
            user = User(
                mobile=None,
                email=email,
                role=UserRole.doctor,
                is_active=True,
                password_hash=hash_password(plaintext),
            )
            db.add(user)
            await db.flush()

            reg_no = generate_registration_number(taken_reg_numbers)

            rating_raw = row.get("rating") or "4.5"
            doc = Doctor(
                user_id=user.id,
                specialty_id=spec.id,
                hospital_id=hosp.id,
                full_name=full_name,
                qualification=row.get("qualification", ""),
                experience_years=int(row.get("experience_years") or 0),
                bio_en=row.get("bio_en") or None,
                bio_hi=row.get("bio_hi") or None,
                photo_initials=(row.get("photo_initials") or "").strip()[:3] or None,
                consultation_fee_inr=int(row["consultation_fee_inr"])
                    if row.get("consultation_fee_inr") else None,
                available_days=parse_json_array(row.get("available_days")),
                languages=parse_json_array(row.get("languages")) or ["English", "Hindi"],
                rating=float(rating_raw),
                total_reviews=int(row.get("total_reviews") or 0),
                is_active=str(row.get("is_active", "1")).strip() in ("1", "true", "True"),
                registration_number=reg_no,
            )
            db.add(doc)
            credentials_log.append((full_name, hosp.name_en, email, plaintext))

        await db.flush()
        print(f"  inserted {len(plan)} doctors with linked user accounts")

        # ── Regenerate 14-day slot window ──────────────────────────────
        all_doctors = (await db.execute(select(Doctor))).scalars().all()
        today = date.today()
        n_slots = 0
        for doc in all_doctors:
            avail_days = set(doc.available_days or [])
            if not avail_days:
                continue
            for offset in range(14):
                slot_date = today + timedelta(days=offset)
                weekday_name = DAY_NAMES[slot_date.weekday()]
                if weekday_name not in avail_days:
                    continue
                for start, end in SLOT_TIMES:
                    db.add(Slot(
                        doctor_id=doc.id,
                        date=slot_date,
                        start_time=start,
                        end_time=end,
                        is_booked=False,
                    ))
                    n_slots += 1
        await db.commit()
        print(f"  regenerated {n_slots} slots across {len(all_doctors)} doctors")

    # ── Print credential summary (grouped by hospital) ────────────────
    print("\n=== New doctor login credentials (email + password) ===\n")
    by_hosp: dict[str, list[tuple[str, str, str]]] = defaultdict(list)
    for name, hosp_name, email, pwd in credentials_log:
        by_hosp[hosp_name].append((name, email, pwd))
    for hosp_name in sorted(by_hosp):
        print(f"-- {hosp_name} ({len(by_hosp[hosp_name])} doctors) --")
        for name, email, pwd in by_hosp[hosp_name][:5]:
            print(f"  {email:<48} {pwd:<14}  {name}")
        if len(by_hosp[hosp_name]) > 5:
            print(f"  … and {len(by_hosp[hosp_name]) - 5} more")
        print()

    print("=== Import complete ===\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Import doctors from CSV")
    parser.add_argument(
        "csv_path",
        nargs="?",
        default=os.path.expandvars(r"%USERPROFILE%\Downloads\regency_doctors_dataset_hindi.csv"),
        help="Path to the doctors CSV file",
    )
    args = parser.parse_args()
    asyncio.run(main(args.csv_path))
