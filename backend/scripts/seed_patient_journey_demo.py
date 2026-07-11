"""Patient-journey demo seed — 5 named families + closed-loop clinical
narratives across the patient / doctor / pharmacy / lab / billing /
blood-bank portals.

Run standalone (targets whatever DATABASE_URL is active, e.g. the
docker-compose Postgres on localhost:5432/regency):

    cd backend && python scripts/seed_patient_journey_demo.py

Wipes ALL existing patient-domain data (patients, their appointments,
prescriptions, lab reports, invoices, caregiver relationships, vitals,
etc. — see ``clear_patient_domain``) but explicitly preserves
hospitals/specialties/doctors/staff logins/HR/inventory/pharmacy & lab
catalogues/blood-bank donor stock. Then creates 5 main patient accounts,
attaches 2 family members each via the caregiver subsystem (pre-consented,
``status=active`` — no OTP round-trip needed for seed data), and builds a
cross-linked clinical journey (appointment → encounter → prescription →
pharmacy fulfillment → lab report/order → invoice → notifications) for
each main patient plus one representative dependent per family, so the
same visit is genuinely visible end-to-end across every portal.
"""

from __future__ import annotations

import os
import sys
import uuid
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from uuid import UUID

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import secrets

import sqlalchemy as sa
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import AsyncSessionLocal
from app.models.appointment import Appointment, AppointmentStatus, AppointmentType
from app.models.blood_bank import (
    ComponentType,
    DeferralType,
    DonorStatus,
    BloodRequestStatus,
    RequestPriority,
)
from app.models.caregiver import (
    CAREGIVER_AGREEMENT_VERSION,
    CaregiverProfile,
    CaregiverRelationship,
    CaregiverRelationshipType,
    DEFAULT_PERMISSIONS,
    RelationshipStatus,
)
from app.models.consent import Consent
from app.models.doctor import Doctor
from app.models.encounter import ConsultationNote, Diagnosis, Encounter, EncounterStatus, EncounterType
from app.models.hospital import Hospital
from app.models.invoice import Invoice, InvoiceLineItem, InvoiceStatus, LineItemCategory, Payment, PaymentMethod
from app.models.lab_order import LabOrder, LabOrderItem, LabOrderItemStatus, LabOrderPriority, LabOrderStatus
from app.models.lab_report import LabReport, LabReportStatus, LabResultItem, LabResultStatus, LabReportSummary
from app.models.notification import Notification, NotificationChannel, NotificationEventType, NotificationStatus
from app.models.opd_session import OpdSession, OpdSessionStatus
from app.models.patient import Gender, Patient, RecordedBy, Vital
from app.models.prescription import (
    FulfillmentStatus,
    Prescription,
    PrescriptionFulfillment,
    PrescriptionItem,
    PrescriptionStatus,
    ValidationStatus,
)
from app.models.record import HealthRecord, RecordType
from app.models.slot import Slot
from app.models.specialty import Specialty
from app.models.test_catalog import TestCatalog
from app.models.user import User, UserRole
from app.schemas.patient import DPDP_POLICY_VERSION
from app.services import appointment_service, opd_booking_service, opd_session_service, teleconsult_slot_service
from app.services.auth_service import hash_password
from app.services.billing.money import to_paise


# ── Date/time helpers (same conventions as backend/seed.py) ────────────────

def d(offset: int = 0) -> date:
    return date.today() + timedelta(days=offset)


def t(h: int, m: int = 0) -> time:
    return time(h, m)


def dt(days_ago: int = 0) -> datetime:
    return datetime.now(timezone.utc) - timedelta(days=days_ago)


def dob_for_age(age: int, month: int = 6, day: int = 15) -> date:
    return date(date.today().year - age, month, day)


# ── Step 1: wipe existing patient-domain data ───────────────────────────────

def _fk_edges(sync_session) -> list[tuple[str, str, str]]:
    """Introspect the live schema: (child_table, fk_column, parent_table) for
    every FK. Schema-driven (not hand-maintained) so a table added by a
    future migration is picked up automatically — same approach as
    ``seed.py``'s ``_foreign_key_graph``, but column-level."""
    inspector = sa.inspect(sync_session.connection())
    names = set(inspector.get_table_names())
    edges: list[tuple[str, str, str]] = []
    for tname in names:
        for fk in inspector.get_foreign_keys(tname):
            ref = fk.get("referred_table")
            cols = fk.get("constrained_columns") or []
            if ref and ref in names and ref != tname:
                for c in cols:
                    edges.append((tname, c, ref))
    return edges


def _patient_domain_wipe_set(edges: list[tuple[str, str, str]]) -> set[str]:
    """Flood-fill from ``patients``: every table that (transitively)
    references it must be cleared first. ``blood_donors`` is deliberately
    excluded — it has an *optional* ``patient_id`` link but is otherwise a
    standalone donor registry; including it would pull in (and wipe) the
    entire donor/donation/unit stock via ``blood_donations.donor_id``.
    ``users`` is excluded for the same reason (shared with every staff
    role) — handled separately via a role-scoped DELETE.
    """
    wipe = {"patients"}
    blocked = {"blood_donors", "users"}
    changed = True
    while changed:
        changed = False
        for child, _col, parent in edges:
            if child in blocked:
                continue
            if parent in wipe and child not in wipe:
                wipe.add(child)
                changed = True
    wipe.add("caregiver_profiles")  # user_id-linked only; always patient-caregiver-owned
    return wipe


def _topological_order(tables: set[str], edges: list[tuple[str, str, str]]) -> list[str]:
    """Kahn's algorithm restricted to ``tables`` — children before parents."""
    children_of: dict[str, set[str]] = {t: set() for t in tables}
    for child, _col, parent in edges:
        if child in tables and parent in tables:
            children_of[parent].add(child)
    remaining = set(tables)
    order: list[str] = []
    while remaining:
        ready = [t for t in remaining if not (children_of[t] & remaining)]
        if not ready:
            order.extend(sorted(remaining))
            break
        ready.sort()
        order.extend(ready)
        remaining -= set(ready)
    return order


async def clear_patient_domain(db: AsyncSession) -> None:
    """Delete every row that belongs to the patient journey, leaving
    hospitals/specialties/doctors/staff/HR/inventory/pharmacy & lab
    catalogues/blood-bank stock untouched.

    Scope is computed from the live FK graph (not hand-maintained) so it
    can't silently miss a table — the schema turned out to have far more
    patient-linked tables (IPD, billing accounts, insurance, WhatsApp
    links, ...) than a hand list would have caught.
    """
    print("Clearing existing patient-domain data...")
    edges = await db.run_sync(_fk_edges)
    edges_by_col: dict[str, list[tuple[str, str]]] = {}
    for child, col, parent in edges:
        edges_by_col.setdefault(child, []).append((col, parent))

    wipe_set = _patient_domain_wipe_set(edges)
    order = _topological_order(wipe_set, edges)  # children first, "patients" last

    async def run(sql: str) -> None:
        try:
            await db.execute(text(sql))
            await db.commit()
        except Exception as exc:  # noqa: BLE001 — best-effort wipe, keep going
            await db.rollback()
            print(f"  ! skipped ({exc.__class__.__name__}): {sql[:110]}")

    # Detach (don't delete) any donor row optionally linked to a patient —
    # the donor registry + donation/unit stock must survive the wipe.
    await run("UPDATE blood_donors SET patient_id = NULL WHERE patient_id IN (SELECT id FROM patients)")

    patient_user_ids = (
        await db.execute(select(User.id).where(User.role == UserRole.patient))
    ).scalars().all()
    if patient_user_ids:
        ids_sql = ",".join(f"'{i}'" for i in patient_user_ids)
        await run(f"DELETE FROM notifications WHERE user_id IN ({ids_sql})")

    for table in order:
        if table == "patients":
            await run("DELETE FROM patients")
            continue
        if table == "caregiver_profiles":
            # Every row here belongs to a patient acting as a caregiver.
            await run("DELETE FROM caregiver_profiles")
            continue
        # Scope by whichever FK column(s) point at another table already
        # in the wipe set (its rows are still present — we process
        # children before parents — so the subquery resolves correctly).
        conds = [f"{col} IN (SELECT id FROM {parent})" for col, parent in edges_by_col.get(table, []) if parent in wipe_set]
        if not conds:
            continue
        await run(f"DELETE FROM {table} WHERE {' OR '.join(conds)}")

    await run("DELETE FROM users WHERE role = 'patient'")

    # Ephemeral, materializer-owned scheduling artifacts — safe to wipe
    # entirely and regenerate a clean forward window.
    await run("DELETE FROM slots")
    await run("DELETE FROM opd_session")

    print("Re-materializing a fresh forward booking window...")
    await opd_session_service.materialise_all(db)
    await teleconsult_slot_service.materialise_all_teleconsult(db)
    print("Cleared patient-domain data")


# ── Step 2: main patients ───────────────────────────────────────────────────

MAIN_PATIENTS = [
    dict(mobile="9140470194", full_name="Prashant Shukla", password="Pras@0194",
         dob=dob_for_age(42, 3, 10), gender=Gender.male, blood_group="B+",
         conditions=["Type 2 Diabetes", "Hypertension"], allergies=["Sulfa drugs"]),
    dict(mobile="7309200637", full_name="Dinesh Chawla", password="Dine@0637",
         dob=dob_for_age(45, 1, 5), gender=Gender.male, blood_group="O+",
         conditions=["Osteoarthritis (knee)"], allergies=[]),
    dict(mobile="7388714027", full_name="Uma Chopra", password="Uma@4027",
         dob=dob_for_age(36, 4, 18), gender=Gender.female, blood_group="A+",
         conditions=[], allergies=["Penicillin"]),
    dict(mobile="6387675925", full_name="Shivani Kapoor", password="Shiv@5925",
         dob=dob_for_age(33, 2, 25), gender=Gender.female, blood_group="B-",
         conditions=[], allergies=[]),
    dict(mobile="8127248127", full_name="Abhishek Singh", password="Abhi@8127",
         dob=dob_for_age(48, 8, 30), gender=Gender.male, blood_group="AB+",
         conditions=["Hyperlipidemia"], allergies=[]),
]


async def create_main_patients(db: AsyncSession) -> dict[str, Patient]:
    print("Creating 5 main patient accounts...")
    out: dict[str, Patient] = {}
    now = datetime.now(timezone.utc)
    for pd in MAIN_PATIENTS:
        user = User(
            mobile=pd["mobile"], role=UserRole.patient, is_active=True,
            password_hash=hash_password(pd["password"]),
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
            ai_health_score=78,
            ai_score_delta=2,
            ai_score_updated_at=dt(1),
            consent_data_processing=True,
            consent_data_processing_at=now,
            consent_marketing=True,
            consent_marketing_at=now,
            consent_policy_version=DPDP_POLICY_VERSION,
        )
        db.add(patient)
        await db.flush()

        db.add(Consent(
            patient_id=patient.id, purpose="medical_care", version="1.0",
            granted_at=dt(30), ip_address="127.0.0.1",
        ))
        await db.commit()
        out[pd["full_name"]] = patient
        print(f"  + {pd['full_name']} ({pd['mobile']}) -> password {pd['password']}")
    return out


# ── Step 3: family members via the caregiver subsystem ──────────────────────

async def get_or_create_caregiver_profile(db: AsyncSession, caregiver_user_id: UUID) -> CaregiverProfile:
    profile = (
        await db.execute(select(CaregiverProfile).where(CaregiverProfile.user_id == caregiver_user_id))
    ).scalar_one_or_none()
    if profile is not None:
        return profile
    profile = CaregiverProfile(
        user_id=caregiver_user_id, is_caregiver=True, caregiver_verified=True,
        caregiver_verified_at=datetime.now(timezone.utc), max_dependents_allowed=5,
        agreement_version=CAREGIVER_AGREEMENT_VERSION,
    )
    db.add(profile)
    await db.flush()
    return profile


async def add_family_member(
    db: AsyncSession, *, caregiver_user_id: UUID, relationship_type: CaregiverRelationshipType,
    full_name: str, dob: date, gender: Gender, blood_group: str | None = None,
) -> Patient:
    profile = await get_or_create_caregiver_profile(db, caregiver_user_id)

    dependent = Patient(
        user_id=None,  # managed via the caregiver's X-Acting-For — no separate login
        full_name=full_name, date_of_birth=dob, gender=gender, blood_group=blood_group,
        ai_health_score=80, ai_score_delta=0,
    )
    db.add(dependent)
    await db.flush()

    now = datetime.now(timezone.utc)
    perms = DEFAULT_PERMISSIONS.get(relationship_type, {})
    rel = CaregiverRelationship(
        caregiver_profile_id=profile.id,
        dependent_patient_id=dependent.id,
        relationship_type=relationship_type.value,
        status=RelationshipStatus.active.value,
        consent_requested_at=now,
        consent_granted_at=now,
        consent_token=secrets.token_urlsafe(32),
        consent_ip_address="127.0.0.1",
        consent_method="seed_script_preconsented",
        consent_policy_version=DPDP_POLICY_VERSION,
        **perms,
    )
    db.add(rel)
    await db.commit()
    return dependent


FAMILIES = {
    "Prashant Shukla": [
        dict(rel=CaregiverRelationshipType.spouse_caregiver, full_name="Kavita Shukla",
             dob=dob_for_age(38, 7, 20), gender=Gender.female, blood_group="A+", full=False),
        dict(rel=CaregiverRelationshipType.parent_of_minor, full_name="Aarav Shukla",
             dob=dob_for_age(8, 5, 2), gender=Gender.male, blood_group="B+", full=True),
    ],
    "Dinesh Chawla": [
        dict(rel=CaregiverRelationshipType.adult_child_of_elder, full_name="Ramesh Chawla",
             dob=dob_for_age(70, 9, 12), gender=Gender.male, blood_group="O+", full=True),
        dict(rel=CaregiverRelationshipType.spouse_caregiver, full_name="Anjali Chawla",
             dob=dob_for_age(41, 11, 2), gender=Gender.female, blood_group="B+", full=False),
    ],
    "Uma Chopra": [
        dict(rel=CaregiverRelationshipType.parent_of_minor, full_name="Ishaan Chopra",
             dob=dob_for_age(10, 1, 22), gender=Gender.male, blood_group="A+", full=False),
        dict(rel=CaregiverRelationshipType.parent_of_minor, full_name="Ananya Chopra",
             dob=dob_for_age(14, 10, 9), gender=Gender.female, blood_group="A-", full=False),
    ],
    "Shivani Kapoor": [
        dict(rel=CaregiverRelationshipType.spouse_caregiver, full_name="Rohit Kapoor",
             dob=dob_for_age(36, 6, 8), gender=Gender.male, blood_group="B-", full=True),
        dict(rel=CaregiverRelationshipType.parent_of_minor, full_name="Myra Kapoor",
             dob=dob_for_age(4, 4, 17), gender=Gender.female, blood_group="B-", full=False),
    ],
    "Abhishek Singh": [
        dict(rel=CaregiverRelationshipType.spouse_caregiver, full_name="Neha Singh",
             dob=dob_for_age(44, 3, 14), gender=Gender.female, blood_group="AB+", full=False),
        dict(rel=CaregiverRelationshipType.adult_child_of_elder, full_name="Harbans Singh",
             dob=dob_for_age(68, 12, 1), gender=Gender.male, blood_group="A+", full=True),
    ],
}


async def create_families(db: AsyncSession, mains: dict[str, Patient]) -> dict[str, list[Patient]]:
    print("Attaching family members via the caregiver subsystem...")
    out: dict[str, list[Patient]] = {}
    for main_name, members in FAMILIES.items():
        caregiver_user_id = mains[main_name].user_id
        deps: list[Patient] = []
        for m in members:
            dep = await add_family_member(
                db, caregiver_user_id=caregiver_user_id, relationship_type=m["rel"],
                full_name=m["full_name"], dob=m["dob"], gender=m["gender"], blood_group=m["blood_group"],
            )
            deps.append(dep)
            print(f"  + {m['full_name']} ({m['rel'].value}) -> caregiver {main_name}")
        out[main_name] = deps
    return out


# ── Reusable clinical-journey building blocks ───────────────────────────────

async def get_doctor_by_specialty(db: AsyncSession, slug: str) -> Doctor:
    row = (
        await db.execute(
            select(Doctor).join(Specialty, Doctor.specialty_id == Specialty.id)
            .where(Specialty.slug == slug, Doctor.is_active.is_(True))
            .limit(1)
        )
    ).scalar_one()
    return row


async def get_hospital(db: AsyncSession, doctor: Doctor) -> Hospital:
    return (await db.execute(select(Hospital).where(Hospital.id == doctor.hospital_id))).scalar_one()


async def mk_past_teleconsult(
    db: AsyncSession, patient: Patient, doctor: Doctor, hospital: Hospital,
    *, days_ago: int, chief_complaint: str,
) -> Appointment:
    """Hand-craft a past-dated, already-booked teleconsult slot + appointment."""
    slot = Slot(
        doctor_id=doctor.id, date=d(-days_ago),
        start_time=t(10, 0), end_time=t(10, 30), is_booked=True,
    )
    db.add(slot)
    await db.flush()
    appt = Appointment(
        patient_id=patient.id, doctor_id=doctor.id, slot_id=slot.id, session_id=None,
        hospital_id=hospital.id, type=AppointmentType.teleconsult,
        status=AppointmentStatus.completed, chief_complaint=chief_complaint,
        appointment_date=slot.date, appointment_time=slot.start_time,
        actual_start_time=dt(days_ago), actual_end_time=dt(days_ago) + timedelta(minutes=18),
    )
    db.add(appt)
    await db.flush()
    slot.appointment_id = appt.id
    await db.commit()
    return appt


async def mk_past_opd_visit(
    db: AsyncSession, patient: Patient, doctor: Doctor, hospital: Hospital,
    *, days_ago: int, chief_complaint: str, token_number: int = 1,
) -> Appointment:
    """Hand-craft a past-dated, closed OPD session + completed appointment."""
    session = OpdSession(
        doctor_id=doctor.id, session_date=d(-days_ago), start_time=t(9, 0), end_time=t(13, 0),
        max_capacity=20, tokens_issued=token_number, tokens_completed=token_number,
        status=OpdSessionStatus.CLOSED,
        session_started_at=dt(days_ago), session_ended_at=dt(days_ago) - timedelta(hours=3),
    )
    db.add(session)
    await db.flush()
    appt = Appointment(
        patient_id=patient.id, doctor_id=doctor.id, slot_id=None, session_id=session.id,
        hospital_id=hospital.id, type=AppointmentType.opd,
        status=AppointmentStatus.completed, chief_complaint=chief_complaint,
        appointment_date=session.session_date, appointment_time=session.start_time,
        token_number=token_number,
        actual_start_time=dt(days_ago), actual_end_time=dt(days_ago) + timedelta(minutes=15),
        checked_in_at=dt(days_ago) + timedelta(minutes=5),
    )
    db.add(appt)
    await db.commit()
    return appt


async def mk_encounter(
    db: AsyncSession, patient: Patient, doctor: Doctor, hospital: Hospital, appt: Appointment,
    *, encounter_type: EncounterType, days_ago: int, chief_complaint: str,
    full_note: str, patient_summary: str, icd10: str, dx_en: str, dx_hi: str,
) -> Encounter:
    encounter = Encounter(
        patient_id=patient.id, doctor_id=doctor.id, appointment_id=appt.id, hospital_id=hospital.id,
        encounter_type=encounter_type, status=EncounterStatus.completed,
        started_at=dt(days_ago), ended_at=dt(days_ago) + timedelta(minutes=15),
    )
    db.add(encounter)
    await db.flush()
    db.add(ConsultationNote(
        encounter_id=encounter.id, doctor_id=doctor.id, full_note=full_note,
        patient_visible_summary=patient_summary, chief_complaint=chief_complaint,
    ))
    db.add(Diagnosis(
        encounter_id=encounter.id, icd10_code=icd10,
        description_en=dx_en, description_hi=dx_hi, is_primary=True,
    ))
    await db.commit()
    return encounter


async def mk_prescription(
    db: AsyncSession, patient: Patient, doctor: Doctor, hospital: Hospital, encounter: Encounter,
    *, items: list[dict], fulfillment_status: FulfillmentStatus, days_ago: int,
    validation_status: ValidationStatus = ValidationStatus.passed,
    lane: str | None = "p2", is_emergency: bool = False, senior_review_required: bool = False,
    flagged_reason: str | None = None,
) -> Prescription:
    rx = Prescription(
        patient_id=patient.id, doctor_id=doctor.id, encounter_id=encounter.id, hospital_id=hospital.id,
        status=PrescriptionStatus.active, refills_remaining=2, valid_until=d(60),
        prescribed_at=d(-days_ago), notes="Reviewed and prescribed during consultation.",
    )
    db.add(rx)
    await db.flush()
    for it in items:
        db.add(PrescriptionItem(prescription_id=rx.id, **it))

    queued_at = dt(days_ago) if fulfillment_status != FulfillmentStatus.pending else None
    validated_at = dt(days_ago) if fulfillment_status in (
        FulfillmentStatus.in_preparation, FulfillmentStatus.quality_check,
        FulfillmentStatus.ready, FulfillmentStatus.collected, FulfillmentStatus.flagged,
    ) else None
    ready_at = dt(max(days_ago - 0, 0)) if fulfillment_status in (
        FulfillmentStatus.ready, FulfillmentStatus.collected,
    ) else None
    collected_at = dt(max(days_ago - 0, 0)) if fulfillment_status == FulfillmentStatus.collected else None

    db.add(PrescriptionFulfillment(
        prescription_id=rx.id, hospital_id=hospital.id, status=fulfillment_status,
        lane=lane, priority_score=99999 if is_emergency else 10, is_emergency=is_emergency,
        sla_target_seconds=300 if is_emergency else 2700,
        queued_at=queued_at, validated_at=validated_at, ready_at=ready_at, collected_at=collected_at,
        validation_status=validation_status, flagged_reason=flagged_reason,
        senior_review_required=senior_review_required,
        dispensed_at=ready_at,
    ))
    await db.commit()
    return rx


async def mk_lab_report_legacy(
    db: AsyncSession, patient: Patient, doctor: Doctor, hospital: Hospital, encounter: Encounter,
    *, panel_en: str, panel_hi: str, items: list[tuple], status: LabReportStatus,
    days_ago: int, has_critical: bool = False,
) -> LabReport:
    lab = LabReport(
        patient_id=patient.id, encounter_id=encounter.id, ordered_by=doctor.id, hospital_id=hospital.id,
        panel_name=panel_en, panel_name_hi=panel_hi, status=status, report_date=d(-days_ago),
        released_at=dt(days_ago) if status == LabReportStatus.released else None,
        released_by=doctor.id if status == LabReportStatus.released else None,
        has_critical=has_critical,
    )
    db.add(lab)
    await db.flush()
    for loinc, name_en, name_hi, val, unit, ref_min, ref_max, st in items:
        db.add(LabResultItem(
            lab_report_id=lab.id, loinc_code=loinc, test_name_en=name_en, test_name_hi=name_hi,
            value=val, unit=unit, reference_min=ref_min, reference_max=ref_max,
            status=LabResultStatus(st),
        ))
    if status == LabReportStatus.released:
        db.add(LabReportSummary(
            lab_report_id=lab.id,
            summary_en=f"Your {panel_en} results are available. "
                       f"{'One value needs urgent attention — please contact your doctor.' if has_critical else 'No immediate concerns.'}",
            summary_hi=f"आपकी {panel_hi} रिपोर्ट उपलब्ध है। "
                       f"{'एक मान पर तुरंत ध्यान देने की आवश्यकता है — कृपया अपने डॉक्टर से संपर्क करें।' if has_critical else 'कोई तत्काल चिंता नहीं है।'}",
            generated_at=dt(days_ago), source_hash=f"seed_{lab.id}",
        ))
    await db.commit()
    return lab


async def mk_lab_order_pipeline(
    db: AsyncSession, patient: Patient, doctor: Doctor, hospital: Hospital, encounter: Encounter,
    *, test_code: str, order_status: LabOrderStatus, item_status: LabOrderItemStatus, days_ago: int,
) -> LabOrder:
    test = (await db.execute(select(TestCatalog).where(TestCatalog.code == test_code))).scalar_one()
    order = LabOrder(
        patient_id=patient.id, encounter_id=encounter.id, ordered_by=doctor.id, hospital_id=hospital.id,
        priority=LabOrderPriority.routine, status=order_status,
        clinical_notes="Ordered during consultation.", fasting_confirmed=False, collection_type="lab",
    )
    db.add(order)
    await db.flush()
    db.add(LabOrderItem(
        order_id=order.id, test_id=test.id, status=item_status,
        sla_target_seconds=7200,
        queued_at=dt(days_ago), collected_at=dt(days_ago) if days_ago > 0 else dt(0),
        received_at=dt(max(days_ago - 0, 0)) if item_status in (
            LabOrderItemStatus.received, LabOrderItemStatus.in_progress,
            LabOrderItemStatus.resulted, LabOrderItemStatus.validated, LabOrderItemStatus.released,
        ) else None,
    ))
    await db.commit()
    return order


async def mk_invoice(
    db: AsyncSession, patient: Patient, hospital: Hospital, encounter: Encounter, appt: Appointment,
    *, line_items: list[tuple], status: InvoiceStatus, invoice_number: str,
    days_ago: int, paid_amount_r: float = 0, payment_method: PaymentMethod | None = None,
) -> Invoice:
    subtotal_r = sum(price for _, _, _, price in line_items)
    tax_r = round(subtotal_r * 0.05, 2)
    total_r = subtotal_r + tax_r
    inv = Invoice(
        patient_id=patient.id, encounter_id=encounter.id, appointment_id=appt.id, hospital_id=hospital.id,
        status=status, subtotal=to_paise(subtotal_r), discount=0, tax=to_paise(tax_r),
        total=to_paise(total_r), amount_paid=to_paise(paid_amount_r),
        invoice_date=d(-days_ago), due_date=d(-days_ago + 14), invoice_number=invoice_number,
    )
    db.add(inv)
    await db.flush()
    for desc_en, desc_hi, cat, price in line_items:
        db.add(InvoiceLineItem(
            invoice_id=inv.id, description=desc_en, description_hi=desc_hi,
            category=LineItemCategory(cat), quantity=1, unit_price=to_paise(price), total=to_paise(price),
        ))
    if paid_amount_r > 0 and payment_method is not None:
        db.add(Payment(
            invoice_id=inv.id, amount=to_paise(paid_amount_r), method=payment_method,
            reference_no=f"TXN-{invoice_number}", receipt_no=f"RCP-{invoice_number}", paid_at=dt(days_ago),
        ))
    await db.commit()
    return inv


async def mk_notification(
    db: AsyncSession, user_id: UUID | None, *, event: NotificationEventType,
    title_en: str, title_hi: str, msg_en: str, msg_hi: str, url: str, days_ago: int,
) -> None:
    if user_id is None:
        return
    db.add(Notification(
        user_id=user_id, event_type=event, channel=NotificationChannel.in_app,
        title_en=title_en, title_hi=title_hi, message_en=msg_en, message_hi=msg_hi,
        status=NotificationStatus.sent, sent_at=dt(days_ago), action_url=url,
    ))
    await db.commit()


async def mk_vital(db: AsyncSession, patient: Patient, *, days_ago: int, recorded_by: RecordedBy, **vitals) -> None:
    db.add(Vital(patient_id=patient.id, recorded_at=dt(days_ago), recorded_by=recorded_by, **vitals))
    await db.commit()


async def mk_health_record(
    db: AsyncSession, patient: Patient, *, record_type: RecordType, title: str,
    description: str, recorded_by: UUID | None, days_ago: int,
) -> None:
    db.add(HealthRecord(
        patient_id=patient.id, record_type=record_type, title=title, description=description,
        recorded_by=recorded_by, recorded_date=d(-days_ago),
    ))
    await db.commit()


# ── Family stories ───────────────────────────────────────────────────────────

async def story_shukla(db: AsyncSession, prashant: Patient, aarav: Patient) -> None:
    print("Building Shukla family journey...")
    endo = await get_doctor_by_specialty(db, "endocrinology")
    hosp = await get_hospital(db, endo)

    appt = await mk_past_opd_visit(db, prashant, endo, hosp, days_ago=14, chief_complaint="Follow-up for diabetes and blood pressure")
    enc = await mk_encounter(
        db, prashant, endo, hosp, appt, encounter_type=EncounterType.opd, days_ago=14,
        chief_complaint="Follow-up for diabetes and blood pressure",
        full_note="Patient reports good adherence. BP 138/88, RBS 162. Continue current regimen, review HbA1c.",
        patient_summary="Routine follow-up. Continue current medications. Next review in 3 months.",
        icd10="E11.9", dx_en="Type 2 diabetes mellitus without complications", dx_hi="जटिलताओं के बिना टाइप 2 मधुमेह",
    )
    await mk_prescription(
        db, prashant, endo, hosp, enc, days_ago=14, fulfillment_status=FulfillmentStatus.ready,
        items=[
            dict(drug_name="Metformin 500mg", generic_name="Metformin", dosage="500mg", frequency="Twice daily",
                 duration_days=90, route="oral", with_food=True, instructions_en="Take with meals", instructions_hi="भोजन के साथ लें"),
            dict(drug_name="Amlodipine 5mg", generic_name="Amlodipine", dosage="5mg", frequency="Once daily",
                 duration_days=30, route="oral", with_food=False, instructions_en="Take in the morning", instructions_hi="सुबह लें"),
        ],
    )
    await mk_lab_report_legacy(
        db, prashant, endo, hosp, enc, panel_en="HbA1c", panel_hi="एचबीए1सी", days_ago=13,
        status=LabReportStatus.released, has_critical=False,
        items=[("4548-4", "HbA1c", "एचबीए1सी", 6.8, "%", 4.0, 5.6, "high")],
    )
    await mk_invoice(
        db, prashant, hosp, enc, appt, invoice_number="INV-2026-2001", days_ago=14,
        status=InvoiceStatus.paid, paid_amount_r=1837.5, payment_method=PaymentMethod.upi,
        line_items=[("OPD Consultation", "ओपीडी परामर्श", "consultation", 800),
                    ("HbA1c Test", "एचबीए1सी जांच", "lab", 500),
                    ("Medicines", "दवाइयां", "pharmacy", 450)],
    )
    await mk_notification(
        db, prashant.user_id, event=NotificationEventType.prescription_ready,
        title_en="Prescription Ready", title_hi="दवाइयां तैयार",
        msg_en="Your medications are ready for collection at the pharmacy.",
        msg_hi="आपकी दवाइयां फार्मेसी से लेने के लिए तैयार हैं।", url="/portal/prescriptions", days_ago=13,
    )

    # Real upcoming teleconsult follow-up — books against a live materialized slot.
    slot = (await db.execute(
        select(Slot).where(Slot.doctor_id == endo.id, Slot.is_booked.is_(False), Slot.date >= d(1)).order_by(Slot.date).limit(1)
    )).scalar_one_or_none()
    if slot is not None:
        await appointment_service.book_appointment(
            prashant.id, endo.id, slot.id, "Follow-up: review HbA1c and BP control", "teleconsult", db,
        )
        print(f"  + upcoming teleconsult booked for Prashant Shukla on {slot.date}")

    # Dependent (child): pediatric visit — full journey.
    pedi = await get_doctor_by_specialty(db, "pediatrics")
    hosp_p = await get_hospital(db, pedi)
    appt_c = await mk_past_opd_visit(db, aarav, pedi, hosp_p, days_ago=20, chief_complaint="Routine vaccination and growth check")
    enc_c = await mk_encounter(
        db, aarav, pedi, hosp_p, appt_c, encounter_type=EncounterType.opd, days_ago=20,
        chief_complaint="Routine vaccination and growth check",
        full_note="Growth on track for age. Administered scheduled vaccine dose. No adverse reaction observed.",
        patient_summary="Vaccination completed. Next dose due in 6 months.",
        icd10="Z23", dx_en="Encounter for immunization", dx_hi="टीकाकरण के लिए मुलाकात",
    )
    await mk_prescription(
        db, aarav, pedi, hosp_p, enc_c, days_ago=20, fulfillment_status=FulfillmentStatus.collected,
        items=[dict(drug_name="Paracetamol Syrup", generic_name="Paracetamol", dosage="5ml", frequency="If fever, every 6 hours",
                    duration_days=3, route="oral", with_food=False, instructions_en="Only if temperature exceeds 100°F", instructions_hi="केवल बुखार होने पर")],
    )
    await mk_health_record(
        db, aarav, record_type=RecordType.vaccination, title="Scheduled immunization dose",
        description="Age-appropriate vaccine administered without complication.", recorded_by=pedi.id, days_ago=20,
    )
    await mk_invoice(
        db, aarav, hosp_p, enc_c, appt_c, invoice_number="INV-2026-2002", days_ago=20,
        status=InvoiceStatus.paid, paid_amount_r=630.0, payment_method=PaymentMethod.card,
        line_items=[("OPD Consultation", "ओपीडी परामर्श", "consultation", 500), ("Medicines", "दवाइयां", "pharmacy", 100)],
    )

    # Light touch for the spouse.
    kavita = (await db.execute(select(Patient).where(Patient.full_name == "Kavita Shukla"))).scalar_one()
    await mk_vital(db, kavita, days_ago=5, recorded_by=RecordedBy.patient, bp_systolic=118, bp_diastolic=76, heart_rate=72, spo2=98, weight_kg=Decimal("58.0"))
    await mk_health_record(
        db, kavita, record_type=RecordType.allergy, title="No known drug allergies",
        description="Confirmed during family registration.", recorded_by=None, days_ago=5,
    )


async def story_chawla(db: AsyncSession, dinesh: Patient, ramesh_elder: Patient) -> None:
    print("Building Chawla family journey...")
    ortho = await get_doctor_by_specialty(db, "orthopedics")
    hosp = await get_hospital(db, ortho)

    appt = await mk_past_opd_visit(db, dinesh, ortho, hosp, days_ago=1, chief_complaint="Persistent right knee pain on stairs")
    enc = await mk_encounter(
        db, dinesh, ortho, hosp, appt, encounter_type=EncounterType.opd, days_ago=1,
        chief_complaint="Persistent right knee pain on stairs",
        full_note="Mild crepitus on flexion, no effusion. Likely early osteoarthritis. Advised weight management and physiotherapy.",
        patient_summary="Early-stage knee wear. Physiotherapy and vitamin D supplementation advised.",
        icd10="M17.9", dx_en="Osteoarthritis of knee, unspecified", dx_hi="घुटने का ऑस्टियोआर्थराइटिस",
    )
    await mk_prescription(
        db, dinesh, ortho, hosp, enc, days_ago=1, fulfillment_status=FulfillmentStatus.in_preparation,
        validation_status=ValidationStatus.passed,
        items=[dict(drug_name="Aceclofenac 100mg", generic_name="Aceclofenac", dosage="100mg", frequency="Twice daily after food",
                    duration_days=10, route="oral", with_food=True, instructions_en="Take after meals", instructions_hi="भोजन के बाद लें"),
               dict(drug_name="Calcium + Vitamin D3", generic_name="Calcium Carbonate", dosage="500mg", frequency="Once daily",
                    duration_days=60, route="oral", with_food=True, instructions_en="Take with breakfast", instructions_hi="नाश्ते के साथ लें")],
    )
    await mk_lab_order_pipeline(
        db, dinesh, ortho, hosp, enc, test_code="VITD",
        order_status=LabOrderStatus.in_progress, item_status=LabOrderItemStatus.in_progress, days_ago=1,
    )
    await mk_invoice(
        db, dinesh, hosp, enc, appt, invoice_number="INV-2026-2003", days_ago=1,
        status=InvoiceStatus.partial, paid_amount_r=500.0, payment_method=PaymentMethod.cash,
        line_items=[("OPD Consultation", "ओपीडी परामर्श", "consultation", 700),
                    ("Vitamin D Test", "विटामिन डी जांच", "lab", 600), ("Medicines", "दवाइयां", "pharmacy", 300)],
    )
    await mk_notification(
        db, dinesh.user_id, event=NotificationEventType.appointment_confirmed,
        title_en="Visit Completed", title_hi="विज़िट पूर्ण",
        msg_en=f"Your visit with Dr. {ortho.full_name} is complete. Your Vitamin D test is in progress.",
        msg_hi=f"डॉ. {ortho.full_name} के साथ आपकी विज़िट पूर्ण हुई। आपकी विटामिन डी जांच प्रगति में है।",
        url="/portal/appointments", days_ago=1,
    )

    # Dependent (elderly parent): cardiology check — full journey + blood-bank touchpoint.
    cardio = await get_doctor_by_specialty(db, "cardiology")
    hosp_c = await get_hospital(db, cardio)
    appt_e = await mk_past_teleconsult(db, ramesh_elder, cardio, hosp_c, days_ago=7, chief_complaint="Routine cardiac risk assessment (senior citizen)")
    enc_e = await mk_encounter(
        db, ramesh_elder, cardio, hosp_c, appt_e, encounter_type=EncounterType.teleconsult, days_ago=7,
        chief_complaint="Routine cardiac risk assessment (senior citizen)",
        full_note="Lipid profile markedly elevated LDL. Started on statin. Advised follow-up echo before any elective procedure.",
        patient_summary="Cholesterol is high — starting a statin. Please get the recommended blood test done.",
        icd10="E78.5", dx_en="Hyperlipidemia, unspecified", dx_hi="हाइपरलिपिडेमिया",
    )
    await mk_prescription(
        db, ramesh_elder, cardio, hosp_c, enc_e, days_ago=7, fulfillment_status=FulfillmentStatus.collected,
        items=[dict(drug_name="Atorvastatin 20mg", generic_name="Atorvastatin", dosage="20mg", frequency="Once daily at night",
                    duration_days=90, route="oral", with_food=False, instructions_en="Take at bedtime", instructions_hi="रात को सोने से पहले लें")],
    )
    await mk_lab_report_legacy(
        db, ramesh_elder, cardio, hosp_c, enc_e, panel_en="Lipid Profile", panel_hi="लिपिड प्रोफ़ाइल",
        days_ago=6, status=LabReportStatus.released, has_critical=True,
        items=[
            ("2093-3", "Total Cholesterol", "कुल कोलेस्ट्रॉल", 268, "mg/dL", 0, 200, "critical"),
            ("13457-7", "LDL Cholesterol", "एलडीएल कोलेस्ट्रॉल", 178, "mg/dL", 0, 130, "high"),
            ("2085-9", "HDL Cholesterol", "एचडीएल कोलेस्ट्रॉल", 38, "mg/dL", 40, 999, "low"),
        ],
    )
    await mk_invoice(
        db, ramesh_elder, hosp_c, enc_e, appt_e, invoice_number="INV-2026-2004", days_ago=7,
        status=InvoiceStatus.paid, paid_amount_r=1522.5, payment_method=PaymentMethod.card,
        line_items=[("Teleconsultation", "टेलीकंसल्टेशन", "consultation", 700),
                    ("Lipid Profile", "लिपिड प्रोफ़ाइल", "lab", 600), ("Medicines", "दवाइयां", "pharmacy", 150)],
    )
    await mk_notification(
        db, dinesh.user_id, event=NotificationEventType.critical_lab_value,
        title_en="Critical Lab Value — Ramesh Chawla", title_hi="गंभीर लैब मान — रमेश चावला",
        msg_en="A critical cholesterol value was recorded. Please review with the doctor.",
        msg_hi="एक गंभीर कोलेस्ट्रॉल मान दर्ज किया गया है। कृपया डॉक्टर से चर्चा करें।",
        url="/portal/caregiver/dependents", days_ago=6,
    )
    # Raw-SQL insert, not the ORM constructor — SQLAlchemy's default Enum
    # type binds by member .name ("o_pos"), but blood_group is VARCHAR(4),
    # sized for the short value code ("O+"). Every BloodGroup member's name
    # is 5-6 chars, so the ORM path always overflows this column (a
    # pre-existing bug, flagged separately — affects the real
    # blood_donor_service/blood_request_service too).
    await db.execute(
        text(
            "INSERT INTO blood_requests "
            "(id, request_code, patient_id, ordered_by, hospital_id, component_type, "
            " blood_group, units_required, priority, indication, status, required_by) "
            "VALUES (:id, :code, :patient_id, :ordered_by, :hospital_id, :component_type, "
            " :blood_group, :units, :priority, :indication, :status, :required_by)"
        ),
        {
            "id": uuid.uuid4(), "code": f"BRQ-{secrets.token_hex(4).upper()}",
            "patient_id": ramesh_elder.id, "ordered_by": cardio.id, "hospital_id": hosp_c.id,
            "component_type": ComponentType.prbc.value, "blood_group": ramesh_elder.blood_group,
            "units": 2, "priority": RequestPriority.routine.value,
            "indication": "Blood arranged ahead of planned elective cardiac work-up",
            "status": BloodRequestStatus.pending.value, "required_by": dt(-14),
        },
    )
    await db.commit()

    anjali = (await db.execute(select(Patient).where(Patient.full_name == "Anjali Chawla"))).scalar_one()
    await mk_vital(db, anjali, days_ago=3, recorded_by=RecordedBy.patient, bp_systolic=122, bp_diastolic=80, heart_rate=76, spo2=99, weight_kg=Decimal("62.0"))


async def story_chopra(db: AsyncSession, uma: Patient, ishaan: Patient, ananya: Patient) -> None:
    print("Building Chopra family journey...")
    gyn = await get_doctor_by_specialty(db, "gynecology")
    hosp = await get_hospital(db, gyn)

    # Real upcoming confirmed teleconsult.
    slot = (await db.execute(
        select(Slot).where(Slot.doctor_id == gyn.id, Slot.is_booked.is_(False), Slot.date >= d(1)).order_by(Slot.date).limit(1)
    )).scalar_one_or_none()
    if slot is not None:
        await appointment_service.book_appointment(uma.id, gyn.id, slot.id, "Routine annual wellness check", "teleconsult", db)
        print(f"  + upcoming teleconsult booked for Uma Chopra on {slot.date}")

    appt = await mk_past_teleconsult(db, uma, gyn, hosp, days_ago=9, chief_complaint="Irregular cycles, mild pelvic discomfort")
    enc = await mk_encounter(
        db, uma, gyn, hosp, appt, encounter_type=EncounterType.teleconsult, days_ago=9,
        chief_complaint="Irregular cycles, mild pelvic discomfort",
        full_note="Advised pelvic ultrasound and hormonal panel to rule out PCOS. Prescribed symptomatic relief in the interim.",
        patient_summary="We're running some tests to understand your cycle irregularity. Continue the prescribed medicine.",
        icd10="N92.6", dx_en="Irregular menstruation, unspecified", dx_hi="अनियमित मासिक धर्म",
    )
    await mk_prescription(
        db, uma, gyn, hosp, enc, days_ago=9, fulfillment_status=FulfillmentStatus.queued,
        items=[dict(drug_name="Mefenamic Acid 500mg", generic_name="Mefenamic Acid", dosage="500mg", frequency="Twice daily as needed",
                    duration_days=5, route="oral", with_food=True, instructions_en="Take with food for cramps", instructions_hi="दर्द होने पर भोजन के साथ लें")],
    )
    db.add(LabReport(
        patient_id=uma.id, encounter_id=enc.id, ordered_by=gyn.id, hospital_id=hosp.id,
        panel_name="Hormonal Panel", panel_name_hi="हार्मोनल पैनल", status=LabReportStatus.processing,
        report_date=d(-8), has_critical=False,
    ))
    await db.commit()
    await mk_invoice(
        db, uma, hosp, enc, appt, invoice_number="INV-2026-2005", days_ago=9,
        status=InvoiceStatus.unpaid, paid_amount_r=0,
        line_items=[("Teleconsultation", "टेलीकंसल्टेशन", "consultation", 900),
                    ("Hormonal Panel", "हार्मोनल पैनल", "lab", 1200), ("Medicines", "दवाइयां", "pharmacy", 120)],
    )
    await mk_notification(
        db, uma.user_id, event=NotificationEventType.invoice_generated,
        title_en="Invoice Generated", title_hi="इनवॉइस जनरेट हुआ",
        msg_en="A new invoice is awaiting payment.", msg_hi="एक नया इनवॉइस भुगतान की प्रतीक्षा में है।",
        url="/portal/billing", days_ago=9,
    )

    for child, age_desc in ((ishaan, "10-year"), (ananya, "14-year")):
        await mk_health_record(
            db, child, record_type=RecordType.vaccination, title="Scheduled immunization dose",
            description=f"Routine vaccination for {age_desc}-old, no adverse reaction.", recorded_by=None, days_ago=25,
        )
        await mk_vital(db, child, days_ago=25, recorded_by=RecordedBy.nurse, heart_rate=88, spo2=99, weight_kg=Decimal("30.0"))


async def story_kapoor(db: AsyncSession, shivani: Patient, rohit: Patient) -> None:
    print("Building Kapoor family journey (same-day full loop)...")
    genmed = await get_doctor_by_specialty(db, "general-medicine")
    hosp = await get_hospital(db, genmed)

    session = (await db.execute(
        select(OpdSession).where(OpdSession.doctor_id == genmed.id, OpdSession.session_date == d(0),
                                  OpdSession.status != OpdSessionStatus.CLOSED).limit(1)
    )).scalar_one_or_none()

    if session is not None:
        session_id = session.id
        result = await opd_booking_service.book_opd_token(
            db, session_id, patient_id=shivani.id, chief_complaint="Fever with body ache since 2 days",
        )
        # book_opd_token committed internally, expiring attributes on every
        # object in this session — refresh before mutating either row again.
        appt = (await db.execute(select(Appointment).where(Appointment.id == UUID(result["appointment_id"])))).scalar_one()
        session = (await db.execute(select(OpdSession).where(OpdSession.id == session_id))).scalar_one()
        now = datetime.now(timezone.utc)
        appt.status = AppointmentStatus.completed
        appt.actual_start_time = now
        appt.actual_end_time = now + timedelta(minutes=12)
        appt.checked_in_at = now - timedelta(minutes=10)
        session.tokens_completed += 1
        await db.commit()
    else:
        appt = await mk_past_opd_visit(db, shivani, genmed, hosp, days_ago=0, chief_complaint="Fever with body ache since 2 days")

    enc = await mk_encounter(
        db, shivani, genmed, hosp, appt, encounter_type=EncounterType.opd, days_ago=0,
        chief_complaint="Fever with body ache since 2 days",
        full_note="Temp 100.8F, no focal signs. Viral fever likely. Symptomatic treatment, CBC to rule out other causes.",
        patient_summary="Likely a viral fever. Rest, fluids, and the prescribed medicine should help within 3-4 days.",
        icd10="R50.9", dx_en="Fever, unspecified", dx_hi="बुखार",
    )
    await mk_prescription(
        db, shivani, genmed, hosp, enc, days_ago=0, fulfillment_status=FulfillmentStatus.collected,
        items=[dict(drug_name="Paracetamol 650mg", generic_name="Paracetamol", dosage="650mg", frequency="Thrice daily",
                    duration_days=4, route="oral", with_food=True, instructions_en="Take after meals", instructions_hi="भोजन के बाद लें"),
               dict(drug_name="ORS Sachets", generic_name="Oral Rehydration Salts", dosage="1 sachet", frequency="As needed",
                    duration_days=4, route="oral", with_food=False, instructions_en="Dissolve in 1L water", instructions_hi="1 लीटर पानी में घोलें")],
    )
    await mk_lab_report_legacy(
        db, shivani, genmed, hosp, enc, panel_en="Complete Blood Count", panel_hi="पूर्ण रक्त गणना",
        days_ago=0, status=LabReportStatus.released, has_critical=False,
        items=[("718-7", "Hemoglobin", "हीमोग्लोबिन", 12.8, "g/dL", 12.0, 15.5, "normal"),
               ("6690-2", "WBC Count", "श्वेत रक्त कणिका", 11800, "/µL", 4000, 11000, "high")],
    )
    await mk_invoice(
        db, shivani, hosp, enc, appt, invoice_number="INV-2026-2006", days_ago=0,
        status=InvoiceStatus.paid, paid_amount_r=1470.0, payment_method=PaymentMethod.upi,
        line_items=[("OPD Consultation", "ओपीडी परामर्श", "consultation", 600),
                    ("Complete Blood Count", "पूर्ण रक्त गणना", "lab", 500), ("Medicines", "दवाइयां", "pharmacy", 300)],
    )
    await mk_notification(
        db, shivani.user_id, event=NotificationEventType.payment_recorded,
        title_en="Payment Received", title_hi="भुगतान प्राप्त हुआ",
        msg_en="Your payment has been recorded. Thank you.", msg_hi="आपका भुगतान दर्ज कर लिया गया है। धन्यवाद।",
        url="/portal/billing", days_ago=0,
    )

    # Dependent (spouse): routine checkup, full journey.
    appt_r = await mk_past_opd_visit(db, rohit, genmed, hosp, days_ago=30, chief_complaint="Annual health checkup")
    enc_r = await mk_encounter(
        db, rohit, genmed, hosp, appt_r, encounter_type=EncounterType.opd, days_ago=30,
        chief_complaint="Annual health checkup", full_note="No complaints. Vitals within normal limits. Advised routine bloodwork annually.",
        patient_summary="All good! Routine annual bloodwork recommended.", icd10="Z00.00",
        dx_en="Encounter for general adult medical examination without abnormal findings", dx_hi="सामान्य वयस्क चिकित्सा परीक्षण",
    )
    await mk_prescription(
        db, rohit, genmed, hosp, enc_r, days_ago=30, fulfillment_status=FulfillmentStatus.collected,
        items=[dict(drug_name="Multivitamin", generic_name="Multivitamin", dosage="1 tablet", frequency="Once daily",
                    duration_days=90, route="oral", with_food=True, instructions_en="Take after breakfast", instructions_hi="नाश्ते के बाद लें")],
    )
    await mk_invoice(
        db, rohit, hosp, enc_r, appt_r, invoice_number="INV-2026-2007", days_ago=30,
        status=InvoiceStatus.paid, paid_amount_r=787.5, payment_method=PaymentMethod.card,
        line_items=[("OPD Consultation", "ओपीडी परामर्श", "consultation", 600), ("Medicines", "दवाइयां", "pharmacy", 150)],
    )

    myra = (await db.execute(select(Patient).where(Patient.full_name == "Myra Kapoor"))).scalar_one()
    await mk_vital(db, myra, days_ago=10, recorded_by=RecordedBy.nurse, heart_rate=104, spo2=99, weight_kg=Decimal("16.0"))
    await mk_health_record(
        db, myra, record_type=RecordType.vaccination, title="Routine immunization", description="On-schedule immunization dose administered.",
        recorded_by=None, days_ago=10,
    )


async def story_singh(db: AsyncSession, abhishek: Patient, harbans_elder: Patient) -> None:
    print("Building Singh family journey...")
    cardio = await get_doctor_by_specialty(db, "cardiology")
    hosp = await get_hospital(db, cardio)

    appt = await mk_past_teleconsult(db, abhishek, cardio, hosp, days_ago=5, chief_complaint="Intermittent chest discomfort on exertion")
    enc = await mk_encounter(
        db, abhishek, cardio, hosp, appt, encounter_type=EncounterType.teleconsult, days_ago=5,
        chief_complaint="Intermittent chest discomfort on exertion",
        full_note="ECG advised in-person; started on statin + low-dose aspirin pending workup. Lipid panel showed markedly abnormal LDL.",
        patient_summary="Your cholesterol level needs attention. Starting medication now; please complete the recommended tests.",
        icd10="R07.9", dx_en="Chest pain, unspecified", dx_hi="सीने में दर्द",
    )
    await mk_prescription(
        db, abhishek, cardio, hosp, enc, days_ago=5, fulfillment_status=FulfillmentStatus.flagged,
        validation_status=ValidationStatus.flagged, senior_review_required=True,
        flagged_reason="Aspirin + existing NSAID history — pharmacist review requested before dispensing.",
        items=[dict(drug_name="Atorvastatin 40mg", generic_name="Atorvastatin", dosage="40mg", frequency="Once daily at night",
                    duration_days=90, route="oral", with_food=False, instructions_en="Take at bedtime", instructions_hi="रात को सोने से पहले लें"),
               dict(drug_name="Aspirin 75mg", generic_name="Aspirin", dosage="75mg", frequency="Once daily",
                    duration_days=90, route="oral", with_food=True, instructions_en="Take after breakfast", instructions_hi="नाश्ते के बाद लें")],
    )
    await mk_lab_report_legacy(
        db, abhishek, cardio, hosp, enc, panel_en="Lipid Profile", panel_hi="लिपिड प्रोफ़ाइल",
        days_ago=4, status=LabReportStatus.released, has_critical=True,
        items=[("2093-3", "Total Cholesterol", "कुल कोलेस्ट्रॉल", 292, "mg/dL", 0, 200, "critical"),
               ("13457-7", "LDL Cholesterol", "एलडीएल कोलेस्ट्रॉल", 195, "mg/dL", 0, 130, "critical"),
               ("2571-8", "Triglycerides", "ट्राइग्लिसराइड्स", 210, "mg/dL", 0, 150, "high")],
    )
    await mk_invoice(
        db, abhishek, hosp, enc, appt, invoice_number="INV-2026-2008", days_ago=5,
        status=InvoiceStatus.paid, paid_amount_r=1732.5, payment_method=PaymentMethod.upi,
        line_items=[("Teleconsultation", "टेलीकंसल्टेशन", "consultation", 900),
                    ("Lipid Profile", "लिपिड प्रोफ़ाइल", "lab", 600), ("Medicines", "दवाइयां", "pharmacy", 150)],
    )
    await mk_notification(
        db, abhishek.user_id, event=NotificationEventType.critical_lab_value,
        title_en="Critical Lab Value", title_hi="गंभीर लैब मान",
        msg_en="A critical cholesterol value was recorded on your recent report. Please consult your doctor promptly.",
        msg_hi="आपकी हालिया रिपोर्ट में एक गंभीर कोलेस्ट्रॉल मान दर्ज किया गया है। कृपया शीघ्र डॉक्टर से संपर्क करें।",
        url="/portal/reports", days_ago=4,
    )

    slot = (await db.execute(
        select(Slot).where(Slot.doctor_id == cardio.id, Slot.is_booked.is_(False), Slot.date >= d(1)).order_by(Slot.date).limit(1)
    )).scalar_one_or_none()
    if slot is not None:
        await appointment_service.book_appointment(abhishek.id, cardio.id, slot.id, "Follow-up: review lipid panel response to statin", "teleconsult", db)
        print(f"  + upcoming teleconsult booked for Abhishek Singh on {slot.date}")

    # Dependent (elderly parent): general medicine visit + donor-direction blood-bank link.
    genmed = await get_doctor_by_specialty(db, "general-medicine")
    hosp_g = await get_hospital(db, genmed)
    appt_e = await mk_past_opd_visit(db, harbans_elder, genmed, hosp_g, days_ago=18, chief_complaint="Seasonal cough and mild fatigue")
    enc_e = await mk_encounter(
        db, harbans_elder, genmed, hosp_g, appt_e, encounter_type=EncounterType.opd, days_ago=18,
        chief_complaint="Seasonal cough and mild fatigue",
        full_note="Mild upper respiratory infection. Supportive care advised. No red flags for a senior citizen.",
        patient_summary="A mild seasonal infection. Rest and the prescribed syrup should resolve it within a week.",
        icd10="J06.9", dx_en="Acute upper respiratory infection, unspecified", dx_hi="तीव्र ऊपरी श्वसन संक्रमण",
    )
    await mk_prescription(
        db, harbans_elder, genmed, hosp_g, enc_e, days_ago=18, fulfillment_status=FulfillmentStatus.collected,
        items=[dict(drug_name="Cough Syrup (Dextromethorphan)", generic_name="Dextromethorphan", dosage="10ml", frequency="Thrice daily",
                    duration_days=5, route="oral", with_food=False, instructions_en="Shake well before use", instructions_hi="उपयोग से पहले अच्छी तरह हिलाएं")],
    )
    await mk_invoice(
        db, harbans_elder, hosp_g, enc_e, appt_e, invoice_number="INV-2026-2009", days_ago=18,
        status=InvoiceStatus.paid, paid_amount_r=735.0, payment_method=PaymentMethod.cash,
        line_items=[("OPD Consultation", "ओपीडी परामर्श", "consultation", 600), ("Medicines", "दवाइयां", "pharmacy", 100)],
    )
    # Raw-SQL insert — see the matching note in story_chawla (the ORM Enum
    # path always overflows the VARCHAR(4) blood_group column).
    await db.execute(
        text(
            "INSERT INTO blood_donors "
            "(id, donor_code, patient_id, full_name, date_of_birth, gender, blood_group, "
            " status, deferral_type, deferral_reason, registered_hospital_id, "
            " consent_data_processing, consent_data_processing_at, consent_policy_version) "
            "VALUES (:id, :code, :patient_id, :full_name, :dob, :gender, :blood_group, "
            " :status, :deferral_type, :deferral_reason, :hospital_id, "
            " :consent, :consent_at, :consent_version)"
        ),
        {
            "id": uuid.uuid4(), "code": f"DNR-{secrets.token_hex(4).upper()}",
            "patient_id": harbans_elder.id, "full_name": harbans_elder.full_name,
            "dob": harbans_elder.date_of_birth, "gender": harbans_elder.gender.value,
            "blood_group": harbans_elder.blood_group, "status": DonorStatus.deferred.value,
            "deferral_type": DeferralType.permanent.value,
            "deferral_reason": "Age above eligible donation threshold — registry record only.",
            "hospital_id": hosp_g.id, "consent": True,
            "consent_at": datetime.now(timezone.utc), "consent_version": DPDP_POLICY_VERSION,
        },
    )
    await db.commit()

    neha = (await db.execute(select(Patient).where(Patient.full_name == "Neha Singh"))).scalar_one()
    await mk_vital(db, neha, days_ago=2, recorded_by=RecordedBy.patient, bp_systolic=116, bp_diastolic=74, heart_rate=70, spo2=99, weight_kg=Decimal("60.0"))


# ── Orchestration ────────────────────────────────────────────────────────────

async def main() -> None:
    async with AsyncSessionLocal() as db:
        await clear_patient_domain(db)
        mains = await create_main_patients(db)
        families = await create_families(db, mains)

        await story_shukla(db, mains["Prashant Shukla"], families["Prashant Shukla"][1])
        await story_chawla(db, mains["Dinesh Chawla"], families["Dinesh Chawla"][0])
        await story_chopra(db, mains["Uma Chopra"], families["Uma Chopra"][0], families["Uma Chopra"][1])
        await story_kapoor(db, mains["Shivani Kapoor"], families["Shivani Kapoor"][0])
        await story_singh(db, mains["Abhishek Singh"], families["Abhishek Singh"][1])

        print("\nDone. Login credentials:")
        for pd in MAIN_PATIENTS:
            print(f"  {pd['full_name']:<20} {pd['mobile']}  password={pd['password']}  (OTP 1234 in dev)")


if __name__ == "__main__":
    import asyncio
    asyncio.run(main())
