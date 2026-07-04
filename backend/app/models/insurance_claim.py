"""Insurance / TPA claim models — the cashless claim lifecycle (Epic E6).

A :class:`InsuranceClaim` tracks a billing account's claim against a TPA /
insurer / corporate / government payer through:

    eligibility → preauth → submitted → queried → approved → settled | denied

:class:`ClaimEvent` is the append-only status history. On settlement the
service posts a payment (method ``insurance``) to the account so the balance
reflects the TPA's payout; the residual is the patient's co-pay.

Money is integer **paise** (E1); ``tenant_id`` defaulted (decision #1). The
``nhcx_payload`` JSON is shaped to be NHCX-compatible for future automation.
"""

from __future__ import annotations

import enum
import uuid
from datetime import date, datetime

from sqlalchemy import (
    JSON,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Uuid,
)
from sqlalchemy import (
    Enum as SAEnum,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.database import Base, TimestampMixin
from app.models.billing_catalog import DEFAULT_TENANT_ID


class ClaimStatus(str, enum.Enum):
    eligibility = "eligibility"  # checking policy eligibility
    preauth = "preauth"          # pre-authorisation obtained
    submitted = "submitted"      # claim filed with the payer
    queried = "queried"          # payer raised a query
    approved = "approved"        # payer approved an amount
    settled = "settled"          # payer paid → posted to the account
    denied = "denied"            # rejected (terminal)


class InsuranceClaim(Base, TimestampMixin):
    __tablename__ = "insurance_claims"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    tenant_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), default=DEFAULT_TENANT_ID, nullable=False, index=True
    )
    account_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("billing_accounts.id"),
        nullable=False,
        index=True,
    )
    payer_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("payers.id"), nullable=False
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("patients.id"), nullable=False, index=True
    )
    claim_number: Mapped[str | None] = mapped_column(String(40), nullable=True, unique=True)
    policy_no: Mapped[str | None] = mapped_column(String(60), nullable=True)
    member_id: Mapped[str | None] = mapped_column(String(60), nullable=True)
    preauth_no: Mapped[str | None] = mapped_column(String(60), nullable=True)
    payer_claim_no: Mapped[str | None] = mapped_column(String(60), nullable=True)
    status: Mapped[ClaimStatus] = mapped_column(
        SAEnum(ClaimStatus, name="claimstatus", native_enum=False),
        default=ClaimStatus.eligibility,
        nullable=False,
        index=True,
    )
    # Amounts (integer paise).
    claimed_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    approved_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    settled_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    disallowed_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    copay_paise: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # TPA pre-auth capture (D4): the cover estimate, the pre-auth's expiry,
    # and a reference to the uploaded supporting document. Per-TPA quirks
    # stay in ``nhcx_payload`` — these are the generic common denominator.
    sum_insured_paise: Mapped[int | None] = mapped_column(Integer, nullable=True)
    preauth_valid_until: Mapped[date | None] = mapped_column(Date, nullable=True)
    document_ref: Mapped[str | None] = mapped_column(String(200), nullable=True)
    nhcx_payload: Mapped[dict | None] = mapped_column(JSON, nullable=True)
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
    submitted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    settled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )


class ClaimEvent(Base, TimestampMixin):
    __tablename__ = "claim_events"

    id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), primary_key=True, default=uuid.uuid4
    )
    claim_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True),
        ForeignKey("insurance_claims.id"),
        nullable=False,
        index=True,
    )
    status: Mapped[ClaimStatus] = mapped_column(
        SAEnum(ClaimStatus, name="claimstatus", native_enum=False), nullable=False
    )
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    actor_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True, native_uuid=True), ForeignKey("users.id"), nullable=True
    )
