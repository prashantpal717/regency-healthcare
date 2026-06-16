"""Blood Bank demo seed (Phase 1).

Builds a realistic donor registry + inventory snapshot for the demo:

    - ~12 donors with a realistic ABO/Rh distribution; a few recently-donated
      (eligibility blocked) and one temporarily deferred.
    - Completed donations whose components are released to ``available`` stock,
      spread across blood groups so the dashboard stock grid is populated.
    - Two platelet units (5-day shelf life) → naturally "expiring soon".
    - One reactive donation → screening failed → units discarded (wastage demo).
    - Two fresh donations left in quarantine awaiting screening (worklist demo).

Direct ORM construction (not the committing service functions) so expiry dates
and lifecycle states can be set explicitly for the snapshot. Called from
``seed.py`` inside the main seed transaction.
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
    RequestPriority,
    ScreeningResult,
    ScreeningStatus,
)
from app.models.blood_bank import BloodGroup as BG
from app.models.hospital import Hospital
from app.models.patient import Gender, Patient
from app.services.blood_inventory_service import COMPONENT_SHELF_LIFE_DAYS

CONSENT_VERSION = "2026-05-v1"

# (name, blood group, gender, mobile, weight) — realistic ABO/Rh spread.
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
]


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def seed_blood_bank(db: AsyncSession, hospitals: dict[str, Hospital]) -> None:
    hosp_list = list(hospitals.values())
    if not hosp_list:
        print("✗ Skipped blood-bank seed (no hospitals)")
        return
    primary = hosp_list[0]
    now = _now()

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
    ) -> None:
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
        for comp in components:
            db.add(
                _make_unit(
                    donation, comp, donor.blood_group,
                    status=BloodUnitStatus.available, collected_at=collected,
                )
            )

    # Released stock across groups (PRBC + FFP each) — populates the grid.
    await _completed_donation(donors[0], [ComponentType.prbc, ComponentType.ffp], days_ago=10)
    await _completed_donation(donors[1], [ComponentType.prbc, ComponentType.ffp], days_ago=8)
    await _completed_donation(donors[2], [ComponentType.prbc], days_ago=6)
    await _completed_donation(donors[3], [ComponentType.prbc, ComponentType.ffp], days_ago=5)
    await _completed_donation(donors[4], [ComponentType.prbc], days_ago=4)
    await _completed_donation(donors[7], [ComponentType.prbc, ComponentType.ffp], days_ago=3)
    # Platelet donations (5-day shelf) → naturally "expiring soon".
    await _completed_donation(donors[5], [ComponentType.platelet], days_ago=1)
    await _completed_donation(donors[6], [ComponentType.platelet], days_ago=2)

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
    db.add_all([camp1, camp2])
    await db.flush()
    # Attribute the earliest completed donations to the finished camp.
    camp_donations = list(
        (await db.execute(select(BloodDonation).limit(3))).scalars().all()
    )
    for d in camp_donations:
        d.camp_id = camp1.id

    # ── Phase 2 — clinical requests (worklist + crossmatch queue demo) ────
    patients = list((await db.execute(select(Patient).limit(3))).scalars().all())
    req_seq = 0
    if patients:
        # 1) A pending emergency request (awaiting reservation).
        req_seq += 1
        db.add(
            BloodRequest(
                request_code=f"REQ-{req_seq:06d}",
                patient_id=patients[0].id,
                hospital_id=primary.id,
                component_type=ComponentType.prbc,
                blood_group=BG.o_pos,
                units_required=2,
                priority=RequestPriority.emergency,
                indication="Post-partum haemorrhage",
                status=BloodRequestStatus.pending,
            )
        )

        # 2) A reserved request with a pending crossmatch (crossmatch worklist).
        unit = (
            await db.execute(
                select(BloodUnit)
                .where(
                    BloodUnit.component_type == ComponentType.prbc,
                    BloodUnit.blood_group == BG.o_pos,
                    BloodUnit.status == BloodUnitStatus.available,
                )
                .limit(1)
            )
        ).scalar_one_or_none()
        if unit is not None:
            req_seq += 1
            reserved_req = BloodRequest(
                request_code=f"REQ-{req_seq:06d}",
                patient_id=patients[min(1, len(patients) - 1)].id,
                hospital_id=primary.id,
                component_type=ComponentType.prbc,
                blood_group=BG.o_pos,
                units_required=1,
                priority=RequestPriority.urgent,
                indication="Pre-operative anaemia",
                status=BloodRequestStatus.reserved,
            )
            db.add(reserved_req)
            await db.flush()
            unit.status = BloodUnitStatus.reserved
            db.add(
                BloodCrossmatch(
                    request_id=reserved_req.id,
                    unit_id=unit.id,
                    patient_id=reserved_req.patient_id,
                    method=CrossmatchMethod.immediate_spin,
                    result=CrossmatchResult.pending,
                    status=CrossmatchStatus.pending,
                )
            )

    await db.flush()
    print(
        f"✓ Seeded blood bank: {len(donors)} donors, {don_seq} donations, "
        f"{unit_seq} units, {req_seq} requests"
    )
