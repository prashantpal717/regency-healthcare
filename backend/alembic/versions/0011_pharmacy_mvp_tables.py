"""Pharmacy portal MVP — catalogue, inventory, queue workflow tables.

Revision ID: 0011_pharmacy_mvp_tables
Revises: 0010_patient_user_id_nullable
Create Date: 2026-05-27 02:00:00.000000

What this migration does
------------------------
Adds the data foundation for the pharmacy portal MVP (spec features F1-F10):

New tables
~~~~~~~~~~
- ``drug_master``                — dispensable drug catalogue
- ``drug_interactions``          — clinically significant pair rules
- ``inventory_batches``          — physical stock per drug/hospital/batch
- ``pharmacy_counters``          — service counters (P1/P2/P3 lanes)
- ``pharmacy_tokens``            — pickup tokens issued at READY state
- ``prescription_substitutions`` — drug-swap log (generic / brand / therapeutic)
- ``purchase_requests``          — low-stock / near-expiry remediation

Schema changes
~~~~~~~~~~~~~~
- ``prescription_fulfillments`` — adds lane / priority_score / SLA / emergency
  flag / validation_status / validation_findings / cancellation columns
- ``patients`` — adds ``patient_flags`` JSON array used by the queue's
  priority-scoring engine (senior_citizen, pediatric, post_surgery, ...)

Portable types only — runs identically on Postgres (prod) and SQLite (tests).
Boolean defaults use ``sa.text("true")`` / ``sa.text("false")`` per the
0001 lesson learned: ``sa.text("1")`` breaks Postgres BOOLEAN defaults.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "0011_pharmacy_mvp_tables"
down_revision: Union[str, None] = "0010_patient_user_id_nullable"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Portable UUID type — matches every other migration in this project.
_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    # ── drug_master ───────────────────────────────────────────────────────
    op.create_table(
        "drug_master",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("drug_code", sa.String(40), nullable=False),
        sa.Column("barcode", sa.String(64), nullable=True),
        sa.Column("name_en", sa.String(200), nullable=False),
        sa.Column("name_hi", sa.String(200), nullable=True),
        sa.Column("generic_name", sa.String(200), nullable=False),
        sa.Column("brand_name", sa.String(200), nullable=True),
        sa.Column("strength", sa.String(40), nullable=False),
        sa.Column("form", sa.String(20), nullable=False),
        sa.Column("therapeutic_class", sa.String(80), nullable=True),
        sa.Column("mrp_paise", sa.Integer(), nullable=False),
        sa.Column("gst_rate", sa.Integer(), server_default="12", nullable=False),
        sa.Column("max_single_dispense_qty", sa.Integer(), server_default="90", nullable=False),
        sa.Column("reorder_point", sa.Integer(), server_default="50", nullable=False),
        sa.Column("controlled_schedule", sa.String(10), server_default="none", nullable=False),
        sa.Column("requires_prescription", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("allow_duplicate", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("notes_en", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("drug_code", name="uq_drug_master_code"),
        sa.UniqueConstraint("barcode", name="uq_drug_master_barcode"),
    )
    op.create_index("ix_drug_master_drug_code", "drug_master", ["drug_code"])
    op.create_index("ix_drug_master_name_en", "drug_master", ["name_en"])
    op.create_index("ix_drug_master_generic_name", "drug_master", ["generic_name"])
    op.create_index("ix_drug_master_therapeutic_class", "drug_master", ["therapeutic_class"])

    # ── drug_interactions ─────────────────────────────────────────────────
    op.create_table(
        "drug_interactions",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("drug_a_id", _UUID, sa.ForeignKey("drug_master.id"), nullable=False),
        sa.Column("drug_b_id", _UUID, sa.ForeignKey("drug_master.id"), nullable=False),
        sa.Column("severity", sa.String(20), nullable=False),
        sa.Column("message_en", sa.Text(), nullable=False),
        sa.Column("message_hi", sa.Text(), nullable=True),
        sa.Column("recommendation_en", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("drug_a_id", "drug_b_id", name="uq_drug_interactions_pair"),
    )
    op.create_index("ix_drug_interactions_drug_a_id", "drug_interactions", ["drug_a_id"])
    op.create_index("ix_drug_interactions_drug_b_id", "drug_interactions", ["drug_b_id"])

    # ── inventory_batches ─────────────────────────────────────────────────
    op.create_table(
        "inventory_batches",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("drug_id", _UUID, sa.ForeignKey("drug_master.id"), nullable=False),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=False),
        sa.Column("batch_number", sa.String(40), nullable=False),
        sa.Column("mfg_date", sa.Date(), nullable=True),
        sa.Column("expiry_date", sa.Date(), nullable=False),
        sa.Column("quantity_available", sa.Integer(), server_default="0", nullable=False),
        sa.Column("quantity_reserved", sa.Integer(), server_default="0", nullable=False),
        sa.Column("cost_price_paise", sa.Integer(), nullable=True),
        sa.Column("mrp_paise", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(20), server_default="active", nullable=False),
        sa.Column("vendor_name", sa.String(120), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint(
            "drug_id", "hospital_id", "batch_number",
            name="uq_inventory_batches_drug_hospital_batch",
        ),
    )
    op.create_index("ix_inventory_batches_drug_id", "inventory_batches", ["drug_id"])
    op.create_index("ix_inventory_batches_hospital_id", "inventory_batches", ["hospital_id"])
    op.create_index("ix_inventory_batches_expiry_date", "inventory_batches", ["expiry_date"])

    # ── pharmacy_counters ─────────────────────────────────────────────────
    op.create_table(
        "pharmacy_counters",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=False),
        sa.Column("lane", sa.String(4), nullable=False),
        sa.Column("counter_number", sa.Integer(), nullable=False),
        sa.Column("label_en", sa.String(60), nullable=False),
        sa.Column("label_hi", sa.String(60), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint(
            "hospital_id", "lane", "counter_number",
            name="uq_pharmacy_counters_hospital_lane_no",
        ),
    )
    op.create_index("ix_pharmacy_counters_hospital_id", "pharmacy_counters", ["hospital_id"])
    op.create_index("ix_pharmacy_counters_lane", "pharmacy_counters", ["lane"])

    # ── pharmacy_tokens ───────────────────────────────────────────────────
    op.create_table(
        "pharmacy_tokens",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("fulfillment_id", _UUID, sa.ForeignKey("prescription_fulfillments.id"), nullable=False),
        sa.Column("counter_id", _UUID, sa.ForeignKey("pharmacy_counters.id"), nullable=False),
        sa.Column("token_code", sa.String(20), nullable=False),
        sa.Column("daily_sequence", sa.Integer(), nullable=False),
        sa.Column("status", sa.String(20), server_default="waiting", nullable=False),
        sa.Column("assigned_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("called_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("expired_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("fulfillment_id", name="uq_pharmacy_tokens_fulfillment"),
        sa.UniqueConstraint("token_code", name="uq_pharmacy_tokens_code"),
    )
    op.create_index("ix_pharmacy_tokens_fulfillment_id", "pharmacy_tokens", ["fulfillment_id"])
    op.create_index("ix_pharmacy_tokens_counter_id", "pharmacy_tokens", ["counter_id"])

    # ── prescription_substitutions ────────────────────────────────────────
    op.create_table(
        "prescription_substitutions",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("fulfillment_id", _UUID, sa.ForeignKey("prescription_fulfillments.id"), nullable=False),
        sa.Column("prescription_item_id", _UUID, sa.ForeignKey("prescription_items.id"), nullable=True),
        sa.Column("original_drug_id", _UUID, sa.ForeignKey("drug_master.id"), nullable=False),
        sa.Column("substitute_drug_id", _UUID, sa.ForeignKey("drug_master.id"), nullable=False),
        sa.Column("sub_type", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), server_default="proposed", nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("doctor_review_required", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("proposed_by", _UUID, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("approved_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("patient_notified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index(
        "ix_prescription_substitutions_fulfillment_id",
        "prescription_substitutions", ["fulfillment_id"],
    )

    # ── purchase_requests ─────────────────────────────────────────────────
    op.create_table(
        "purchase_requests",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("drug_id", _UUID, sa.ForeignKey("drug_master.id"), nullable=False),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=False),
        sa.Column("quantity_requested", sa.Integer(), nullable=False),
        sa.Column("trigger", sa.String(20), server_default="manual", nullable=False),
        sa.Column("status", sa.String(20), server_default="pending", nullable=False),
        sa.Column("reason", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("raised_by", _UUID, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("raised_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("approved_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_purchase_requests_drug_id", "purchase_requests", ["drug_id"])
    op.create_index("ix_purchase_requests_hospital_id", "purchase_requests", ["hospital_id"])

    # ── prescription_fulfillments — alter (add MVP columns) ───────────────
    # SQLite needs batch_alter_table for ALTER COLUMN / ADD COLUMN with FK
    # / defaults. Postgres tolerates it too, so we use it for both.
    with op.batch_alter_table("prescription_fulfillments") as batch:
        batch.add_column(sa.Column("lane", sa.String(4), nullable=True))
        batch.add_column(sa.Column("priority_score", sa.Integer(), server_default="0", nullable=False))
        batch.add_column(sa.Column("is_emergency", sa.Boolean(), server_default=sa.text("false"), nullable=False))
        batch.add_column(sa.Column("sla_target_seconds", sa.Integer(), server_default="2700", nullable=False))
        batch.add_column(sa.Column("queued_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("validated_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("picked_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("quality_check_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("ready_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("validation_status", sa.String(20), server_default="pending", nullable=False))
        batch.add_column(sa.Column("validation_findings", sa.JSON(), server_default="[]", nullable=False))
        batch.add_column(sa.Column("flagged_reason", sa.Text(), nullable=True))
        batch.add_column(sa.Column("senior_review_required", sa.Boolean(), server_default=sa.text("false"), nullable=False))
        batch.add_column(sa.Column("cancellation_reason", sa.Text(), nullable=True))
    op.create_index("ix_prescription_fulfillments_lane", "prescription_fulfillments", ["lane"])

    # ── patients — add patient_flags ──────────────────────────────────────
    with op.batch_alter_table("patients") as batch:
        batch.add_column(
            sa.Column("patient_flags", sa.JSON(), server_default="[]", nullable=False)
        )


def downgrade() -> None:
    # Reverse order — children of FKs first.
    with op.batch_alter_table("patients") as batch:
        batch.drop_column("patient_flags")

    op.drop_index("ix_prescription_fulfillments_lane", table_name="prescription_fulfillments")
    with op.batch_alter_table("prescription_fulfillments") as batch:
        for col in (
            "cancellation_reason",
            "senior_review_required",
            "flagged_reason",
            "validation_findings",
            "validation_status",
            "cancelled_at",
            "ready_at",
            "quality_check_at",
            "picked_at",
            "validated_at",
            "queued_at",
            "sla_target_seconds",
            "is_emergency",
            "priority_score",
            "lane",
        ):
            batch.drop_column(col)

    op.drop_table("purchase_requests")
    op.drop_table("prescription_substitutions")
    op.drop_table("pharmacy_tokens")
    op.drop_table("pharmacy_counters")
    op.drop_table("inventory_batches")
    op.drop_table("drug_interactions")
    op.drop_table("drug_master")
