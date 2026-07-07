"""Patient lifecycle tables — encounters, lab reports, prescriptions, billing, notifications

Revision ID: 0002_patient_lifecycle
Revises: 0001_initial_schema
Create Date: 2026-05-18 00:00:00.000000

Adds tables for end-to-end hospital lifecycle:
- encounters, consultation_notes, diagnoses
- lab_reports, lab_result_items, lab_report_summaries
- prescriptions, prescription_items, prescription_fulfillments, refill_requests
- invoices, invoice_line_items, payments
- notifications
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0002_patient_lifecycle"
down_revision: Union[str, None] = "0001_initial_schema"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    # ── encounters ────────────────────────────────────────────────────────
    op.create_table(
        "encounters",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("patient_id", _UUID, sa.ForeignKey("patients.id"), nullable=False, index=True),
        sa.Column("doctor_id", _UUID, sa.ForeignKey("doctors.id"), nullable=False, index=True),
        sa.Column("appointment_id", _UUID, sa.ForeignKey("appointments.id"), nullable=True),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=True),
        sa.Column("encounter_type", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    # ── consultation_notes ────────────────────────────────────────────────
    op.create_table(
        "consultation_notes",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("encounter_id", _UUID, sa.ForeignKey("encounters.id"), nullable=False, index=True),
        sa.Column("doctor_id", _UUID, sa.ForeignKey("doctors.id"), nullable=False),
        sa.Column("full_note", sa.Text(), nullable=True),
        sa.Column("patient_visible_summary", sa.Text(), nullable=True),
        sa.Column("chief_complaint", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    # ── diagnoses ─────────────────────────────────────────────────────────
    op.create_table(
        "diagnoses",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("encounter_id", _UUID, sa.ForeignKey("encounters.id"), nullable=False, index=True),
        sa.Column("icd10_code", sa.String(10), nullable=True),
        sa.Column("description_en", sa.String(), nullable=False),
        sa.Column("description_hi", sa.String(), nullable=True),
        sa.Column("is_primary", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    # ── lab_reports ───────────────────────────────────────────────────────
    op.create_table(
        "lab_reports",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("patient_id", _UUID, sa.ForeignKey("patients.id"), nullable=False, index=True),
        sa.Column("encounter_id", _UUID, sa.ForeignKey("encounters.id"), nullable=True),
        sa.Column("ordered_by", _UUID, sa.ForeignKey("doctors.id"), nullable=True),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=True),
        sa.Column("panel_name", sa.String(), nullable=False),
        sa.Column("panel_name_hi", sa.String(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("report_date", sa.Date(), nullable=False, index=True),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("released_by", _UUID, sa.ForeignKey("doctors.id"), nullable=True),
        sa.Column("has_critical", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    # ── lab_result_items ──────────────────────────────────────────────────
    op.create_table(
        "lab_result_items",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("lab_report_id", _UUID, sa.ForeignKey("lab_reports.id"), nullable=False, index=True),
        sa.Column("loinc_code", sa.String(20), nullable=True),
        sa.Column("test_name_en", sa.String(), nullable=False),
        sa.Column("test_name_hi", sa.String(), nullable=True),
        sa.Column("value", sa.Float(), nullable=False),
        sa.Column("unit", sa.String(30), nullable=False),
        sa.Column("reference_min", sa.Float(), nullable=True),
        sa.Column("reference_max", sa.Float(), nullable=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("method", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    # ── lab_report_summaries ──────────────────────────────────────────────
    op.create_table(
        "lab_report_summaries",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("lab_report_id", _UUID, sa.ForeignKey("lab_reports.id"), nullable=False, unique=True),
        sa.Column("summary_en", sa.Text(), nullable=False),
        sa.Column("summary_hi", sa.Text(), nullable=True),
        sa.Column("generated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("source_hash", sa.String(64), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    # ── prescriptions ─────────────────────────────────────────────────────
    op.create_table(
        "prescriptions",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("patient_id", _UUID, sa.ForeignKey("patients.id"), nullable=False, index=True),
        sa.Column("doctor_id", _UUID, sa.ForeignKey("doctors.id"), nullable=False),
        sa.Column("encounter_id", _UUID, sa.ForeignKey("encounters.id"), nullable=True),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("refills_remaining", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.Column("valid_until", sa.Date(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("prescribed_at", sa.Date(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    # ── prescription_items ────────────────────────────────────────────────
    op.create_table(
        "prescription_items",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("prescription_id", _UUID, sa.ForeignKey("prescriptions.id"), nullable=False, index=True),
        sa.Column("drug_name", sa.String(), nullable=False),
        sa.Column("generic_name", sa.String(), nullable=True),
        sa.Column("dosage", sa.String(), nullable=False),
        sa.Column("frequency", sa.String(), nullable=False),
        sa.Column("duration_days", sa.Integer(), nullable=True),
        sa.Column("route", sa.String(30), nullable=True),
        sa.Column("with_food", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("instructions_en", sa.Text(), nullable=True),
        sa.Column("instructions_hi", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    # ── prescription_fulfillments ─────────────────────────────────────────
    op.create_table(
        "prescription_fulfillments",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("prescription_id", _UUID, sa.ForeignKey("prescriptions.id"), nullable=False, index=True),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("dispensed_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("dispensed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    # ── refill_requests ───────────────────────────────────────────────────
    op.create_table(
        "refill_requests",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("prescription_id", _UUID, sa.ForeignKey("prescriptions.id"), nullable=False, index=True),
        sa.Column("patient_id", _UUID, sa.ForeignKey("patients.id"), nullable=False, index=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("requested_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("reviewed_by", _UUID, sa.ForeignKey("doctors.id"), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejection_reason", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    # ── invoices ──────────────────────────────────────────────────────────
    op.create_table(
        "invoices",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("patient_id", _UUID, sa.ForeignKey("patients.id"), nullable=False, index=True),
        sa.Column("encounter_id", _UUID, sa.ForeignKey("encounters.id"), nullable=True),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=True),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("subtotal", sa.Float(), server_default=sa.text("0"), nullable=False),
        sa.Column("discount", sa.Float(), server_default=sa.text("0"), nullable=False),
        sa.Column("tax", sa.Float(), server_default=sa.text("0"), nullable=False),
        sa.Column("total", sa.Float(), server_default=sa.text("0"), nullable=False),
        sa.Column("amount_paid", sa.Float(), server_default=sa.text("0"), nullable=False),
        sa.Column("due_date", sa.Date(), nullable=True),
        sa.Column("invoice_date", sa.Date(), nullable=False, index=True),
        sa.Column("invoice_number", sa.String(30), nullable=True, unique=True),
        sa.Column("created_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    # ── invoice_line_items ────────────────────────────────────────────────
    op.create_table(
        "invoice_line_items",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("invoice_id", _UUID, sa.ForeignKey("invoices.id"), nullable=False, index=True),
        sa.Column("description", sa.String(), nullable=False),
        sa.Column("description_hi", sa.String(), nullable=True),
        sa.Column("category", sa.String(20), nullable=False),
        sa.Column("quantity", sa.Integer(), server_default=sa.text("1"), nullable=False),
        sa.Column("unit_price", sa.Float(), nullable=False),
        sa.Column("total", sa.Float(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    # ── payments ──────────────────────────────────────────────────────────
    op.create_table(
        "payments",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("invoice_id", _UUID, sa.ForeignKey("invoices.id"), nullable=False, index=True),
        sa.Column("amount", sa.Float(), nullable=False),
        sa.Column("method", sa.String(20), nullable=False),
        sa.Column("reference_no", sa.String(50), nullable=True),
        sa.Column("receipt_no", sa.String(30), nullable=True),
        sa.Column("recorded_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("paid_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    # ── notifications ─────────────────────────────────────────────────────
    op.create_table(
        "notifications",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("user_id", _UUID, sa.ForeignKey("users.id"), nullable=False, index=True),
        sa.Column("event_type", sa.String(40), nullable=False),
        sa.Column("channel", sa.String(10), nullable=False),
        sa.Column("title_en", sa.String(), nullable=False),
        sa.Column("title_hi", sa.String(), nullable=True),
        sa.Column("message_en", sa.Text(), nullable=False),
        sa.Column("message_hi", sa.Text(), nullable=True),
        sa.Column("status", sa.String(10), nullable=False),
        sa.Column("sent_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("metadata", sa.JSON(), nullable=True),
        sa.Column("action_url", sa.String(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("notifications")
    op.drop_table("payments")
    op.drop_table("invoice_line_items")
    op.drop_table("invoices")
    op.drop_table("refill_requests")
    op.drop_table("prescription_fulfillments")
    op.drop_table("prescription_items")
    op.drop_table("prescriptions")
    op.drop_table("lab_report_summaries")
    op.drop_table("lab_result_items")
    op.drop_table("lab_reports")
    op.drop_table("diagnoses")
    op.drop_table("consultation_notes")
    op.drop_table("encounters")
