"""Blood Bank demo seed — layered onto the 5-family patient-journey dataset.

Run standalone (targets whatever DATABASE_URL is active, e.g. the
docker-compose Postgres on localhost:5432/regency), after
``scripts/seed_patient_journey_demo.py`` has created the 15-patient family
dataset (Chopra / Shukla / Chawla / Kapoor / Singh):

    cd backend && python scripts/seed_blood_bank_demo.py

Idempotent: clears every ``blood_*`` / ``transfusion_reactions`` row first
(FK-safe order), then rebuilds the full domain from scratch. Does not touch
patients, doctors, hospitals, or any other portal's data. Safe to re-run —
unlike the raw-SQL blood-bank hooks inside ``seed_patient_journey_demo.py``
(which deliberately never wipe ``blood_donors``, so repeated runs of *that*
script duplicate rows), this script always starts from a clean slate.

Builds, against the real seeded patients:

    - 22 donors (19 general community + 3 who are also seeded patients:
      Harbans Singh, permanently deferred for age; Dinesh Chawla, an
      autologous donor banking blood for his own knee surgery; Anjali
      Chawla, a voluntary donor), spanning every :class:`DonorStatus` /
      :class:`DeferralType`.
    - ~20 donations covering every :class:`DonationStatus` /
      :class:`ScreeningStatus`: completed + released stock, a reactive
      donation whose units were discarded, two awaiting result entry, one
      same-day camp donation with results entered but not yet officer-
      reviewed.
    - ~30 units spanning every :class:`BloodUnitStatus` (quarantine /
      available / reserved / crossmatched / issued / transfused / discarded
      / expired), including two 5-day-shelf platelet units ("expiring
      soon") and one PRBC unit already past its 42-day shelf life
      ("expired" wastage demo for a rare B- group).
    - 4 camps spanning every :class:`CampStatus`.
    - A full Phase-2 clinical loop against 6 of the real patients, matched
      to their actual blood group + conditions and ordered by real
      doctors of the relevant specialty: a pre-op cardiac work-up with one
      compatible + one antibody-rejected crossmatch, an emergency GI-bleed
      request awaiting reservation, a fully-transfused postpartum
      haemorrhage, an autologous pre-op knee-surgery request, a paediatric
      elective-surgery unit on standby, a road-traffic-accident trauma
      case with a transfusion reaction, and a cancelled pre-op request —
      spanning every :class:`BloodRequestStatus`.
"""

from __future__ import annotations

import os
import sys
from datetime import date, datetime, timedelta, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import AsyncSessionLocal
from app.models.blood_bank import (
    BloodCamp,
    BloodCrossmatch,
    BloodDonation,
    BloodDonor,
    BloodRequest,
    BloodRequestStatus,
    BloodTransfusion,
    BloodUnit,
    BloodUnitStatus,
    CampStatus,
    ComponentType,
    CrossmatchMethod,
    CrossmatchResult,
    CrossmatchStatus,
    DeferralType,
    DonationScreening,
    DonationStatus,
    DonationType,
    DonorStatus,
    ReactionSeverity,
    ReactionType,
    RequestPriority,
    ScreeningResult,
    ScreeningStatus,
    TransfusionReaction,
    TransfusionStatus,
)
from app.models.blood_bank import BloodGroup as BG
from app.models.doctor import Doctor
from app.models.hospital import Hospital
from app.models.patient import Gender, Patient
from app.models.specialty import Specialty
from app.models.user import User, UserRole
from app.services.blood_inventory_service import COMPONENT_SHELF_LIFE_DAYS

CONSENT_VERSION = "2026-05-v1"
_TRANSFUSION_CHARGE_PAISE = 150_000  # ₹1,500 per unit (E1 money invariant)

NOW = datetime.now(timezone.utc)


async def _clear_blood_bank(db: AsyncSession) -> None:
    """Wipe only the blood-bank domain (children before parents)."""
    for model in (
        TransfusionReaction,
        BloodTransfusion,
        BloodCrossmatch,
        BloodRequest,
        BloodUnit,
        DonationScreening,
        BloodDonation,
        BloodDonor,
        BloodCamp,
    ):
        await db.execute(delete(model))
    await db.commit()
    print("✓ Cleared existing blood-bank rows")


async def _load_doctor(db: AsyncSession, slug: str, offset: int = 0) -> Doctor | None:
    rows = (
        (
            await db.execute(
                select(Doctor)
                .join(Specialty, Doctor.specialty_id == Specialty.id)
                .where(Specialty.slug == slug)
                .order_by(Doctor.id)
            )
        )
        .scalars()
        .all()
    )
    if not rows:
        return None
    return rows[offset % len(rows)]


# (name, blood group, gender, mobile, weight, city) — realistic ABO/Rh spread
# across the three real hospitals.
_DONORS = [
    ("Rajesh Kumar", BG.o_pos, Gender.male, "9000000101", 72, "Kanpur"),
    ("Asha Verma", BG.o_pos, Gender.female, "9000000102", 58, "Kanpur"),
    ("Imran Sheikh", BG.b_pos, Gender.male, "9000000103", 68, "Kanpur"),
    ("Sunita Devi", BG.a_pos, Gender.female, "9000000104", 55, "Lucknow"),
    ("Vikram Singh", BG.a_pos, Gender.male, "9000000105", 80, "Lucknow"),
    ("Pooja Sharma", BG.ab_pos, Gender.female, "9000000106", 60, "Lucknow"),
    ("Mohan Lal", BG.b_neg, Gender.male, "9000000107", 70, "Gorakhpur"),
    ("Fatima Khan", BG.o_neg, Gender.female, "9000000108", 54, "Gorakhpur"),
    ("Arjun Yadav", BG.o_pos, Gender.male, "9000000109", 75, "Gorakhpur"),
    ("Neha Gupta", BG.a_neg, Gender.female, "9000000110", 52, "Kanpur"),
    ("Sanjay Mishra", BG.b_pos, Gender.male, "9000000111", 78, "Kanpur"),
    ("Kavita Rao", BG.ab_neg, Gender.female, "9000000112", 56, "Lucknow"),
    ("Deepak Chauhan", BG.o_neg, Gender.male, "9000000113", 74, "Lucknow"),
    ("Ritu Malhotra", BG.o_neg, Gender.female, "9000000114", 58, "Gorakhpur"),
    ("Anil Kumar", BG.b_neg, Gender.male, "9000000115", 70, "Gorakhpur"),
    ("Meena Tiwari", BG.b_neg, Gender.female, "9000000116", 54, "Kanpur"),
    ("Suresh Pandey", BG.a_neg, Gender.male, "9000000117", 66, "Lucknow"),
    ("Nisha Agarwal", BG.ab_neg, Gender.female, "9000000118", 52, "Gorakhpur"),
    ("Ravi Prakash", BG.o_pos, Gender.male, "9000000119", 80, "Kanpur"),
]


async def main() -> None:
    async with AsyncSessionLocal() as db:
        patients = {p.full_name: p for p in (await db.execute(select(Patient))).scalars().all()}
        hospitals = {h.city: h for h in (await db.execute(select(Hospital))).scalars().all()}
        required_patients = [
            "Harbans Singh", "Dinesh Chawla", "Anjali Chawla", "Ramesh Chawla",
            "Prashant Shukla", "Uma Chopra", "Shivani Kapoor", "Myra Kapoor",
            "Abhishek Singh",
        ]
        missing = [n for n in required_patients if n not in patients]
        if missing or not hospitals:
            print(f"✗ Aborting: missing patients {missing} or hospitals — run "
                  f"scripts/seed_patient_journey_demo.py first.")
            return

        await _clear_blood_bank(db)

        tech = (
            await db.execute(select(User).where(User.role == UserRole.blood_bank_technician).limit(1))
        ).scalar_one_or_none()
        officer = (
            await db.execute(select(User).where(User.role == UserRole.blood_bank_officer).limit(1))
        ).scalar_one_or_none()
        tech_id = tech.id if tech else None
        officer_id = officer.id if officer else None

        # ── Donors ──────────────────────────────────────────────────────
        donors: dict[str, BloodDonor] = {}
        for i, (name, group, gender, mobile, weight, city) in enumerate(_DONORS):
            hosp = hospitals.get(city, next(iter(hospitals.values())))
            donor = BloodDonor(
                donor_code=f"DNR-{i + 1:06d}",
                full_name=name,
                blood_group=group,
                gender=gender,
                mobile=mobile,
                weight_kg=weight,
                city=city,
                occupation="Volunteer",
                registered_hospital_id=hosp.id,
                status=DonorStatus.active,
                total_donations=i % 4,
                consent_data_processing=True,
                consent_data_processing_at=NOW,
                consent_policy_version=CONSENT_VERSION,
                registered_by=officer_id,
            )
            donors[name] = donor
            db.add(donor)

        # Frequent donors recently donated → eligibility blocked (demo).
        donors["Arjun Yadav"].last_donation_date = date.today() - timedelta(days=20)
        donors["Ritu Malhotra"].last_donation_date = date.today() - timedelta(days=40)
        # Temporary deferral — low haemoglobin at her latest attempt (she has
        # earlier completed donations on record, added below).
        donors["Kavita Rao"].status = DonorStatus.deferred
        donors["Kavita Rao"].deferral_type = DeferralType.temporary
        donors["Kavita Rao"].deferral_reason = "Low haemoglobin at last screening"
        donors["Kavita Rao"].deferred_until = date.today() + timedelta(days=60)

        # ── Patient-linked donors ──────────────────────────────────────
        harbans_p, dinesh_p, anjali_p = patients["Harbans Singh"], patients["Dinesh Chawla"], patients["Anjali Chawla"]
        harbans_donor = BloodDonor(
            donor_code="DNR-000020",
            full_name=harbans_p.full_name,
            patient_id=harbans_p.id,
            date_of_birth=harbans_p.date_of_birth,
            gender=harbans_p.gender,
            blood_group=BG(harbans_p.blood_group),
            weight_kg=68,
            city="Gorakhpur",
            registered_hospital_id=hospitals["Gorakhpur"].id,
            status=DonorStatus.deferred,
            deferral_type=DeferralType.permanent,
            deferral_reason="Age above eligible donation threshold — registry record only.",
            consent_data_processing=True,
            consent_data_processing_at=NOW,
            consent_policy_version=CONSENT_VERSION,
            registered_by=officer_id,
        )
        dinesh_donor = BloodDonor(
            donor_code="DNR-000021",
            full_name=dinesh_p.full_name,
            patient_id=dinesh_p.id,
            date_of_birth=dinesh_p.date_of_birth,
            gender=dinesh_p.gender,
            blood_group=BG(dinesh_p.blood_group),
            weight_kg=78,
            city="Lucknow",
            registered_hospital_id=hospitals["Lucknow"].id,
            status=DonorStatus.active,
            consent_data_processing=True,
            consent_data_processing_at=NOW,
            consent_policy_version=CONSENT_VERSION,
            registered_by=officer_id,
        )
        anjali_donor = BloodDonor(
            donor_code="DNR-000022",
            full_name=anjali_p.full_name,
            patient_id=anjali_p.id,
            date_of_birth=anjali_p.date_of_birth,
            gender=anjali_p.gender,
            blood_group=BG(anjali_p.blood_group),
            weight_kg=58,
            city="Lucknow",
            registered_hospital_id=hospitals["Lucknow"].id,
            status=DonorStatus.active,
            total_donations=1,
            consent_data_processing=True,
            consent_data_processing_at=NOW,
            consent_policy_version=CONSENT_VERSION,
            registered_by=officer_id,
        )
        db.add_all([harbans_donor, dinesh_donor, anjali_donor])
        await db.flush()

        unit_seq = 0
        don_seq = 0

        def _make_unit(
            donation: BloodDonation,
            comp: ComponentType,
            group: BG,
            *,
            status: BloodUnitStatus,
            collected_at: datetime,
            discard_reason: str | None = None,
        ) -> BloodUnit:
            nonlocal unit_seq
            unit_seq += 1
            prefix = {
                ComponentType.whole_blood: "WB",
                ComponentType.prbc: "PRBC",
                ComponentType.ffp: "FFP",
                ComponentType.platelet: "PLT",
                ComponentType.cryoprecipitate: "CRYO",
                ComponentType.prp: "PRP",
            }[comp]
            return BloodUnit(
                unit_number=f"{prefix}-{unit_seq:06d}",
                donation_id=donation.id,
                hospital_id=donation.hospital_id,
                component_type=comp,
                blood_group=group,
                volume_ml=280 if comp == ComponentType.prbc else 220,
                collected_at=collected_at,
                expiry_date=collected_at + timedelta(days=COMPONENT_SHELF_LIFE_DAYS[comp]),
                status=status,
                storage_location=f"Fridge-{prefix[0]}",
                discard_reason=discard_reason,
            )

        async def _completed_donation(
            donor: BloodDonor,
            components: list[ComponentType],
            *,
            days_ago: int,
            donation_type: DonationType = DonationType.voluntary,
        ) -> list[BloodUnit]:
            nonlocal don_seq
            don_seq += 1
            collected = NOW - timedelta(days=days_ago)
            donation = BloodDonation(
                donation_code=f"DON-{don_seq:06d}",
                donor_id=donor.id,
                hospital_id=donor.registered_hospital_id,
                donation_type=donation_type,
                donation_date=collected,
                blood_group=donor.blood_group,
                volume_ml=450,
                hemoglobin=13.5,
                bp_systolic=120,
                bp_diastolic=80,
                pulse=74,
                weight_kg=donor.weight_kg,
                status=DonationStatus.completed,
                collected_by=tech_id,
            )
            db.add(donation)
            await db.flush()
            db.add(
                DonationScreening(
                    donation_id=donation.id,
                    abo_group=donor.blood_group,
                    hiv=ScreeningResult.non_reactive,
                    hbsag=ScreeningResult.non_reactive,
                    hcv=ScreeningResult.non_reactive,
                    syphilis=ScreeningResult.non_reactive,
                    malaria=ScreeningResult.non_reactive,
                    status=ScreeningStatus.passed,
                    tested_by=tech_id,
                    tested_at=collected + timedelta(hours=4),
                    reviewed_by=officer_id,
                    reviewed_at=collected + timedelta(hours=6),
                )
            )
            units = [
                _make_unit(donation, comp, donor.blood_group, status=BloodUnitStatus.available, collected_at=collected)
                for comp in components
            ]
            db.add_all(units)
            return units

        # Released stock across groups + components — populates the grid.
        ramesh_units1 = await _completed_donation(donors["Rajesh Kumar"], [ComponentType.prbc, ComponentType.ffp], days_ago=10)
        ramesh_units2 = await _completed_donation(donors["Asha Verma"], [ComponentType.prbc, ComponentType.ffp], days_ago=8)
        await _completed_donation(donors["Imran Sheikh"], [ComponentType.prbc], days_ago=6)
        await _completed_donation(donors["Sunita Devi"], [ComponentType.prbc, ComponentType.ffp], days_ago=5)
        uma_units = await _completed_donation(donors["Vikram Singh"], [ComponentType.prbc], days_ago=4)
        await _completed_donation(donors["Arjun Yadav"], [ComponentType.prbc, ComponentType.ffp], days_ago=3)
        # Platelet donations (5-day shelf) → naturally "expiring soon".
        await _completed_donation(donors["Pooja Sharma"], [ComponentType.platelet], days_ago=1)
        await _completed_donation(donors["Sanjay Mishra"], [ComponentType.platelet], days_ago=2)
        # Rh-negative / rare-group stock for the trauma + paediatric cases.
        shivani_units1 = await _completed_donation(donors["Mohan Lal"], [ComponentType.prbc], days_ago=5)
        shivani_units2 = await _completed_donation(donors["Deepak Chauhan"], [ComponentType.prbc, ComponentType.ffp], days_ago=6)
        await _completed_donation(donors["Fatima Khan"], [ComponentType.prbc], days_ago=7)
        await _completed_donation(donors["Ritu Malhotra"], [ComponentType.prbc], days_ago=4)
        myra_units = await _completed_donation(donors["Anil Kumar"], [ComponentType.prbc], days_ago=5)
        await _completed_donation(donors["Suresh Pandey"], [ComponentType.prbc], days_ago=9)
        await _completed_donation(donors["Nisha Agarwal"], [ComponentType.prbc], days_ago=3)
        # Kavita Rao's earlier donation, before her temporary deferral.
        await _completed_donation(donors["Kavita Rao"], [ComponentType.prbc], days_ago=15)
        # Anjali Chawla — voluntary donor (also a seeded patient).
        await _completed_donation(anjali_donor, [ComponentType.prbc], days_ago=12)
        # Dinesh Chawla — autologous unit banked for his own knee surgery.
        dinesh_units = await _completed_donation(
            dinesh_donor, [ComponentType.prbc], days_ago=2, donation_type=DonationType.autologous
        )

        # A rare B- unit that aged past PRBC shelf life without being used —
        # expiry / wastage demo for a low-turnover group.
        don_seq += 1
        meena_collected = NOW - timedelta(days=50)
        meena_donation = BloodDonation(
            donation_code=f"DON-{don_seq:06d}",
            donor_id=donors["Meena Tiwari"].id,
            hospital_id=donors["Meena Tiwari"].registered_hospital_id,
            donation_type=DonationType.voluntary,
            donation_date=meena_collected,
            blood_group=donors["Meena Tiwari"].blood_group,
            volume_ml=450,
            hemoglobin=13.2,
            weight_kg=donors["Meena Tiwari"].weight_kg,
            status=DonationStatus.completed,
            collected_by=tech_id,
        )
        db.add(meena_donation)
        await db.flush()
        db.add(
            DonationScreening(
                donation_id=meena_donation.id,
                abo_group=donors["Meena Tiwari"].blood_group,
                hiv=ScreeningResult.non_reactive,
                hbsag=ScreeningResult.non_reactive,
                hcv=ScreeningResult.non_reactive,
                syphilis=ScreeningResult.non_reactive,
                malaria=ScreeningResult.non_reactive,
                status=ScreeningStatus.passed,
                tested_by=tech_id,
                tested_at=meena_collected + timedelta(hours=4),
                reviewed_by=officer_id,
                reviewed_at=meena_collected + timedelta(hours=6),
            )
        )
        db.add(
            _make_unit(
                meena_donation, ComponentType.prbc, donors["Meena Tiwari"].blood_group,
                status=BloodUnitStatus.expired, collected_at=meena_collected,
            )
        )

        # Reactive donation → screening failed → units discarded (wastage demo).
        don_seq += 1
        reactive_collected = NOW - timedelta(days=7)
        reactive = BloodDonation(
            donation_code=f"DON-{don_seq:06d}",
            donor_id=donors["Neha Gupta"].id,
            hospital_id=donors["Neha Gupta"].registered_hospital_id,
            donation_type=DonationType.voluntary,
            donation_date=reactive_collected,
            blood_group=donors["Neha Gupta"].blood_group,
            volume_ml=450,
            status=DonationStatus.discarded,
            collected_by=tech_id,
        )
        db.add(reactive)
        await db.flush()
        db.add(
            DonationScreening(
                donation_id=reactive.id,
                abo_group=donors["Neha Gupta"].blood_group,
                hiv=ScreeningResult.non_reactive,
                hbsag=ScreeningResult.reactive,
                hcv=ScreeningResult.non_reactive,
                syphilis=ScreeningResult.non_reactive,
                malaria=ScreeningResult.non_reactive,
                status=ScreeningStatus.failed,
                tested_by=tech_id,
                tested_at=reactive_collected + timedelta(hours=4),
                reviewed_by=officer_id,
                reviewed_at=reactive_collected + timedelta(hours=5),
                remarks="HBsAg reactive — unit discarded",
            )
        )
        db.add(
            _make_unit(
                reactive, ComponentType.prbc, donors["Neha Gupta"].blood_group,
                status=BloodUnitStatus.discarded, collected_at=reactive_collected,
                discard_reason="HBsAg reactive",
            )
        )

        # Fresh donations awaiting screening (quarantine + pending worklist demo).
        for donor in (donors["Rajesh Kumar"], donors["Arjun Yadav"]):
            don_seq += 1
            collected = NOW - timedelta(hours=3)
            donation = BloodDonation(
                donation_code=f"DON-{don_seq:06d}",
                donor_id=donor.id,
                hospital_id=donor.registered_hospital_id,
                donation_type=DonationType.voluntary,
                donation_date=collected,
                blood_group=donor.blood_group,
                volume_ml=450,
                hemoglobin=13.0,
                status=DonationStatus.separated,
                collected_by=tech_id,
            )
            db.add(donation)
            await db.flush()
            db.add(
                DonationScreening(donation_id=donation.id, abo_group=donor.blood_group, status=ScreeningStatus.pending)
            )
            db.add(
                _make_unit(
                    donation, ComponentType.prbc, donor.blood_group,
                    status=BloodUnitStatus.quarantine, collected_at=collected,
                )
            )

        # Same-day camp collection — technician has entered TTI results but
        # the officer hasn't reviewed yet (screening-review worklist demo).
        don_seq += 1
        ravi_collected = NOW - timedelta(hours=5)
        ravi_donation = BloodDonation(
            donation_code=f"DON-{don_seq:06d}",
            donor_id=donors["Ravi Prakash"].id,
            hospital_id=donors["Ravi Prakash"].registered_hospital_id,
            donation_type=DonationType.voluntary,
            donation_date=ravi_collected,
            blood_group=donors["Ravi Prakash"].blood_group,
            volume_ml=450,
            hemoglobin=14.1,
            bp_systolic=124,
            bp_diastolic=78,
            pulse=72,
            weight_kg=donors["Ravi Prakash"].weight_kg,
            status=DonationStatus.separated,
            collected_by=tech_id,
        )
        db.add(ravi_donation)
        await db.flush()
        db.add(
            DonationScreening(
                donation_id=ravi_donation.id,
                abo_group=donors["Ravi Prakash"].blood_group,
                hiv=ScreeningResult.non_reactive,
                hbsag=ScreeningResult.non_reactive,
                hcv=ScreeningResult.non_reactive,
                syphilis=ScreeningResult.non_reactive,
                malaria=ScreeningResult.non_reactive,
                status=ScreeningStatus.entered,
                tested_by=tech_id,
                tested_at=ravi_collected + timedelta(hours=3),
            )
        )
        for comp in (ComponentType.prbc, ComponentType.ffp):
            db.add(
                _make_unit(
                    ravi_donation, comp, donors["Ravi Prakash"].blood_group,
                    status=BloodUnitStatus.quarantine, collected_at=ravi_collected,
                )
            )

        await db.flush()

        # ── Camps — one per CampStatus ─────────────────────────────────
        camp1 = BloodCamp(
            camp_code="CAMP-000001", name="Regency Voluntary Blood Drive",
            hospital_id=hospitals["Kanpur"].id, location="Kanpur City Hall",
            organizer="Rotary Club", scheduled_date=date.today() - timedelta(days=9),
            target_units=50, status=CampStatus.completed, created_by=officer_id,
        )
        camp2 = BloodCamp(
            camp_code="CAMP-000002", name="Campus Donation Camp",
            hospital_id=hospitals["Lucknow"].id, location="Engineering College, Lucknow",
            organizer="NSS Unit", scheduled_date=date.today() + timedelta(days=14),
            target_units=40, status=CampStatus.planned, created_by=officer_id,
        )
        camp3 = BloodCamp(
            camp_code="CAMP-000003", name="Riverside Community Blood Camp",
            hospital_id=hospitals["Kanpur"].id, location="Kanpur Riverside Community Hall",
            organizer="Lions Club", scheduled_date=date.today(),
            target_units=45, status=CampStatus.active, created_by=officer_id,
        )
        camp4 = BloodCamp(
            camp_code="CAMP-000004", name="Sector 12 Corporate Blood Drive",
            hospital_id=hospitals["Gorakhpur"].id, location="Sector 12 IT Park, Gorakhpur",
            organizer="Regency CSR Cell", scheduled_date=date.today() - timedelta(days=25),
            target_units=60, status=CampStatus.cancelled, created_by=officer_id,
            notes="Venue withdrawn two days before the drive; rescheduled for next quarter.",
        )
        db.add_all([camp1, camp2, camp3, camp4])
        await db.flush()
        camp_donations = list((await db.execute(select(BloodDonation).limit(3))).scalars().all())
        for d in camp_donations:
            d.camp_id = camp1.id
        ravi_donation.camp_id = camp3.id

        # ══════════════════════════════════════════════════════════════
        # Phase 2 — clinical requests, matched to real patients' actual
        # blood group + conditions, ordered by real doctors.
        # ══════════════════════════════════════════════════════════════
        ramesh = patients["Ramesh Chawla"]
        prashant = patients["Prashant Shukla"]
        uma = patients["Uma Chopra"]
        dinesh = patients["Dinesh Chawla"]
        shivani = patients["Shivani Kapoor"]
        myra = patients["Myra Kapoor"]
        abhishek = patients["Abhishek Singh"]

        cardio = await _load_doctor(db, "cardiology")
        cardio2 = await _load_doctor(db, "cardiology", offset=1)
        emergency1 = await _load_doctor(db, "emergency")
        emergency2 = await _load_doctor(db, "emergency", offset=1)
        gynae = await _load_doctor(db, "gynecology")
        ortho = await _load_doctor(db, "orthopedics")
        pediatrics = await _load_doctor(db, "pediatrics")

        req_seq = 0
        xfus_seq = 0
        reaction_count = 0

        ramesh_unit1 = next(u for u in ramesh_units1 if u.component_type == ComponentType.prbc)
        ramesh_unit2 = next(u for u in ramesh_units2 if u.component_type == ComponentType.prbc)
        uma_unit = next(u for u in uma_units if u.component_type == ComponentType.prbc)
        dinesh_unit = next(u for u in dinesh_units if u.component_type == ComponentType.prbc)
        shivani_unit1 = next(u for u in shivani_units1 if u.component_type == ComponentType.prbc)
        shivani_unit2 = next(u for u in shivani_units2 if u.component_type == ComponentType.prbc)
        myra_unit = next(u for u in myra_units if u.component_type == ComponentType.prbc)

        # R1 — Ramesh Chawla (O+, elderly): pre-op cardiac work-up. One unit
        # crossmatch-compatible, one released after an antibody rejection.
        req_seq += 1
        ramesh_req = BloodRequest(
            request_code=f"REQ-{req_seq:06d}",
            patient_id=ramesh.id,
            ordered_by=cardio.id if cardio else None,
            hospital_id=cardio.hospital_id if cardio else hospitals["Gorakhpur"].id,
            component_type=ComponentType.prbc,
            blood_group=BG(ramesh.blood_group),
            units_required=2,
            priority=RequestPriority.urgent,
            indication="Pre-operative crossmatch — elective cardiac catheterization",
            status=BloodRequestStatus.crossmatched,
            created_by=tech_id,
        )
        db.add(ramesh_req)
        await db.flush()
        ramesh_unit1.status = BloodUnitStatus.crossmatched
        db.add(
            BloodCrossmatch(
                request_id=ramesh_req.id, unit_id=ramesh_unit1.id, patient_id=ramesh.id,
                method=CrossmatchMethod.coombs, result=CrossmatchResult.compatible,
                status=CrossmatchStatus.reviewed, crossmatched_by=tech_id, reviewed_by=officer_id,
                crossmatched_at=NOW - timedelta(hours=20), reviewed_at=NOW - timedelta(hours=19),
            )
        )
        db.add(
            BloodCrossmatch(
                request_id=ramesh_req.id, unit_id=ramesh_unit2.id, patient_id=ramesh.id,
                method=CrossmatchMethod.coombs, result=CrossmatchResult.incompatible,
                status=CrossmatchStatus.rejected, crossmatched_by=tech_id, reviewed_by=officer_id,
                crossmatched_at=NOW - timedelta(hours=20), reviewed_at=NOW - timedelta(hours=19),
                remarks="Unexpected antibody on AHG phase — unit released, replacement being sourced",
            )
        )

        # R2 — Prashant Shukla (B+, diabetes + hypertension): pending
        # emergency GI-bleed request, not yet reserved.
        req_seq += 1
        db.add(
            BloodRequest(
                request_code=f"REQ-{req_seq:06d}",
                patient_id=prashant.id,
                ordered_by=emergency1.id if emergency1 else None,
                hospital_id=emergency1.hospital_id if emergency1 else hospitals["Lucknow"].id,
                component_type=ComponentType.prbc,
                blood_group=BG(prashant.blood_group),
                units_required=2,
                priority=RequestPriority.emergency,
                indication="Upper GI bleed — active haematemesis, Hb dropping",
                status=BloodRequestStatus.pending,
                created_by=tech_id,
            )
        )

        # R3 — Uma Chopra (A+): postpartum haemorrhage, fully transfused.
        req_seq += 1
        uma_req = BloodRequest(
            request_code=f"REQ-{req_seq:06d}",
            patient_id=uma.id,
            ordered_by=gynae.id if gynae else None,
            hospital_id=gynae.hospital_id if gynae else hospitals["Lucknow"].id,
            component_type=ComponentType.prbc,
            blood_group=BG(uma.blood_group),
            units_required=1,
            priority=RequestPriority.emergency,
            indication="Post-partum haemorrhage — Hb 7.2 g/dL after delivery",
            status=BloodRequestStatus.fulfilled,
            created_by=tech_id,
        )
        db.add(uma_req)
        await db.flush()
        uma_unit.status = BloodUnitStatus.transfused
        db.add(
            BloodCrossmatch(
                request_id=uma_req.id, unit_id=uma_unit.id, patient_id=uma.id,
                method=CrossmatchMethod.gel, result=CrossmatchResult.compatible,
                status=CrossmatchStatus.reviewed, crossmatched_by=tech_id, reviewed_by=officer_id,
                crossmatched_at=NOW - timedelta(hours=6), reviewed_at=NOW - timedelta(hours=5),
            )
        )
        xfus_seq += 1
        db.add(
            BloodTransfusion(
                transfusion_code=f"TRF-{xfus_seq:06d}",
                request_id=uma_req.id, unit_id=uma_unit.id, patient_id=uma.id,
                status=TransfusionStatus.completed,
                issued_by=tech_id, administered_by=tech_id,
                issued_at=NOW - timedelta(hours=4), started_at=NOW - timedelta(hours=3, minutes=50),
                completed_at=NOW - timedelta(hours=2), charge_paise=_TRANSFUSION_CHARGE_PAISE,
            )
        )

        # R4 — Dinesh Chawla (O+, osteoarthritis knee): his own autologous
        # unit reserved for his scheduled knee replacement.
        req_seq += 1
        dinesh_req = BloodRequest(
            request_code=f"REQ-{req_seq:06d}",
            patient_id=dinesh.id,
            ordered_by=ortho.id if ortho else None,
            hospital_id=ortho.hospital_id if ortho else hospitals["Lucknow"].id,
            component_type=ComponentType.prbc,
            blood_group=BG(dinesh.blood_group),
            units_required=1,
            priority=RequestPriority.routine,
            indication="Elective total knee replacement — autologous unit on standby",
            status=BloodRequestStatus.reserved,
            created_by=tech_id,
        )
        db.add(dinesh_req)
        await db.flush()
        dinesh_unit.status = BloodUnitStatus.reserved
        db.add(
            BloodCrossmatch(
                request_id=dinesh_req.id, unit_id=dinesh_unit.id, patient_id=dinesh.id,
                method=CrossmatchMethod.immediate_spin, result=CrossmatchResult.pending,
                status=CrossmatchStatus.pending,
            )
        )

        # R5 — Myra Kapoor (B-, child): elective ENT surgery, small unit
        # reserved on standby.
        req_seq += 1
        myra_req = BloodRequest(
            request_code=f"REQ-{req_seq:06d}",
            patient_id=myra.id,
            ordered_by=pediatrics.id if pediatrics else None,
            hospital_id=pediatrics.hospital_id if pediatrics else hospitals["Kanpur"].id,
            component_type=ComponentType.prbc,
            blood_group=BG(myra.blood_group),
            units_required=1,
            priority=RequestPriority.routine,
            indication="Elective adenotonsillectomy — paediatric unit on standby",
            status=BloodRequestStatus.reserved,
            created_by=tech_id,
        )
        db.add(myra_req)
        await db.flush()
        myra_unit.status = BloodUnitStatus.reserved
        db.add(
            BloodCrossmatch(
                request_id=myra_req.id, unit_id=myra_unit.id, patient_id=myra.id,
                method=CrossmatchMethod.gel, result=CrossmatchResult.pending,
                status=CrossmatchStatus.pending,
            )
        )

        # R6 — Shivani Kapoor (B-): road-traffic-accident polytrauma,
        # transfused under emergency protocol; the first unit triggers a
        # mild febrile reaction, the second (O- universal) continues once
        # the patient is stable.
        req_seq += 1
        shivani_req = BloodRequest(
            request_code=f"REQ-{req_seq:06d}",
            patient_id=shivani.id,
            ordered_by=emergency2.id if emergency2 else None,
            hospital_id=emergency2.hospital_id if emergency2 else hospitals["Lucknow"].id,
            component_type=ComponentType.prbc,
            blood_group=BG(shivani.blood_group),
            units_required=2,
            priority=RequestPriority.emergency,
            indication="Road traffic accident — polytrauma with active blood loss",
            status=BloodRequestStatus.issued,
            created_by=tech_id,
        )
        db.add(shivani_req)
        await db.flush()

        shivani_unit1.status = BloodUnitStatus.issued
        db.add(
            BloodCrossmatch(
                request_id=shivani_req.id, unit_id=shivani_unit1.id, patient_id=shivani.id,
                method=CrossmatchMethod.immediate_spin, result=CrossmatchResult.compatible,
                status=CrossmatchStatus.reviewed, crossmatched_by=tech_id, reviewed_by=officer_id,
                crossmatched_at=NOW - timedelta(hours=3), reviewed_at=NOW - timedelta(hours=3),
            )
        )
        xfus_seq += 1
        shivani_xfus1 = BloodTransfusion(
            transfusion_code=f"TRF-{xfus_seq:06d}",
            request_id=shivani_req.id, unit_id=shivani_unit1.id, patient_id=shivani.id,
            status=TransfusionStatus.stopped,
            issued_by=tech_id, administered_by=tech_id,
            issued_at=NOW - timedelta(hours=2, minutes=45), started_at=NOW - timedelta(hours=2, minutes=30),
            charge_paise=_TRANSFUSION_CHARGE_PAISE,
            notes="Halted after 15 min — febrile reaction; see haemovigilance report.",
        )
        db.add(shivani_xfus1)
        await db.flush()
        reaction_count += 1
        db.add(
            TransfusionReaction(
                transfusion_id=shivani_xfus1.id, patient_id=shivani.id,
                reaction_type=ReactionType.febrile, severity=ReactionSeverity.mild,
                onset_at=NOW - timedelta(hours=2, minutes=28),
                symptoms="Temperature spike to 38.6°C with chills; no hypotension or rash.",
                action_taken="Transfusion stopped, antipyretic given, vitals stable — restarted with second unit.",
                reported_by=tech_id, reported_at=NOW - timedelta(hours=2, minutes=25),
            )
        )

        shivani_unit2.status = BloodUnitStatus.issued
        db.add(
            BloodCrossmatch(
                request_id=shivani_req.id, unit_id=shivani_unit2.id, patient_id=shivani.id,
                method=CrossmatchMethod.immediate_spin, result=CrossmatchResult.compatible,
                status=CrossmatchStatus.reviewed, crossmatched_by=tech_id, reviewed_by=officer_id,
                crossmatched_at=NOW - timedelta(hours=2, minutes=20), reviewed_at=NOW - timedelta(hours=2, minutes=15),
                remarks="O- issued under emergency protocol pending full crossmatch confirmation.",
            )
        )
        xfus_seq += 1
        db.add(
            BloodTransfusion(
                transfusion_code=f"TRF-{xfus_seq:06d}",
                request_id=shivani_req.id, unit_id=shivani_unit2.id, patient_id=shivani.id,
                status=TransfusionStatus.started,
                issued_by=tech_id, administered_by=tech_id,
                issued_at=NOW - timedelta(hours=1, minutes=30), started_at=NOW - timedelta(hours=1, minutes=20),
                charge_paise=_TRANSFUSION_CHARGE_PAISE,
            )
        )

        # R7 — Abhishek Singh (AB+, hyperlipidemia): pre-op FFP cover,
        # cancelled when the procedure was postponed.
        req_seq += 1
        db.add(
            BloodRequest(
                request_code=f"REQ-{req_seq:06d}",
                patient_id=abhishek.id,
                ordered_by=cardio2.id if cardio2 else None,
                hospital_id=cardio2.hospital_id if cardio2 else hospitals["Gorakhpur"].id,
                component_type=ComponentType.ffp,
                blood_group=BG(abhishek.blood_group),
                units_required=2,
                priority=RequestPriority.routine,
                indication="Pre-operative FFP cover for planned angioplasty",
                status=BloodRequestStatus.cancelled,
                notes="Procedure postponed by treating cardiologist — request withdrawn.",
                created_by=tech_id,
            )
        )

        await db.commit()
        print(
            f"✓ Seeded blood bank: {len(donors) + 3} donors, {don_seq} donations, "
            f"{unit_seq} units, 4 camps, {req_seq} requests, {xfus_seq} transfusions, "
            f"{reaction_count} reactions"
        )


if __name__ == "__main__":
    import asyncio

    asyncio.run(main())
