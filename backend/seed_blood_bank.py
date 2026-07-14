"""Blood Bank demo seed (Phases 1-3b).

Builds a realistic donor registry + inventory snapshot + clinical loop:

    - 20 donors with a realistic ABO/Rh distribution (incl. O-/B-/A-/AB-
      for wastage + rare-stock demos), one of whom (Priya Singh) is also a
      seeded patient banking her own blood ahead of elective surgery.
    - Completed donations whose components are released to ``available``
      stock, spread across blood groups and components so the dashboard
      stock grid is populated.
    - Two platelet units (5-day shelf life) → naturally "expiring soon";
      one aged PRBC unit already past shelf life → ``expired`` (wastage).
    - One reactive donation → screening failed → units discarded (wastage).
    - Two fresh donations awaiting result entry (``pending``) + one same-day
      camp donation with results entered but not yet officer-reviewed
      (``entered``) — the full screening-worklist state spread.
    - Four camps spanning every :class:`CampStatus` (planned/active/
      completed/cancelled).
    - A full Phase-2 clinical loop against the 5 real seeded patients,
      matched to their actual blood group + conditions: a pending emergency
      request, a fully-transfused routine request, a pre-op request with one
      compatible + one antibody-rejected crossmatch, an autologous request
      awaiting crossmatch, an emergency trauma request with a transfusion
      reaction, and a cancelled pre-op request.

Direct ORM construction (not the committing service functions) so expiry
dates and lifecycle states can be set explicitly for the snapshot. Called
from ``seed.py`` inside the main seed transaction.
"""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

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
from app.services.blood_inventory_service import COMPONENT_SHELF_LIFE_DAYS

CONSENT_VERSION = "2026-05-v1"

# (name, blood group, gender, mobile, weight) — realistic ABO/Rh spread.
# Indices 0-11 are the original Phase-1 cohort; 12-19 extend coverage to the
# Rh-negative groups plus one donor (12) linked to a seeded patient.
_DONORS = [
    ("Rajesh Kumar", BG.o_pos, Gender.male, "9000000101", 72),
    ("Asha Verma", BG.o_pos, Gender.female, "9000000102", 58),
    ("Imran Sheikh", BG.b_pos, Gender.male, "9000000103", 68),
    ("Sunita Devi", BG.a_pos, Gender.female, "9000000104", 55),
    ("Vikram Singh", BG.a_pos, Gender.male, "9000000105", 80),
    ("Pooja Sharma", BG.ab_pos, Gender.female, "9000000106", 60),
    ("Mohan Lal", BG.b_neg, Gender.male, "9000000107", 70),
    ("Fatima Khan", BG.o_neg, Gender.female, "9000000108", 54),
    ("Arjun Yadav", BG.o_pos, Gender.male, "9000000109", 75),
    ("Neha Gupta", BG.a_neg, Gender.female, "9000000110", 52),
    ("Sanjay Mishra", BG.b_pos, Gender.male, "9000000111", 78),
    ("Kavita Rao", BG.ab_neg, Gender.female, "9000000112", 56),
    ("Priya Singh", BG.ab_pos, Gender.female, "9000000113", 63),  # autologous — linked to patient
    ("Deepak Chauhan", BG.o_neg, Gender.male, "9000000114", 74),
    ("Ritu Malhotra", BG.o_neg, Gender.female, "9000000115", 58),
    ("Anil Yadav", BG.b_neg, Gender.male, "9000000116", 70),
    ("Meena Tiwari", BG.b_neg, Gender.female, "9000000117", 54),
    ("Suresh Pandey", BG.a_neg, Gender.male, "9000000118", 66),
    ("Nisha Agarwal", BG.ab_neg, Gender.female, "9000000119", 52),
    ("Ravi Prakash", BG.o_pos, Gender.male, "9000000120", 80),
]

# Transfusion processing charge (E1 money invariant — integer paise).
_TRANSFUSION_CHARGE_PAISE = 150_000  # ₹1,500 per unit


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def seed_blood_bank(
    db: AsyncSession,
    hospitals: dict[str, Hospital],
    patients: list[Patient],
    doctors: list[Doctor],
) -> None:
    hosp_list = list(hospitals.values())
    if not hosp_list:
        print("✗ Skipped blood-bank seed (no hospitals)")
        return
    primary = hosp_list[0]
    now = _now()
    patients_by_name = {p.full_name: p for p in patients}

    donors: list[BloodDonor] = []
    for i, (name, group, gender, mobile, weight) in enumerate(_DONORS):
        hosp = hosp_list[i % len(hosp_list)]
        donor = BloodDonor(
            donor_code=f"DNR-{i + 1:06d}",
            full_name=name,
            blood_group=group,
            gender=gender,
            mobile=mobile,
            weight_kg=weight,
            city=hosp.city,
            occupation="Volunteer",
            registered_hospital_id=hosp.id,
            status=DonorStatus.active,
            total_donations=i % 4,
            consent_data_processing=True,
            consent_data_processing_at=now,
            consent_policy_version=CONSENT_VERSION,
        )
        donors.append(donor)
        db.add(donor)

    # Two donors recently donated → eligibility blocked (next-eligible demo).
    donors[8].last_donation_date = date.today() - timedelta(days=20)
    donors[10].last_donation_date = date.today() - timedelta(days=40)
    # One temporary deferral (NABH deferral register demo).
    donors[11].status = DonorStatus.deferred
    donors[11].deferral_type = DeferralType.temporary
    donors[11].deferral_reason = "Low haemoglobin at last screening"
    donors[11].deferred_until = date.today() + timedelta(days=60)

    # Donor 12 is also patient Priya Singh — an autologous donor banking her
    # own blood ahead of a scheduled procedure (see the Phase-2 loop below).
    priya_patient = patients_by_name.get("Priya Singh")
    if priya_patient is not None:
        donors[12].patient_id = priya_patient.id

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
        donor: BloodDonor, components: list[ComponentType], *, days_ago: int
    ) -> list[BloodUnit]:
        """A released donation: screening passed, components in available stock."""
        nonlocal don_seq
        don_seq += 1
        collected = now - timedelta(days=days_ago)
        donation = BloodDonation(
            donation_code=f"DON-{don_seq:06d}",
            donor_id=donor.id,
            hospital_id=donor.registered_hospital_id or primary.id,
            donation_type=DonationType.voluntary,
            donation_date=collected,
            blood_group=donor.blood_group,
            volume_ml=450,
            hemoglobin=13.5,
            bp_systolic=120,
            bp_diastolic=80,
            pulse=74,
            weight_kg=donor.weight_kg,
            status=DonationStatus.completed,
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
                tested_at=collected + timedelta(hours=4),
                reviewed_at=collected + timedelta(hours=6),
            )
        )
        units = [
            _make_unit(
                donation, comp, donor.blood_group,
                status=BloodUnitStatus.available, collected_at=collected,
            )
            for comp in components
        ]
        db.add_all(units)
        return units

    # Released stock across groups (PRBC + FFP each) — populates the grid.
    rajesh_units = await _completed_donation(donors[0], [ComponentType.prbc, ComponentType.ffp], days_ago=10)
    asha_units = await _completed_donation(donors[1], [ComponentType.prbc, ComponentType.ffp], days_ago=8)
    await _completed_donation(donors[2], [ComponentType.prbc], days_ago=6)
    await _completed_donation(donors[3], [ComponentType.prbc, ComponentType.ffp], days_ago=5)
    vikram_units = await _completed_donation(donors[4], [ComponentType.prbc], days_ago=4)
    await _completed_donation(donors[7], [ComponentType.prbc, ComponentType.ffp], days_ago=3)
    # Platelet donations (5-day shelf) → naturally "expiring soon".
    await _completed_donation(donors[5], [ComponentType.platelet], days_ago=1)
    await _completed_donation(donors[6], [ComponentType.platelet], days_ago=2)

    # Rh-negative + rare-group stock — needed for the O-negative "universal
    # donor" trauma scenario and the B-negative exact-match request below.
    deepak_units = await _completed_donation(donors[13], [ComponentType.prbc, ComponentType.ffp], days_ago=6)
    await _completed_donation(donors[14], [ComponentType.prbc], days_ago=4)
    anil_units = await _completed_donation(donors[15], [ComponentType.prbc], days_ago=5)
    await _completed_donation(donors[17], [ComponentType.prbc], days_ago=9)
    await _completed_donation(donors[18], [ComponentType.prbc], days_ago=3)

    # Autologous donation — Priya Singh (donor 12, linked to her own patient
    # profile above) banks a unit ahead of her scheduled procedure.
    priya_unit: BloodUnit | None = None
    if priya_patient is not None:
        don_seq += 1
        priya_collected = now - timedelta(days=2)
        priya_donation = BloodDonation(
            donation_code=f"DON-{don_seq:06d}",
            donor_id=donors[12].id,
            hospital_id=donors[12].registered_hospital_id or primary.id,
            donation_type=DonationType.autologous,
            donation_date=priya_collected,
            blood_group=donors[12].blood_group,
            volume_ml=450,
            hemoglobin=12.6,
            bp_systolic=110,
            bp_diastolic=72,
            pulse=76,
            weight_kg=donors[12].weight_kg,
            status=DonationStatus.completed,
        )
        db.add(priya_donation)
        await db.flush()
        db.add(
            DonationScreening(
                donation_id=priya_donation.id,
                abo_group=donors[12].blood_group,
                hiv=ScreeningResult.non_reactive,
                hbsag=ScreeningResult.non_reactive,
                hcv=ScreeningResult.non_reactive,
                syphilis=ScreeningResult.non_reactive,
                malaria=ScreeningResult.non_reactive,
                status=ScreeningStatus.passed,
                tested_at=priya_collected + timedelta(hours=3),
                reviewed_at=priya_collected + timedelta(hours=5),
            )
        )
        priya_unit = _make_unit(
            priya_donation, ComponentType.prbc, donors[12].blood_group,
            status=BloodUnitStatus.available, collected_at=priya_collected,
        )
        db.add(priya_unit)

    # A rare B- unit that aged past PRBC shelf life without being used —
    # expiry / wastage demo for a low-turnover group.
    don_seq += 1
    meena_collected = now - timedelta(days=50)
    meena_donation = BloodDonation(
        donation_code=f"DON-{don_seq:06d}",
        donor_id=donors[16].id,
        hospital_id=donors[16].registered_hospital_id or primary.id,
        donation_type=DonationType.voluntary,
        donation_date=meena_collected,
        blood_group=donors[16].blood_group,
        volume_ml=450,
        hemoglobin=13.2,
        weight_kg=donors[16].weight_kg,
        status=DonationStatus.completed,
    )
    db.add(meena_donation)
    await db.flush()
    db.add(
        DonationScreening(
            donation_id=meena_donation.id,
            abo_group=donors[16].blood_group,
            hiv=ScreeningResult.non_reactive,
            hbsag=ScreeningResult.non_reactive,
            hcv=ScreeningResult.non_reactive,
            syphilis=ScreeningResult.non_reactive,
            malaria=ScreeningResult.non_reactive,
            status=ScreeningStatus.passed,
            tested_at=meena_collected + timedelta(hours=4),
            reviewed_at=meena_collected + timedelta(hours=6),
        )
    )
    db.add(
        _make_unit(
            meena_donation, ComponentType.prbc, donors[16].blood_group,
            status=BloodUnitStatus.expired, collected_at=meena_collected,
        )
    )

    # Reactive donation → screening failed → units discarded (wastage demo).
    don_seq += 1
    reactive_collected = now - timedelta(days=7)
    reactive = BloodDonation(
        donation_code=f"DON-{don_seq:06d}",
        donor_id=donors[9].id,
        hospital_id=donors[9].registered_hospital_id or primary.id,
        donation_type=DonationType.voluntary,
        donation_date=reactive_collected,
        blood_group=donors[9].blood_group,
        volume_ml=450,
        status=DonationStatus.discarded,
    )
    db.add(reactive)
    await db.flush()
    db.add(
        DonationScreening(
            donation_id=reactive.id,
            abo_group=donors[9].blood_group,
            hiv=ScreeningResult.non_reactive,
            hbsag=ScreeningResult.reactive,
            hcv=ScreeningResult.non_reactive,
            syphilis=ScreeningResult.non_reactive,
            malaria=ScreeningResult.non_reactive,
            status=ScreeningStatus.failed,
            tested_at=reactive_collected + timedelta(hours=4),
            reviewed_at=reactive_collected + timedelta(hours=5),
            remarks="HBsAg reactive — unit discarded",
        )
    )
    db.add(
        _make_unit(
            reactive, ComponentType.prbc, donors[9].blood_group,
            status=BloodUnitStatus.discarded, collected_at=reactive_collected,
            discard_reason="HBsAg reactive",
        )
    )

    # Fresh donations awaiting screening (quarantine + pending worklist demo).
    for donor in (donors[0], donors[3]):
        don_seq += 1
        collected = now - timedelta(hours=3)
        donation = BloodDonation(
            donation_code=f"DON-{don_seq:06d}",
            donor_id=donor.id,
            hospital_id=donor.registered_hospital_id or primary.id,
            donation_type=DonationType.voluntary,
            donation_date=collected,
            blood_group=donor.blood_group,
            volume_ml=450,
            hemoglobin=13.0,
            status=DonationStatus.separated,
        )
        db.add(donation)
        await db.flush()
        db.add(
            DonationScreening(donation_id=donation.id, abo_group=donor.blood_group,
                              status=ScreeningStatus.pending)
        )
        db.add(
            _make_unit(
                donation, ComponentType.prbc, donor.blood_group,
                status=BloodUnitStatus.quarantine, collected_at=collected,
            )
        )

    # Same-day camp collection — technician has entered TTI results but the
    # officer hasn't reviewed yet (screening-review worklist demo, distinct
    # from the two "no result yet" donations above).
    don_seq += 1
    ravi_collected = now - timedelta(hours=5)
    ravi_donation = BloodDonation(
        donation_code=f"DON-{don_seq:06d}",
        donor_id=donors[19].id,
        hospital_id=donors[19].registered_hospital_id or primary.id,
        donation_type=DonationType.voluntary,
        donation_date=ravi_collected,
        blood_group=donors[19].blood_group,
        volume_ml=450,
        hemoglobin=14.1,
        bp_systolic=124,
        bp_diastolic=78,
        pulse=72,
        weight_kg=donors[19].weight_kg,
        status=DonationStatus.separated,
    )
    db.add(ravi_donation)
    await db.flush()
    db.add(
        DonationScreening(
            donation_id=ravi_donation.id,
            abo_group=donors[19].blood_group,
            hiv=ScreeningResult.non_reactive,
            hbsag=ScreeningResult.non_reactive,
            hcv=ScreeningResult.non_reactive,
            syphilis=ScreeningResult.non_reactive,
            malaria=ScreeningResult.non_reactive,
            status=ScreeningStatus.entered,
            tested_at=ravi_collected + timedelta(hours=3),
        )
    )
    for comp in (ComponentType.prbc, ComponentType.ffp):
        db.add(
            _make_unit(
                ravi_donation, comp, donors[19].blood_group,
                status=BloodUnitStatus.quarantine, collected_at=ravi_collected,
            )
        )

    await db.flush()

    # ── Phase 3b — donation camps (attribute a few donations) ─────────────
    camp1 = BloodCamp(
        camp_code="CAMP-000001",
        name="Regency Voluntary Blood Drive",
        hospital_id=primary.id,
        location=f"{primary.city} City Hall",
        organizer="Rotary Club",
        scheduled_date=date.today() - timedelta(days=9),
        target_units=50,
        status=CampStatus.completed,
    )
    camp2 = BloodCamp(
        camp_code="CAMP-000002",
        name="Campus Donation Camp",
        hospital_id=primary.id,
        location="Engineering College",
        organizer="NSS Unit",
        scheduled_date=date.today() + timedelta(days=14),
        target_units=40,
        status=CampStatus.planned,
    )
    camp3 = BloodCamp(
        camp_code="CAMP-000003",
        name="Riverside Community Blood Camp",
        hospital_id=primary.id,
        location=f"{primary.city} Riverside Community Hall",
        organizer="Lions Club",
        scheduled_date=date.today(),
        target_units=45,
        status=CampStatus.active,
    )
    camp4 = BloodCamp(
        camp_code="CAMP-000004",
        name="Sector 12 Corporate Blood Drive",
        hospital_id=primary.id,
        location="Sector 12 IT Park",
        organizer="Regency CSR Cell",
        scheduled_date=date.today() - timedelta(days=25),
        target_units=60,
        status=CampStatus.cancelled,
        notes="Venue withdrawn two days before the drive; rescheduled for next quarter.",
    )
    db.add_all([camp1, camp2, camp3, camp4])
    await db.flush()
    # Attribute the earliest completed donations to the finished camp.
    camp_donations = list(
        (await db.execute(select(BloodDonation).limit(3))).scalars().all()
    )
    for d in camp_donations:
        d.camp_id = camp1.id
    # Today's active-camp collection.
    ravi_donation.camp_id = camp3.id

    # ══════════════════════════════════════════════════════════════════════
    # Phase 2 — clinical requests, matched to the 5 real seeded patients'
    # actual blood groups + conditions (worklist + crossmatch + transfusion
    # + haemovigilance demo, spanning every BloodRequestStatus).
    # ══════════════════════════════════════════════════════════════════════
    ramesh = patients_by_name.get("Ramesh Verma")
    sunita = patients_by_name.get("Sunita Gupta")
    mohan = patients_by_name.get("Mohan Lal Sharma")
    priya = priya_patient
    kavya = patients_by_name.get("Kavya Agarwal")

    def _doctor(i: int) -> Doctor | None:
        return doctors[i % len(doctors)] if doctors else None

    req_seq = 0
    xfus_seq = 0
    reaction_count = 0

    if ramesh and sunita and mohan and priya and kavya:
        mohan_unit1 = next(u for u in rajesh_units if u.component_type == ComponentType.prbc)
        mohan_unit2 = next(u for u in asha_units if u.component_type == ComponentType.prbc)
        sunita_unit = next(u for u in vikram_units if u.component_type == ComponentType.prbc)
        kavya_unit1 = next(u for u in anil_units if u.component_type == ComponentType.prbc)
        kavya_unit2 = next(u for u in deepak_units if u.component_type == ComponentType.prbc)

        # R1 — Ramesh Verma (B+): pending emergency request, not yet reserved.
        req_seq += 1
        doc0 = _doctor(0)
        db.add(
            BloodRequest(
                request_code=f"REQ-{req_seq:06d}",
                patient_id=ramesh.id,
                ordered_by=doc0.id if doc0 else None,
                hospital_id=primary.id,
                component_type=ComponentType.prbc,
                blood_group=BG.b_pos,
                units_required=2,
                priority=RequestPriority.emergency,
                indication="Upper GI bleed — active haematemesis, Hb dropping",
                status=BloodRequestStatus.pending,
            )
        )

        # R2 — Sunita Gupta (A+, chronic anaemia): fully worked up and transfused.
        req_seq += 1
        doc1 = _doctor(1)
        sunita_req = BloodRequest(
            request_code=f"REQ-{req_seq:06d}",
            patient_id=sunita.id,
            ordered_by=doc1.id if doc1 else None,
            hospital_id=primary.id,
            component_type=ComponentType.prbc,
            blood_group=BG.a_pos,
            units_required=1,
            priority=RequestPriority.routine,
            indication="Symptomatic chronic anaemia — Hb 7.8 g/dL",
            status=BloodRequestStatus.fulfilled,
        )
        db.add(sunita_req)
        await db.flush()
        sunita_unit.status = BloodUnitStatus.transfused
        db.add(
            BloodCrossmatch(
                request_id=sunita_req.id,
                unit_id=sunita_unit.id,
                patient_id=sunita.id,
                method=CrossmatchMethod.gel,
                result=CrossmatchResult.compatible,
                status=CrossmatchStatus.reviewed,
                crossmatched_at=now - timedelta(hours=6),
                reviewed_at=now - timedelta(hours=5),
            )
        )
        xfus_seq += 1
        db.add(
            BloodTransfusion(
                transfusion_code=f"TRF-{xfus_seq:06d}",
                request_id=sunita_req.id,
                unit_id=sunita_unit.id,
                patient_id=sunita.id,
                status=TransfusionStatus.completed,
                issued_at=now - timedelta(hours=4),
                started_at=now - timedelta(hours=3, minutes=50),
                completed_at=now - timedelta(hours=2),
                charge_paise=_TRANSFUSION_CHARGE_PAISE,
            )
        )

        # R3 — Mohan Lal Sharma (O+, pre-op CABG): one unit crossmatch-ready,
        # one released back after an unexpected-antibody rejection.
        req_seq += 1
        doc2 = _doctor(2)
        mohan_req = BloodRequest(
            request_code=f"REQ-{req_seq:06d}",
            patient_id=mohan.id,
            ordered_by=doc2.id if doc2 else None,
            hospital_id=primary.id,
            component_type=ComponentType.prbc,
            blood_group=BG.o_pos,
            units_required=2,
            priority=RequestPriority.urgent,
            indication="Pre-operative work-up — elective CABG",
            status=BloodRequestStatus.crossmatched,
        )
        db.add(mohan_req)
        await db.flush()
        mohan_unit1.status = BloodUnitStatus.crossmatched
        db.add(
            BloodCrossmatch(
                request_id=mohan_req.id,
                unit_id=mohan_unit1.id,
                patient_id=mohan.id,
                method=CrossmatchMethod.coombs,
                result=CrossmatchResult.compatible,
                status=CrossmatchStatus.reviewed,
                crossmatched_at=now - timedelta(hours=20),
                reviewed_at=now - timedelta(hours=19),
            )
        )
        db.add(
            BloodCrossmatch(
                request_id=mohan_req.id,
                unit_id=mohan_unit2.id,
                patient_id=mohan.id,
                method=CrossmatchMethod.coombs,
                result=CrossmatchResult.incompatible,
                status=CrossmatchStatus.rejected,
                crossmatched_at=now - timedelta(hours=20),
                reviewed_at=now - timedelta(hours=19),
                remarks="Unexpected antibody on AHG phase — unit released, replacement being sourced",
            )
        )

        # R4 — Priya Singh (AB+): her own autologous unit reserved for her
        # scheduled procedure; crossmatch not yet entered.
        req_seq += 1
        doc3 = _doctor(3)
        priya_req = BloodRequest(
            request_code=f"REQ-{req_seq:06d}",
            patient_id=priya.id,
            ordered_by=doc3.id if doc3 else None,
            hospital_id=primary.id,
            component_type=ComponentType.prbc,
            blood_group=BG.ab_pos,
            units_required=1,
            priority=RequestPriority.routine,
            indication="Elective laparoscopic myomectomy — autologous unit on standby",
            status=BloodRequestStatus.reserved,
        )
        db.add(priya_req)
        await db.flush()
        if priya_unit is not None:
            priya_unit.status = BloodUnitStatus.reserved
            db.add(
                BloodCrossmatch(
                    request_id=priya_req.id,
                    unit_id=priya_unit.id,
                    patient_id=priya.id,
                    method=CrossmatchMethod.immediate_spin,
                    result=CrossmatchResult.pending,
                    status=CrossmatchStatus.pending,
                )
            )

        # R5 — Kavya Agarwal (B-, RTA polytrauma): transfused under emergency
        # protocol; the first unit triggers a mild febrile reaction, the
        # second (O- universal) continues once the patient is stable.
        req_seq += 1
        doc4 = _doctor(4)
        kavya_req = BloodRequest(
            request_code=f"REQ-{req_seq:06d}",
            patient_id=kavya.id,
            ordered_by=doc4.id if doc4 else None,
            hospital_id=primary.id,
            component_type=ComponentType.prbc,
            blood_group=BG.b_neg,
            units_required=2,
            priority=RequestPriority.emergency,
            indication="Road traffic accident — polytrauma with active blood loss",
            status=BloodRequestStatus.issued,
        )
        db.add(kavya_req)
        await db.flush()

        kavya_unit1.status = BloodUnitStatus.issued
        db.add(
            BloodCrossmatch(
                request_id=kavya_req.id,
                unit_id=kavya_unit1.id,
                patient_id=kavya.id,
                method=CrossmatchMethod.immediate_spin,
                result=CrossmatchResult.compatible,
                status=CrossmatchStatus.reviewed,
                crossmatched_at=now - timedelta(hours=3),
                reviewed_at=now - timedelta(hours=3),
            )
        )
        xfus_seq += 1
        kavya_xfus1 = BloodTransfusion(
            transfusion_code=f"TRF-{xfus_seq:06d}",
            request_id=kavya_req.id,
            unit_id=kavya_unit1.id,
            patient_id=kavya.id,
            status=TransfusionStatus.stopped,
            issued_at=now - timedelta(hours=2, minutes=45),
            started_at=now - timedelta(hours=2, minutes=30),
            charge_paise=_TRANSFUSION_CHARGE_PAISE,
            notes="Halted after 15 min — febrile reaction; see haemovigilance report.",
        )
        db.add(kavya_xfus1)
        await db.flush()
        reaction_count += 1
        db.add(
            TransfusionReaction(
                transfusion_id=kavya_xfus1.id,
                patient_id=kavya.id,
                reaction_type=ReactionType.febrile,
                severity=ReactionSeverity.mild,
                onset_at=now - timedelta(hours=2, minutes=28),
                symptoms="Temperature spike to 38.6°C with chills; no hypotension or rash.",
                action_taken="Transfusion stopped, antipyretic given, vitals stable — restarted with second unit.",
                reported_at=now - timedelta(hours=2, minutes=25),
            )
        )

        kavya_unit2.status = BloodUnitStatus.issued
        db.add(
            BloodCrossmatch(
                request_id=kavya_req.id,
                unit_id=kavya_unit2.id,
                patient_id=kavya.id,
                method=CrossmatchMethod.immediate_spin,
                result=CrossmatchResult.compatible,
                status=CrossmatchStatus.reviewed,
                crossmatched_at=now - timedelta(hours=2, minutes=20),
                reviewed_at=now - timedelta(hours=2, minutes=15),
                remarks="O- issued under emergency protocol pending full crossmatch confirmation.",
            )
        )
        xfus_seq += 1
        db.add(
            BloodTransfusion(
                transfusion_code=f"TRF-{xfus_seq:06d}",
                request_id=kavya_req.id,
                unit_id=kavya_unit2.id,
                patient_id=kavya.id,
                status=TransfusionStatus.started,
                issued_at=now - timedelta(hours=1, minutes=30),
                started_at=now - timedelta(hours=1, minutes=20),
                charge_paise=_TRANSFUSION_CHARGE_PAISE,
            )
        )

        # R6 — Ramesh Verma (B+): pre-op FFP cover, cancelled when the
        # procedure was postponed (raised-then-cancelled worklist demo).
        req_seq += 1
        db.add(
            BloodRequest(
                request_code=f"REQ-{req_seq:06d}",
                patient_id=ramesh.id,
                ordered_by=doc0.id if doc0 else None,
                hospital_id=primary.id,
                component_type=ComponentType.ffp,
                blood_group=BG.b_pos,
                units_required=2,
                priority=RequestPriority.routine,
                indication="Pre-operative FFP cover for planned angioplasty",
                status=BloodRequestStatus.cancelled,
                notes="Procedure postponed by treating cardiologist — request withdrawn.",
            )
        )
    else:
        print("✗ Skipped blood-bank clinical requests (expected 5 seeded patients not found)")

    await db.flush()
    print(
        f"✓ Seeded blood bank: {len(donors)} donors, {don_seq} donations, "
        f"{unit_seq} units, 4 camps, {req_seq} requests, {xfus_seq} transfusions, "
        f"{reaction_count} reactions"
    )
