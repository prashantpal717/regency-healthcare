"""IPD bed-management & admission models — the in-patient source of truth.

Before Phase 0 the in-patient journey was split across three places:

- **Billing** tracked an episode on a :class:`~app.models.billing_account.BillingAccount`
  tagged ``account_type=ipd`` with a *free-text* bed string.
- **Doctor portal** rendered an in-memory seed list (``_IPD``) with fictional ids.
- **Nurse portal** was UI-only mock data.

This module introduces the real bed-management entities so every portal —
billing, doctor, nurse, front-desk — reads one source of truth for *who is
admitted, under which doctor, in which bed*:

- :class:`Ward`      — a nursing unit inside a hospital (ICU, General, …).
- :class:`Bed`       — a single bookable bed within a ward; carries occupancy.
- :class:`Admission` — one in-patient episode, linking patient ⇄ bed ⇄ doctor,
  and (optionally) the existing :class:`Encounter` + :class:`BillingAccount`.

Conventions:
- **Portable types only** (``sa.Uuid``, ``sa.String`` …) so SQLite tests pass.
- Enums use ``native_enum=False`` (stored VARCHAR) — adding a value needs no
  migration.
- Row mutations are captured by ``AuditMiddleware``; no explicit audit calls.
"""

from __future__ import annotations

import enum
import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Optional

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum as SAEnum,
    ForeignKey,
    JSON,
    String,
    Text,
    UniqueConstraint,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.database import Base, TimestampMixin

if TYPE_CHECKING:
    from app.models.hospital import Hospital


class WardType(str, enum.Enum):
    """Clinical category of a nursing unit — drives default monitoring cadence."""

    general = "general"
    icu = "icu"
    private = "private"
    maternity = "maternity"
    emergency = "emergency"
    pediatric = "pediatric"


class BedStatus(str, enum.Enum):
    """Occupancy lifecycle of a single bed.

    ``cleaning`` is the turnover state a bed enters on discharge before it is
    available again — so a bed is never silently re-bookable mid-turnover.
    """

    vacant = "vacant"
    occupied = "occupied"
    cleaning = "cleaning"
    blocked = "blocked"  # out of service (maintenance / infection control)


class AdmissionStatus(str, enum.Enum):
    """Lifecycle of an in-patient episode."""

    admitted = "admitted"
    discharged = "discharged"
    cancelled = "cancelled"


class BedClass(str, enum.Enum):
    """Tariff-bearing room category (G4) — maps to :class:`BedClassTariff`.

    Distinct from :class:`WardType`: a ward is a *clinical* grouping (ICU,
    Maternity, …), a bed class is a *commercial* one (what room-rent rate
    and TPA room-eligibility apply). An ICU ward's beds are typically
    ``icu``/``hdu`` class; a General ward's beds are ``general``.
    """

    general = "general"
    semi_private = "semi_private"
    private = "private"
    hdu = "hdu"
    icu = "icu"


class AdmissionType(str, enum.Enum):
    """How urgently the admission was executed (G1)."""

    emergency = "emergency"
    planned = "planned"
    transfer_in = "transfer_in"


class AdmissionSource(str, enum.Enum):
    """Where the patient was before this admission (G1)."""

    opd = "opd"
    er = "er"
    referral = "referral"
    direct = "direct"


class PayerMode(str, enum.Enum):
    """How the stay will be settled (G1) — drives the TPA pre-auth step."""

    self_pay = "self_pay"
    insurance = "insurance"
    tpa_cashless = "tpa_cashless"
    corporate = "corporate"
    government = "government"


class DischargeType(str, enum.Enum):
    """Circumstance of discharge (G1) — feeds the LAMA-rate report."""

    routine = "routine"
    lama = "lama"
    transferred = "transferred"
    expired = "expired"


class AdmissionRequestUrgency(str, enum.Enum):
    """Clinical urgency a doctor attaches to an admission request (G3)."""

    routine = "routine"
    urgent = "urgent"
    emergency = "emergency"


class AdmissionRequestStatus(str, enum.Enum):
    """Lifecycle of a doctor-raised pre-admission request (G3)."""

    requested = "requested"
    approved = "approved"
    admitted = "admitted"
    cancelled = "cancelled"
    expired = "expired"


class HousekeepingTaskStatus(str, enum.Enum):
    """Turnover-task lifecycle (G5) — a bed stays ``cleaning`` until ``done``."""

    pending = "pending"
    in_progress = "in_progress"
    done = "done"


class ClearanceStatus(str, enum.Enum):
    """One discharge-workflow clearance gate (G6)."""

    pending = "pending"
    cleared = "cleared"


class DischargeWorkflowState(str, enum.Enum):
    """Milestone state of a discharge — a checklist, not a button (G6)."""

    initiated = "initiated"
    # All four clearances are ``cleared`` and the summary is ``accepted``.
    ready = "ready"
    completed = "completed"


class DischargeSummaryStatus(str, enum.Enum):
    """HITL lifecycle of an AI-drafted discharge summary — never auto-saved."""

    draft = "draft"
    accepted = "accepted"
    rejected = "rejected"


class Ward(Base, TimestampMixin):
    """A nursing unit inside a hospital (e.g. ICU, General Ward 2)."""

    __tablename__ = "wards"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    hospital_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("hospitals.id"), nullable=False, index=True
    )
    # Short stable code unique within a hospital (e.g. "ICU", "GW2").
    code: Mapped[str] = mapped_column(String(20), nullable=False)
    name_en: Mapped[str] = mapped_column(String(120), nullable=False)
    name_hi: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
    ward_type: Mapped[WardType] = mapped_column(
        SAEnum(WardType, name="wardtype", native_enum=False),
        default=WardType.general,
        nullable=False,
    )
    floor: Mapped[Optional[str]] = mapped_column(String(20), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    beds: Mapped[list[Bed]] = relationship(
        "Bed", back_populates="ward", lazy="noload"
    )
    hospital: Mapped[Hospital] = relationship("Hospital", lazy="noload")

    __table_args__ = (UniqueConstraint("hospital_id", "code", name="uq_wards_hospital_code"),)


class Bed(Base, TimestampMixin):
    """A single bookable bed within a ward."""

    __tablename__ = "beds"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    ward_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("wards.id"), nullable=False, index=True
    )
    bed_number: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[BedStatus] = mapped_column(
        SAEnum(BedStatus, name="bedstatus", native_enum=False),
        default=BedStatus.vacant,
        nullable=False,
        index=True,
    )
    # Nullable: pre-Phase-2 beds (and any not yet mapped to a tariff) carry no
    # class. New admissions should prefer classed beds so room-rent accrual
    # (G7) and TPA room-eligibility checks have a rate to resolve.
    bed_class: Mapped[Optional[BedClass]] = mapped_column(
        SAEnum(BedClass, name="bedclass", native_enum=False), nullable=True, index=True
    )
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    ward: Mapped[Ward] = relationship("Ward", back_populates="beds", lazy="noload")

    # A bed number is unique within its ward.
    __table_args__ = (UniqueConstraint("ward_id", "bed_number", name="uq_beds_ward_number"),)


class Admission(Base, TimestampMixin):
    """One in-patient episode — the spine the nurse/doctor/billing portals share.

    Links the patient to a bed and attending doctor for the duration of a stay.
    ``encounter_id`` and ``billing_account_id`` are optional joins to the
    existing clinical-encounter and accrual-billing records, so the admission
    can stand alone (demo) or be fully wired into the OPD/IPD billing flow.

    Lifecycle::

        admitted → discharged
        admitted → cancelled
    """

    __tablename__ = "admissions"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("patients.id"), nullable=False, index=True
    )
    hospital_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("hospitals.id"), nullable=True, index=True
    )
    bed_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("beds.id"), nullable=True, index=True
    )
    attending_doctor_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("doctors.id"), nullable=True, index=True
    )
    # Optional joins into the existing clinical + billing records.
    encounter_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("encounters.id"), nullable=True
    )
    billing_account_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("billing_accounts.id"), nullable=True
    )
    status: Mapped[AdmissionStatus] = mapped_column(
        SAEnum(AdmissionStatus, name="admissionstatus", native_enum=False),
        default=AdmissionStatus.admitted,
        nullable=False,
        index=True,
    )
    admission_diagnosis: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    admitted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    discharged_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    created_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )

    # ── G1 (0069): admission-desk fields ────────────────────────────────────
    # Nullable at the DB layer for backward compatibility with the nurse
    # portal's direct-admit flow and Phase-0 demo data; the admit-wizard
    # orchestration (ipd_admission_service) always populates them.
    admission_no: Mapped[Optional[str]] = mapped_column(String(30), nullable=True, index=True)
    admission_type: Mapped[Optional[AdmissionType]] = mapped_column(
        SAEnum(AdmissionType, name="admissiontype", native_enum=False), nullable=True
    )
    admission_source: Mapped[Optional[AdmissionSource]] = mapped_column(
        SAEnum(AdmissionSource, name="admissionsource", native_enum=False), nullable=True
    )
    payer_mode: Mapped[Optional[PayerMode]] = mapped_column(
        SAEnum(PayerMode, name="payermode", native_enum=False), nullable=True
    )
    expected_discharge_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Minimal PII (name/relation/phone only — DPDP-scoped, never logged).
    attendant: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    discharge_type: Mapped[Optional[DischargeType]] = mapped_column(
        SAEnum(DischargeType, name="dischargetype", native_enum=False), nullable=True
    )
    discharge_notes: Mapped[Optional[str]] = mapped_column(Text, nullable=True)

    patient: Mapped["object"] = relationship("Patient", lazy="noload")
    bed: Mapped[Optional[Bed]] = relationship("Bed", lazy="noload")
    attending_doctor: Mapped["object"] = relationship("Doctor", lazy="noload")

    __table_args__ = (
        UniqueConstraint("hospital_id", "admission_no", name="uq_admissions_hospital_no"),
    )


class BedAssignment(Base, TimestampMixin):
    """One bed-occupancy episode for an admission (G2) — the ADT event ledger.

    Every admit and transfer writes a new open row (``released_at IS NULL``);
    transfer/discharge closes the previous open row. This is the source of
    truth for "who was in bed X on date D" (medico-legal) and per-day
    room-rent accrual (G7, ``bed_class``/``tariff_item_id`` are snapshotted
    at assignment time so a later tariff change doesn't rewrite history).
    """

    __tablename__ = "bed_assignments"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    admission_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("admissions.id"), nullable=False, index=True
    )
    bed_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("beds.id"), nullable=False, index=True
    )
    # Snapshots — the rate that applied for THIS stretch of the stay, even if
    # the bed's class/tariff mapping changes later.
    bed_class: Mapped[Optional[BedClass]] = mapped_column(
        SAEnum(BedClass, name="bedclass", native_enum=False), nullable=True
    )
    tariff_item_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("tariffs.id"), nullable=True
    )
    assigned_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    released_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True, index=True
    )
    reason: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    assigned_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )


class AdmissionRequest(Base, TimestampMixin):
    """A doctor's "advise admission" action on an OPD/ER encounter (G3).

    Sits in front of :class:`Admission` — Front Desk / IPD coordinators work
    this as a queue and turn an approved request into a real admission via
    the admit wizard (:mod:`app.services.ipd_admission_service`).
    """

    __tablename__ = "admission_requests"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("patients.id"), nullable=False, index=True
    )
    encounter_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("encounters.id"), nullable=True
    )
    requested_by: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("doctors.id"), nullable=False, index=True
    )
    urgency: Mapped[AdmissionRequestUrgency] = mapped_column(
        SAEnum(AdmissionRequestUrgency, name="admissionrequesturgency", native_enum=False),
        default=AdmissionRequestUrgency.routine,
        nullable=False,
    )
    preferred_ward_type: Mapped[Optional[WardType]] = mapped_column(
        SAEnum(WardType, name="wardtype", native_enum=False), nullable=True
    )
    preferred_bed_class: Mapped[Optional[BedClass]] = mapped_column(
        SAEnum(BedClass, name="bedclass", native_enum=False), nullable=True
    )
    provisional_diagnosis: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    status: Mapped[AdmissionRequestStatus] = mapped_column(
        SAEnum(AdmissionRequestStatus, name="admissionrequeststatus", native_enum=False),
        default=AdmissionRequestStatus.requested,
        nullable=False,
        index=True,
    )
    decided_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    decided_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    # Set once the request is turned into a real admission — links the queue
    # entry to the resulting episode for traceability.
    admission_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("admissions.id"), nullable=True
    )
    notes: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)


class BedClassTariff(Base, TimestampMixin):
    """Maps a hospital's :class:`BedClass` to a priced :class:`Tariff` (G4).

    Resolved at admit/transfer time to snapshot ``bed_assignments.bed_class``
    + ``tariff_item_id``, and nightly by the room-rent accrual job (G7).
    """

    __tablename__ = "bed_class_tariffs"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    hospital_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("hospitals.id"), nullable=False, index=True
    )
    bed_class: Mapped[BedClass] = mapped_column(
        SAEnum(BedClass, name="bedclass", native_enum=False), nullable=False, index=True
    )
    tariff_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("tariffs.id"), nullable=False
    )

    __table_args__ = (
        UniqueConstraint(
            "hospital_id", "bed_class", name="uq_bed_class_tariffs_hospital_class"
        ),
    )


class HousekeepingTask(Base, TimestampMixin):
    """A bed-turnover job (G5) — dispatched when a bed is released to ``cleaning``.

    Completing the task is what flips the bed ``cleaning → vacant``
    (:func:`app.services.ipd_housekeeping_service.complete_task`); a bed is
    never silently re-bookable mid-turnover.
    """

    __tablename__ = "housekeeping_tasks"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    bed_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("beds.id"), nullable=False, index=True
    )
    # The admission whose discharge/transfer triggered this turnover, if any
    # (housekeeping can also be dispatched ad hoc for a blocked bed).
    admission_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("admissions.id"), nullable=True
    )
    status: Mapped[HousekeepingTaskStatus] = mapped_column(
        SAEnum(HousekeepingTaskStatus, name="housekeepingtaskstatus", native_enum=False),
        default=HousekeepingTaskStatus.pending,
        nullable=False,
        index=True,
    )
    assigned_to: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    started_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class DischargeWorkflow(Base, TimestampMixin):
    """The milestone-driven discharge checklist (G6) — discharge is a state
    machine, not a button. Four clearance gates (nursing/pharmacy/lab/
    billing) plus a signed :class:`DischargeSummary` must all be satisfied
    before :func:`app.services.ipd_discharge_service.finalize` is allowed to
    call ``ipd_service.discharge_admission``.

    One row per admission (``initiate`` is idempotent — re-initiating an
    existing workflow returns the same row rather than duplicating it).
    """

    __tablename__ = "discharge_workflows"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    admission_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("admissions.id"), nullable=False, unique=True
    )
    state: Mapped[DischargeWorkflowState] = mapped_column(
        SAEnum(DischargeWorkflowState, name="dischargeworkflowstate", native_enum=False),
        default=DischargeWorkflowState.initiated,
        nullable=False,
        index=True,
    )
    initiated_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    initiated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)

    nursing_status: Mapped[ClearanceStatus] = mapped_column(
        SAEnum(ClearanceStatus, name="clearancestatus", native_enum=False),
        default=ClearanceStatus.pending, nullable=False,
    )
    nursing_cleared_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    nursing_cleared_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    pharmacy_status: Mapped[ClearanceStatus] = mapped_column(
        SAEnum(ClearanceStatus, name="clearancestatus", native_enum=False),
        default=ClearanceStatus.pending, nullable=False,
    )
    pharmacy_cleared_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    pharmacy_cleared_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    lab_status: Mapped[ClearanceStatus] = mapped_column(
        SAEnum(ClearanceStatus, name="clearancestatus", native_enum=False),
        default=ClearanceStatus.pending, nullable=False,
    )
    lab_cleared_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    lab_cleared_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    billing_status: Mapped[ClearanceStatus] = mapped_column(
        SAEnum(ClearanceStatus, name="clearancestatus", native_enum=False),
        default=ClearanceStatus.pending, nullable=False,
    )
    billing_cleared_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    billing_cleared_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )

    # Set once the workflow reaches ``completed`` — printed on the gate pass.
    gate_pass_no: Mapped[Optional[str]] = mapped_column(String(30), nullable=True, index=True)
    completed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )


class DischargeSummary(Base, TimestampMixin):
    """AI-drafted, doctor-signed discharge summary (G6, HITL hard rule 2).

    ``ai_draft`` is the streamed draft, saved only after the SSE stream
    completes (never mid-stream); ``final_text`` is populated only on
    :func:`app.services.ipd_discharge_service.sign_summary` — the doctor's
    accepted/edited text is what the discharge machine and any future
    patient-portal surface treat as the record. One row per admission
    (re-drafting overwrites ``ai_draft`` until signed).
    """

    __tablename__ = "discharge_summaries"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    admission_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("admissions.id"), nullable=False, unique=True
    )
    ai_draft: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    final_text: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    status: Mapped[DischargeSummaryStatus] = mapped_column(
        SAEnum(DischargeSummaryStatus, name="dischargesummarystatus", native_enum=False),
        default=DischargeSummaryStatus.draft,
        nullable=False,
        index=True,
    )
    signed_by: Mapped[Optional[uuid.UUID]] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
    signed_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
