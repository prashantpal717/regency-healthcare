"""Drug master catalogue and drug-drug interaction rules.

Two tables back the pharmacy portal's clinical-safety story:

``DrugMaster``
    The pharmacy's source-of-truth catalogue. Every dispensable medicine
    has exactly one row here, keyed by an internal ``drug_code`` (also
    printed as a barcode on the physical box for scan-verify). Carries
    pricing (``mrp_paise``), tax (``gst_rate``), dispensing safety caps
    (``max_single_dispense_qty``), and reorder thresholds — the data the
    validation pipeline and the inventory dashboard both read from.

``DrugInteraction``
    A symmetric pair table of drug-drug interactions used by the
    prescription validation engine (F2). ``severity`` drives the UI:
    HIGH/CRITICAL flags the prescription for senior pharmacist review,
    MODERATE annotates with a warning, LOW is informational only.
    Stored as ``(drug_a_id, drug_b_id)`` with the smaller UUID first so
    the service layer doesn't have to query both directions.

Both tables are seeded by ``backend/seed.py`` with ~50 common drugs and
~20 common interactions. Real production data would come from DrugBank
or OpenFDA — for the demo the static seed is enough.
"""

from __future__ import annotations

import enum
import uuid
from typing import TYPE_CHECKING, Optional

from sqlalchemy import (
    Boolean,
    Enum as SAEnum,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin

if TYPE_CHECKING:
    pass  # avoid circular imports — relationships use string targets


class DrugForm(str, enum.Enum):
    """Physical form of the medicine — drives label rendering + qty units."""

    tablet = "tablet"
    capsule = "capsule"
    syrup = "syrup"
    injection = "injection"
    ointment = "ointment"
    drops = "drops"
    inhaler = "inhaler"
    other = "other"


class ControlledSchedule(str, enum.Enum):
    """India's NDPS Act schedule. ``none`` for unscheduled OTC/Rx drugs.

    Schedule H/H1 require a doctor's prescription; X requires triplicate
    record-keeping. Storing this lets the validation pipeline reject
    direct walk-in dispensing of scheduled drugs without a valid Rx.
    """

    none = "none"
    h = "h"
    h1 = "h1"
    x = "x"


class InteractionSeverity(str, enum.Enum):
    """Drug-drug interaction severity — directly drives validation routing.

    - ``low``      — informational, pharmacist sees a note but proceeds
    - ``moderate`` — pharmacist confirmation banner, then proceeds
    - ``high``     — order auto-flagged → senior pharmacist review tray
    - ``critical`` — order auto-rejected → notification back to doctor
    """

    low = "low"
    moderate = "moderate"
    high = "high"
    critical = "critical"


class DrugMaster(Base, TimestampMixin):
    """One row per dispensable medicine. The catalogue the queue runs on."""

    __tablename__ = "drug_master"
    __table_args__ = (
        UniqueConstraint("drug_code", name="uq_drug_master_code"),
        UniqueConstraint("barcode", name="uq_drug_master_barcode"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    # Stable internal SKU, e.g. "RH-METF-500-TAB". The barcode prints this
    # value plus a checksum; pharmacists scan it during dispensing.
    drug_code: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    # Printed barcode payload. Distinct from drug_code so a single drug can
    # carry multiple barcode formats (EAN-13 vs internal) over time.
    barcode: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)

    # Display names — both English and Hindi for label rendering. Brand
    # and generic are separate so the substitution UI can offer "same
    # generic, different brand" suggestions on out-of-stock events.
    name_en: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    name_hi: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    generic_name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    brand_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)

    strength: Mapped[str] = mapped_column(String(40), nullable=False)   # "500mg"
    form: Mapped[DrugForm] = mapped_column(
        SAEnum(DrugForm, name="drugform", native_enum=False), nullable=False
    )

    # Therapeutic class drives the "therapeutic substitution" path in F8 —
    # different generics in the same class can be swapped with doctor
    # approval (e.g. atorvastatin → rosuvastatin within "statins").
    therapeutic_class: Mapped[Optional[str]] = mapped_column(String(80), nullable=True, index=True)

    # Pricing + tax. Stored in paise (Integer) per CLAUDE.md hard rule
    # against Float for money.
    mrp_paise: Mapped[int] = mapped_column(Integer, nullable=False)
    gst_rate: Mapped[int] = mapped_column(Integer, nullable=False, default=12)  # 0/5/12/18

    # Safe-dispensing limits used by the validation engine (F2 step 3).
    max_single_dispense_qty: Mapped[int] = mapped_column(Integer, nullable=False, default=90)
    # Reorder threshold for the inventory dashboard's low-stock alerts (F6).
    reorder_point: Mapped[int] = mapped_column(Integer, nullable=False, default=50)

    # NDPS scheduling — controls whether a valid prescription is mandatory.
    controlled_schedule: Mapped[ControlledSchedule] = mapped_column(
        SAEnum(ControlledSchedule, name="controlledschedule", native_enum=False),
        nullable=False,
        default=ControlledSchedule.none,
    )
    # Required-Rx flag. Set False for OTC drugs (paracetamol, etc.) so
    # the pharmacy can sell them without a prescription record.
    requires_prescription: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=True
    )

    # When True, a duplicate of the same active drug within 7 days for the
    # same patient is allowed (vitamins, chronic-meds refills). Suppresses
    # the duplicate-prescription validation step.
    allow_duplicate: Mapped[bool] = mapped_column(
        Boolean, nullable=False, default=False
    )

    # Soft retirement: drug stays for historical Rx lookups but cannot be
    # added to new prescriptions.
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)

    notes_en: Mapped[Optional[str]] = mapped_column(Text, nullable=True)


class DrugInteraction(Base, TimestampMixin):
    """A single (drug_a, drug_b) clinically-significant interaction rule.

    Stored undirected — the service layer ensures ``drug_a_id < drug_b_id``
    so we never need to query both orderings. Symmetric semantics:
    "Warfarin + Aspirin" and "Aspirin + Warfarin" share one row.
    """

    __tablename__ = "drug_interactions"
    __table_args__ = (
        UniqueConstraint("drug_a_id", "drug_b_id", name="uq_drug_interactions_pair"),
    )

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    drug_a_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("drug_master.id"),
        nullable=False,
        index=True,
    )
    drug_b_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("drug_master.id"),
        nullable=False,
        index=True,
    )
    severity: Mapped[InteractionSeverity] = mapped_column(
        SAEnum(InteractionSeverity, name="interactionseverity", native_enum=False),
        nullable=False,
    )
    # Bilingual messages so the validation result UI can render in the
    # pharmacist's chosen language without an LLM round-trip.
    message_en: Mapped[str] = mapped_column(Text, nullable=False)
    message_hi: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    # Optional clinical guidance string — "monitor INR weekly", etc.
    recommendation_en: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
