"""Blood Bank domain models — donors, donations, screening, and unit inventory.

The blood bank is a self-contained subsystem (it does not route typing /
TTI screening through the Lab portal). Its core flow, end-to-end:

    register donor  → :class:`BloodDonor`
    record donation → :class:`BloodDonation`     (whole-blood collection + vitals)
    separate units  → :class:`BloodUnit`         (one bag → 1..N components)
    screen donation → :class:`DonationScreening` (confirmatory ABO + TTI panel)
    officer review  → HITL accept/reject gate
        accept → every quarantined unit flips to ``available`` (in stock)
        reject → every unit + the donation is ``discarded``

Why donors are a separate entity (not a Patient subtype):
    Most voluntary donors are healthy members of the public who never become
    hospital patients. A donor *may* optionally link to a ``patients.id`` (for
    replacement / autologous donors who are also under care), but the donor
    identity has its own lifecycle, eligibility clock, and consent record.

Regulatory alignment (India):
    Fields mirror the eRaktKosh national MIS donor/unit record and the NABH
    Blood Bank standards — the five mandatory TTI markers (HIV, HBsAg, HCV,
    syphilis, malaria) live on :class:`DonationScreening`; component shelf life
    is enforced in the service layer (``blood_inventory_service``).

Portable types only (``sa.Uuid``, ``sa.String``, ``sa.Integer``, ``sa.Numeric``,
``sa.Date``, ``sa.DateTime``, ``sa.Text``) so the same models run on SQLite
(dev/tests) and Postgres (prod). Enums are stored as VARCHAR
(``native_enum=False``) so new members need no migration.
"""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    Boolean,
    Date,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin
from app.models.patient import Gender  # reused — donor gender shares the patient enum


class BloodGroup(str, enum.Enum):
    """ABO + Rh(D) blood group. Values are the human-readable codes used on
    labels and in eRaktKosh (e.g. ``A+``), stored as VARCHAR."""

    a_pos = "A+"
    a_neg = "A-"
    b_pos = "B+"
    b_neg = "B-"
    ab_pos = "AB+"
    ab_neg = "AB-"
    o_pos = "O+"
    o_neg = "O-"


class DonationType(str, enum.Enum):
    """How/why the donation was given — drives reporting + eligibility rules.

    - ``voluntary``   — altruistic donor, the gold standard for blood safety.
    - ``replacement`` — given by family/friends to replace a patient's used units.
    - ``directed``    — donated for a specific named recipient.
    - ``autologous``  — patient banks their own blood ahead of elective surgery.
    """

    voluntary = "voluntary"
    replacement = "replacement"
    directed = "directed"
    autologous = "autologous"


class DonorStatus(str, enum.Enum):
    """Donor eligibility state for the registry worklist."""

    active = "active"            # eligible to be called for donation
    deferred = "deferred"        # temporarily or permanently held back
    blacklisted = "blacklisted"  # permanently barred (e.g. reactive TTI history)


class DeferralType(str, enum.Enum):
    """Nature of a donor deferral (NABH donor-deferral register)."""

    none = "none"
    temporary = "temporary"      # paired with ``deferred_until``
    permanent = "permanent"


class DonationStatus(str, enum.Enum):
    """Lifecycle of one collection event (the bag)."""

    collected = "collected"   # whole blood drawn into the bag
    separated = "separated"   # components prepared → BloodUnit rows (quarantine)
    completed = "completed"   # screening passed + units released to inventory
    discarded = "discarded"   # screening reactive / rejected → all units discarded


class ComponentType(str, enum.Enum):
    """Blood component a unit holds. Shelf life is component-specific and is
    applied in ``blood_inventory_service.COMPONENT_SHELF_LIFE_DAYS``."""

    whole_blood = "whole_blood"
    prbc = "prbc"                      # packed red blood cells
    ffp = "ffp"                        # fresh frozen plasma
    platelet = "platelet"             # platelet concentrate
    cryoprecipitate = "cryoprecipitate"
    prp = "prp"                        # platelet-rich plasma


class BloodUnitStatus(str, enum.Enum):
    """Inventory state machine for a single unit.

    quarantine → available → reserved → crossmatched → issued → transfused
    with discarded / expired as terminal off-ramps. Phase 1 drives
    quarantine → available (screening release) and the discarded/expired
    transitions; reserved..transfused are the Phase 2 clinical loop.
    """

    quarantine = "quarantine"      # created, screening pending — not issuable
    available = "available"        # screened non-reactive, in stock
    reserved = "reserved"          # earmarked for a request (Phase 2)
    crossmatched = "crossmatched"  # compatibility confirmed for a recipient (Phase 2)
    issued = "issued"              # handed out for transfusion (Phase 2)
    transfused = "transfused"      # administered to the recipient (Phase 2)
    discarded = "discarded"        # reactive screening / damage / wastage
    expired = "expired"            # passed its component shelf life


class ScreeningResult(str, enum.Enum):
    """Result of one transfusion-transmissible-infection (TTI) marker."""

    pending = "pending"
    non_reactive = "non_reactive"  # negative — safe
    reactive = "reactive"          # positive — unit must be discarded


class ScreeningStatus(str, enum.Enum):
    """Roll-up status of a donation's screening + the HITL release gate."""

    pending = "pending"   # awaiting result entry
    entered = "entered"   # results captured, awaiting officer review (HITL)
    passed = "passed"     # officer released — all markers non-reactive
    failed = "failed"     # any marker reactive or officer rejected


class BloodDonor(Base, TimestampMixin):
    """A registered blood donor — the registry's source of truth.

    A donor may optionally link to a :class:`~app.models.patient.Patient`
    (``patient_id``) for replacement / autologous donors who are also under
    care, but is otherwise a standalone identity with its own eligibility
    clock (``last_donation_date`` + the 90-day male / 120-day female interval
    enforced in the service) and DPDP consent record.
    """

    __tablename__ = "blood_donors"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    # Human-readable donor identifier (e.g. ``DNR-000001``) for cards + search.
    donor_code: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    # Optional link to a patient profile (replacement / autologous donors).
    patient_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("patients.id"),
        nullable=True,
        index=True,
    )
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    date_of_birth: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    gender: Mapped[Optional[Gender]] = mapped_column(
        SAEnum(Gender, name="gendertype", native_enum=False), nullable=True
    )
    blood_group: Mapped[Optional[BloodGroup]] = mapped_column(
        SAEnum(BloodGroup, name="bloodgroup", native_enum=False),
        nullable=True,
        index=True,
    )
    mobile: Mapped[Optional[str]] = mapped_column(String(15), nullable=True, index=True)
    email: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    address_line1: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    city: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    district: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    state: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    pincode: Mapped[Optional[str]] = mapped_column(String(10), nullable=True)
    occupation: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    # Eligibility tracking. ``weight_kg`` gates the 45 kg minimum; the
    # ``last_donation_date`` drives the inter-donation interval check.
    weight_kg: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2), nullable=True)
    last_donation_date: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    total_donations: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    status: Mapped[DonorStatus] = mapped_column(
        SAEnum(DonorStatus, name="donorstatus", native_enum=False),
        nullable=False,
        default=DonorStatus.active,
        index=True,
    )
    deferral_type: Mapped[DeferralType] = mapped_column(
        SAEnum(DeferralType, name="deferraltype", native_enum=False),
        nullable=False,
        default=DeferralType.none,
    )
    deferral_reason: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)
    # Temporary-deferral end date; donor auto-eligible again on/after this date.
    deferred_until: Mapped[Optional[date]] = mapped_column(Date, nullable=True)
    registered_hospital_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("hospitals.id"),
        nullable=True,
        index=True,
    )
    # ── DPDP Act 2023 consent (donor personal-data processing) ────────────
    # Paired timestamp + policy version so consent is auditable (DPDP §6).
    consent_data_processing: Mapped[bool] = mapped_column(
        Boolean, default=False, nullable=False
    )
    consent_data_processing_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    consent_policy_version: Mapped[Optional[str]] = mapped_column(
        String(20), nullable=True
    )
    registered_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )

    donations: Mapped[list[BloodDonation]] = relationship(
        "BloodDonation", back_populates="donor", lazy="noload"
    )


class BloodDonation(Base, TimestampMixin):
    """One whole-blood collection event (the bag) from a donor.

    Carries the pre-donation vitals snapshot required by the NABH donor record
    (haemoglobin, BP, pulse, weight). A donation owns a 1:1
    :class:`DonationScreening` and 1..N :class:`BloodUnit` components.
    """

    __tablename__ = "blood_donations"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    donation_code: Mapped[str] = mapped_column(String(20), unique=True, index=True)
    donor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("blood_donors.id"),
        nullable=False,
        index=True,
    )
    hospital_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("hospitals.id"),
        nullable=True,
        index=True,
    )
    donation_type: Mapped[DonationType] = mapped_column(
        SAEnum(DonationType, name="donationtype", native_enum=False),
        nullable=False,
        default=DonationType.voluntary,
    )
    donation_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    # Physical collection-bag identifier (links to the lab's TTI sample).
    bag_number: Mapped[Optional[str]] = mapped_column(String(40), nullable=True)
    # Donor's group snapshot at collection (confirmatory typing lives on screening).
    blood_group: Mapped[Optional[BloodGroup]] = mapped_column(
        SAEnum(BloodGroup, name="bloodgroup", native_enum=False),
        nullable=True,
        index=True,
    )
    volume_ml: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    # ── Pre-donation eligibility vitals (NABH donor examination record) ───
    hemoglobin: Mapped[Optional[Decimal]] = mapped_column(Numeric(4, 1), nullable=True)
    bp_systolic: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    bp_diastolic: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    pulse: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    weight_kg: Mapped[Optional[Decimal]] = mapped_column(Numeric(5, 2), nullable=True)
    temperature_c: Mapped[Optional[Decimal]] = mapped_column(Numeric(4, 1), nullable=True)
    status: Mapped[DonationStatus] = mapped_column(
        SAEnum(DonationStatus, name="donationstatus", native_enum=False),
        nullable=False,
        default=DonationStatus.collected,
        index=True,
    )
    # Free-text camp / blood-drive label (a structured camp entity is Phase 3).
    camp_name: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    collected_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    donor: Mapped[BloodDonor] = relationship(
        "BloodDonor", back_populates="donations", lazy="noload"
    )
    screening: Mapped[Optional[DonationScreening]] = relationship(
        "DonationScreening", back_populates="donation", uselist=False, lazy="noload"
    )
    units: Mapped[list[BloodUnit]] = relationship(
        "BloodUnit", back_populates="donation", lazy="noload"
    )


class DonationScreening(Base, TimestampMixin):
    """Confirmatory typing + the five mandatory TTI markers for a donation.

    Self-contained (not routed through the Lab portal). The ``status`` is the
    HITL release gate: results are entered (``entered``) then a blood-bank
    officer reviews and either releases the units (``passed``) or discards them
    (``failed``). Any ``reactive`` marker forces failure.
    """

    __tablename__ = "blood_donation_screenings"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    donation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("blood_donations.id"),
        nullable=False,
        unique=True,
        index=True,
    )
    # Confirmatory ABO/Rh typing performed in-house by the blood bank.
    abo_group: Mapped[Optional[BloodGroup]] = mapped_column(
        SAEnum(BloodGroup, name="bloodgroup", native_enum=False), nullable=True
    )
    # ── Mandatory TTI panel (Drugs & Cosmetics Act, Schedule F Part XII-B) ─
    hiv: Mapped[ScreeningResult] = mapped_column(
        SAEnum(ScreeningResult, name="screeningresult", native_enum=False),
        nullable=False,
        default=ScreeningResult.pending,
    )
    hbsag: Mapped[ScreeningResult] = mapped_column(
        SAEnum(ScreeningResult, name="screeningresult", native_enum=False),
        nullable=False,
        default=ScreeningResult.pending,
    )
    hcv: Mapped[ScreeningResult] = mapped_column(
        SAEnum(ScreeningResult, name="screeningresult", native_enum=False),
        nullable=False,
        default=ScreeningResult.pending,
    )
    syphilis: Mapped[ScreeningResult] = mapped_column(
        SAEnum(ScreeningResult, name="screeningresult", native_enum=False),
        nullable=False,
        default=ScreeningResult.pending,
    )
    malaria: Mapped[ScreeningResult] = mapped_column(
        SAEnum(ScreeningResult, name="screeningresult", native_enum=False),
        nullable=False,
        default=ScreeningResult.pending,
    )
    status: Mapped[ScreeningStatus] = mapped_column(
        SAEnum(ScreeningStatus, name="screeningstatus", native_enum=False),
        nullable=False,
        default=ScreeningStatus.pending,
        index=True,
    )
    tested_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    tested_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # HITL release gate — the officer who accepted/rejected the screening.
    reviewed_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    remarks: Mapped[Optional[str]] = mapped_column(String(300), nullable=True)

    donation: Mapped[BloodDonation] = relationship(
        "BloodDonation", back_populates="screening", lazy="noload"
    )


class BloodUnit(Base, TimestampMixin):
    """A single issuable blood component — the inventory line item.

    One donation separates into 1..N units (e.g. PRBC + FFP + platelets). Each
    unit carries its own component-specific ``expiry_date`` and moves through
    the :class:`BloodUnitStatus` state machine. Units are FEFO-issued
    (first-expiry-first-out) in the service layer.
    """

    __tablename__ = "blood_units"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    # Segment / unit label (e.g. ``PRBC-000001``) printed on the bag.
    unit_number: Mapped[str] = mapped_column(String(30), unique=True, index=True)
    donation_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("blood_donations.id"),
        nullable=False,
        index=True,
    )
    hospital_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("hospitals.id"),
        nullable=True,
        index=True,
    )
    component_type: Mapped[ComponentType] = mapped_column(
        SAEnum(ComponentType, name="componenttype", native_enum=False),
        nullable=False,
        index=True,
    )
    blood_group: Mapped[BloodGroup] = mapped_column(
        SAEnum(BloodGroup, name="bloodgroup", native_enum=False),
        nullable=False,
        index=True,
    )
    volume_ml: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    collected_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False
    )
    # Component-specific expiry — drives FEFO issue + the expiring-soon board.
    expiry_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, index=True
    )
    status: Mapped[BloodUnitStatus] = mapped_column(
        SAEnum(BloodUnitStatus, name="bloodunitstatus", native_enum=False),
        nullable=False,
        default=BloodUnitStatus.quarantine,
        index=True,
    )
    storage_location: Mapped[Optional[str]] = mapped_column(String(60), nullable=True)
    discard_reason: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)

    donation: Mapped[BloodDonation] = relationship(
        "BloodDonation", back_populates="units", lazy="noload"
    )
