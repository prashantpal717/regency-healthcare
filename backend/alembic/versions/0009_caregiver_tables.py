"""Caregiver-management tables — relationships, permissions, audit, devices.

Revision ID: 0009_caregiver_tables
Revises: 0008_patient_district
Create Date: 2026-05-25 02:00:00.000000

Why
---
Adds the caregiver subsystem so an adult user can manage one or more
dependent patient records (children under 18, elderly relatives,
spouses, or court-appointed wards) from their own portal account.

Modeled tables
--------------
* ``caregiver_profiles`` — 1:1 extension of ``users`` flagging a user
  as a caregiver + per-account ceiling on the number of dependents.
* ``caregiver_relationships`` — many-to-many between caregiver users
  and ``patients`` (dependents reuse the existing Patient table per
  the architecture decision logged in Architecture.md §19). Carries
  the 9 granular permission flags, status, DPDP consent timestamps,
  and policy-version pin.
* ``caregiver_audit_log`` — every caregiver action against a
  dependent's record. Required for DPDP §8(6) auditability.
* ``dependent_linked_devices`` — per-dependent mobile numbers used
  for OTP / appointment reminders, with phone verification status
  and primary/secondary type. Max-one-active-primary enforced by a
  partial unique index.

Why reuse `patients` instead of a new `dependent_profiles` table?
----------------------------------------------------------------
Dependents need exactly the same clinical surfaces as self-managed
patients — vitals, appointments, lab reports, prescriptions, billing,
the AI health-score pipeline, Aria booking. Building a parallel set
would triple maintenance for the same data shape. ``Patient.user_id``
is already nullable (Aria's guest-booking path uses it), so a
dependent is simply a Patient row whose ``user_id`` is null AND whose
id appears as ``dependent_patient_id`` in a ``caregiver_relationships``
row.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "0009_caregiver_tables"
down_revision: Union[str, None] = "0008_patient_district"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # ── 1. caregiver_profiles ─────────────────────────────────────────
    # 1:1 with users. A user becomes a caregiver lazily — the row is
    # created when they click "Manage a Dependent" for the first time
    # (workflow §6.1) rather than on registration, so self-managed
    # patients never carry the flag unnecessarily.
    op.create_table(
        "caregiver_profiles",
        sa.Column("id", sa.Uuid(as_uuid=True, native_uuid=True), primary_key=True),
        sa.Column("user_id", sa.Uuid(as_uuid=True, native_uuid=True),
                  sa.ForeignKey("users.id", ondelete="CASCADE"),
                  nullable=False, unique=True, index=True),
        sa.Column("is_caregiver", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("caregiver_verified", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("caregiver_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("max_dependents_allowed", sa.Integer, nullable=False, server_default="5"),
        # Pin the version of the caregiver-agreement text shown at sign-up
        # so we can render the historical copy when a patient invokes
        # their DPDP §11 right to access their consent record.
        sa.Column("agreement_version", sa.String(length=20), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )

    # ── 2. caregiver_relationships ────────────────────────────────────
    op.create_table(
        "caregiver_relationships",
        sa.Column("id", sa.Uuid(as_uuid=True, native_uuid=True), primary_key=True),
        sa.Column("caregiver_profile_id", sa.Uuid(as_uuid=True, native_uuid=True),
                  sa.ForeignKey("caregiver_profiles.id", ondelete="CASCADE"),
                  nullable=False, index=True),
        sa.Column("dependent_patient_id", sa.Uuid(as_uuid=True, native_uuid=True),
                  sa.ForeignKey("patients.id", ondelete="CASCADE"),
                  nullable=False, index=True),
        sa.Column("relationship_type", sa.String(length=50), nullable=False),
        # 'pending_consent' | 'active' | 'suspended' | 'revoked'
        # | 'expired' | 'pending_review'
        sa.Column("status", sa.String(length=30), nullable=False, server_default="pending_consent"),

        # ── Consent tracking (DPDP §6 + §9) ──────────────────────────
        sa.Column("consent_requested_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("consent_granted_at",   sa.DateTime(timezone=True), nullable=True),
        sa.Column("consent_token",        sa.String(length=64), nullable=False, unique=True),
        sa.Column("consent_ip_address",   sa.String(length=45), nullable=True),
        sa.Column("consent_method",       sa.String(length=50), nullable=True),
        # 'otp_dependent_phone' | 'admin_approved' | 'aadhaar_otp'
        # | 'guardian_self_declaration' | 'admin_mediated_verbal'
        sa.Column("consent_policy_version", sa.String(length=20), nullable=True),

        # Proof documents — for the MVP we record the URL + type but the
        # actual upload pipeline (S3 / signed URLs) is a TODO; admin
        # verification flips proof_verified_by_admin manually.
        sa.Column("proof_document_url",  sa.String(length=500), nullable=True),
        sa.Column("proof_document_type", sa.String(length=100), nullable=True),
        sa.Column("proof_verified_by_admin", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("proof_verified_at",   sa.DateTime(timezone=True), nullable=True),

        # ── 9 granular permission flags (defaults per Section 5.2) ───
        sa.Column("can_view_records",       sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("can_book_appointments",  sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("can_manage_medications", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("can_manage_devices",     sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("can_view_billing",       sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("can_download_reports",   sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("can_share_records",      sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("can_update_profile",     sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("can_link_abha",          sa.Boolean, nullable=False, server_default=sa.true()),

        sa.Column("expires_at",      sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_renewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("admin_notes",     sa.String(length=2000),     nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("caregiver_profile_id", "dependent_patient_id",
                            name="uq_caregiver_dependent_pair"),
    )
    op.create_index("ix_caregiver_rel_status",
                    "caregiver_relationships", ["caregiver_profile_id", "status"])
    op.create_index("ix_dependent_rel_status",
                    "caregiver_relationships", ["dependent_patient_id", "status"])

    # ── 3. caregiver_audit_log ────────────────────────────────────────
    op.create_table(
        "caregiver_audit_log",
        sa.Column("id", sa.Uuid(as_uuid=True, native_uuid=True), primary_key=True),
        sa.Column("caregiver_user_id", sa.Uuid(as_uuid=True, native_uuid=True),
                  sa.ForeignKey("users.id", ondelete="SET NULL"),
                  nullable=True, index=True),
        sa.Column("dependent_patient_id", sa.Uuid(as_uuid=True, native_uuid=True),
                  sa.ForeignKey("patients.id", ondelete="SET NULL"),
                  nullable=True, index=True),
        sa.Column("action", sa.String(length=100), nullable=False, index=True),
        # JSON column carries diffs, target IDs, etc.
        sa.Column("action_detail", sa.JSON, nullable=False, server_default="{}"),
        sa.Column("ip_address", sa.String(length=45), nullable=True),
        sa.Column("user_agent", sa.String(length=500), nullable=True),
        sa.Column("session_id", sa.String(length=100), nullable=True),
        sa.Column("timestamp", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
    )

    # ── 4. dependent_linked_devices ───────────────────────────────────
    # Per-dependent extra phones for OTP routing + reminders. The spec
    # caps active primaries at 1 — enforced here with a partial unique
    # index (supported by SQLite + PostgreSQL).
    op.create_table(
        "dependent_linked_devices",
        sa.Column("id", sa.Uuid(as_uuid=True, native_uuid=True), primary_key=True),
        sa.Column("dependent_patient_id", sa.Uuid(as_uuid=True, native_uuid=True),
                  sa.ForeignKey("patients.id", ondelete="CASCADE"),
                  nullable=False, index=True),
        sa.Column("device_type", sa.String(length=30), nullable=False),
        # 'mobile_primary' | 'mobile_secondary'
        sa.Column("phone_number", sa.String(length=15), nullable=False),
        sa.Column("phone_verified", sa.Boolean, nullable=False, server_default=sa.false()),
        sa.Column("phone_verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_active", sa.Boolean, nullable=False, server_default=sa.true()),
        sa.Column("added_by_user_id", sa.Uuid(as_uuid=True, native_uuid=True),
                  sa.ForeignKey("users.id", ondelete="SET NULL"), nullable=True),
        sa.Column("label", sa.String(length=100), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()),
        sa.UniqueConstraint("dependent_patient_id", "phone_number",
                            name="uq_dependent_phone"),
    )
    # Max 1 active primary phone per dependent — `device_type` is text
    # so we filter by string equality. Partial indexes work on SQLite ≥ 3.8
    # and PostgreSQL, both of which we target.
    op.create_index(
        "uq_dependent_active_primary_phone",
        "dependent_linked_devices",
        ["dependent_patient_id"],
        unique=True,
        sqlite_where=sa.text("device_type = 'mobile_primary' AND is_active = 1"),
        postgresql_where=sa.text("device_type = 'mobile_primary' AND is_active = TRUE"),
    )


def downgrade() -> None:
    op.drop_index("uq_dependent_active_primary_phone", table_name="dependent_linked_devices")
    op.drop_table("dependent_linked_devices")
    op.drop_table("caregiver_audit_log")
    op.drop_index("ix_dependent_rel_status", table_name="caregiver_relationships")
    op.drop_index("ix_caregiver_rel_status", table_name="caregiver_relationships")
    op.drop_table("caregiver_relationships")
    op.drop_table("caregiver_profiles")
