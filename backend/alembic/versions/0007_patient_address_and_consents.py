"""Add patient address columns + DPDP consent timestamps.

Revision ID: 0007_patient_address_and_consents
Revises: 0006_patient_ai_summary
Create Date: 2026-05-24 21:30:00.000000

Why
---
Patient onboarding flow now collects a structured Indian postal address
(House / Town / Landmark / City / State / Country / Pincode) and
DPDP-Act-2023-compliant consents:

  • ``consent_data_processing`` — REQUIRED.  Patient explicitly agrees
    that Regency Healthcare may process their personal & health data
    for the purpose of providing medical care. Per DPDP §6, consent
    must be free, specific, informed, unconditional, and unambiguous.
  • ``consent_marketing`` — optional.  Allows treatment-related
    outreach and wellness programme nudges via SMS / email / WhatsApp.
  • ``consent_abdm_sharing`` — optional.  Authorises sharing of
    health records over the ABDM (Ayushman Bharat Digital Mission)
    rails when the patient links their ABHA ID.

Each flag is paired with a ``*_consented_at`` timestamp so we can prove
*when* consent was captured (DPDP §6(5) — "patient must be able to
withdraw consent as easily as it was given" — needs an audit trail).

The address fields are kept as discrete columns (not a single JSON blob)
so we can query by city/pincode for facility-routing and analytics. All
are nullable on this revision so existing patient rows survive the
migration without backfill.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "0007_patient_address_and_consents"
down_revision: Union[str, None] = "0006_patient_ai_summary"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Discrete address columns — see module docstring for the rationale.
_ADDRESS_COLUMNS = [
    ("address_line1", sa.String(length=200)),  # House No / Flat / Building
    ("address_line2", sa.String(length=200)),  # Town / Village / Area
    ("landmark",      sa.String(length=200)),  # optional, helps last-mile
    ("city",          sa.String(length=100)),
    ("state",         sa.String(length=100)),
    ("country",       sa.String(length=100)),  # defaults to "India" in app code
    ("pincode",       sa.String(length=10)),   # Indian PIN is 6 digits but
                                               # column sized for international expansion
]

_CONSENT_COLUMNS = [
    # Required consent — without this the patient cannot complete sign-up.
    ("consent_data_processing",     sa.Boolean(), False),
    ("consent_data_processing_at",  sa.DateTime(timezone=True), True),
    # Optional consents — patients can flip these on/off later from the
    # profile screen without losing their account.
    ("consent_marketing",           sa.Boolean(), True),
    ("consent_marketing_at",        sa.DateTime(timezone=True), True),
    ("consent_abdm_sharing",        sa.Boolean(), True),
    ("consent_abdm_sharing_at",     sa.DateTime(timezone=True), True),
    # The version of the policy that was shown to the patient at the time
    # of consent — pinned so we can show them exactly what they agreed to
    # when they later request access/erasure (DPDP §11).
    ("consent_policy_version",      sa.String(length=20), True),
]


def upgrade() -> None:
    # Address — every column nullable; no backfill needed.
    for name, col_type in _ADDRESS_COLUMNS:
        op.add_column("patients", sa.Column(name, col_type, nullable=True))

    # Consents — boolean defaults to False at the column level so that
    # existing rows (which won't have explicit consent yet) read as
    # "not consented" rather than NULL, which the auth code can then
    # surface in a "please update your consents" nudge.
    for spec in _CONSENT_COLUMNS:
        name, col_type, nullable = spec
        if isinstance(col_type, sa.Boolean):
            op.add_column(
                "patients",
                sa.Column(name, col_type, nullable=nullable, server_default=sa.false()),
            )
        else:
            op.add_column("patients", sa.Column(name, col_type, nullable=nullable))


def downgrade() -> None:
    # Drop in reverse so we don't trip over PG ordering quirks.
    for name, *_ in reversed(_CONSENT_COLUMNS):
        op.drop_column("patients", name)
    for name, _ in reversed(_ADDRESS_COLUMNS):
        op.drop_column("patients", name)
