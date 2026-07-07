"""Initial schema — all tables (cross-database)

Revision ID: 0001_initial_schema
Revises:
Create Date: 2025-01-01 00:00:00.000000

Uses portable SQLAlchemy types (Uuid, JSON, String) so this migration
runs on both PostgreSQL and SQLite.
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "0001_initial_schema"
down_revision: Union[str, None] = None
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

# Portable UUID type — native UUID on PostgreSQL, VARCHAR(36) on SQLite
_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    # ── users ─────────────────────────────────────────────────────────────
    op.create_table(
        "users",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("mobile", sa.String(15), nullable=False),
        sa.Column("role", sa.String(20), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("last_login_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("mobile", name="uq_users_mobile"),
    )

    # ── specialties ───────────────────────────────────────────────────────
    op.create_table(
        "specialties",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("name_en", sa.String(), nullable=False),
        sa.Column("name_hi", sa.String(), nullable=False),
        sa.Column("slug", sa.String(), nullable=False),
        sa.Column("icon_name", sa.String(), nullable=True),
        sa.Column("description_en", sa.Text(), nullable=True),
        sa.Column("description_hi", sa.Text(), nullable=True),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("slug", name="uq_specialties_slug"),
    )

    # ── hospitals ─────────────────────────────────────────────────────────
    op.create_table(
        "hospitals",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("name_en", sa.String(), nullable=False),
        sa.Column("name_hi", sa.String(), nullable=False),
        sa.Column("slug", sa.String(), nullable=False),
        sa.Column("city", sa.String(), nullable=False),
        sa.Column("address_en", sa.Text(), nullable=True),
        sa.Column("address_hi", sa.Text(), nullable=True),
        sa.Column("phone", sa.String(), nullable=False),
        sa.Column("emergency_phone", sa.String(), nullable=False),
        sa.Column("lat", sa.Numeric(9, 6), nullable=True),
        sa.Column("lng", sa.Numeric(9, 6), nullable=True),
        sa.Column("total_beds", sa.Integer(), nullable=False),
        sa.Column("icu_beds", sa.Integer(), nullable=False),
        sa.Column("nabh_accredited", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("established_year", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("slug", name="uq_hospitals_slug"),
    )

    # ── patients ──────────────────────────────────────────────────────────
    op.create_table(
        "patients",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("user_id", _UUID, sa.ForeignKey("users.id"), nullable=False),
        sa.Column("full_name", sa.String(), nullable=False),
        sa.Column("date_of_birth", sa.Date(), nullable=True),
        sa.Column("gender", sa.String(10), nullable=True),
        sa.Column("blood_group", sa.String(5), nullable=True),
        sa.Column("abha_id", sa.String(), nullable=True),
        sa.Column("conditions", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("allergies", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("emergency_contact", sa.JSON(), nullable=True),
        sa.Column("ai_health_score", sa.Integer(), nullable=True),
        sa.Column("ai_score_delta", sa.Integer(), nullable=True),
        sa.Column("ai_score_updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_patients_user_id", "patients", ["user_id"])

    # ── doctors ───────────────────────────────────────────────────────────
    op.create_table(
        "doctors",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("user_id", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("specialty_id", _UUID, sa.ForeignKey("specialties.id"), nullable=False),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=False),
        sa.Column("full_name", sa.String(), nullable=False),
        sa.Column("qualification", sa.String(), nullable=False),
        sa.Column("experience_years", sa.Integer(), nullable=False),
        sa.Column("bio_en", sa.Text(), nullable=True),
        sa.Column("bio_hi", sa.Text(), nullable=True),
        sa.Column("photo_initials", sa.String(3), nullable=True),
        sa.Column("consultation_fee_inr", sa.Integer(), nullable=True),
        sa.Column("available_days", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("languages", sa.JSON(), server_default='["English","Hindi"]', nullable=False),
        sa.Column("rating", sa.Numeric(2, 1), server_default="4.5", nullable=False),
        sa.Column("total_reviews", sa.Integer(), server_default="0", nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_doctors_specialty_id", "doctors", ["specialty_id"])
    op.create_index("ix_doctors_hospital_id", "doctors", ["hospital_id"])

    # ── slots (declared before appointments to resolve circular FK) ───────
    op.create_table(
        "slots",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("doctor_id", _UUID, sa.ForeignKey("doctors.id"), nullable=False),
        sa.Column("date", sa.Date(), nullable=False),
        sa.Column("start_time", sa.Time(), nullable=False),
        sa.Column("end_time", sa.Time(), nullable=False),
        sa.Column("is_booked", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("appointment_id", _UUID, nullable=True),  # FK added after appointments
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_slots_doctor_id", "slots", ["doctor_id"])
    op.create_index("ix_slots_date", "slots", ["date"])

    # ── appointments ──────────────────────────────────────────────────────
    op.create_table(
        "appointments",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("patient_id", _UUID, sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("doctor_id", _UUID, sa.ForeignKey("doctors.id"), nullable=False),
        sa.Column("slot_id", _UUID, sa.ForeignKey("slots.id"), nullable=False),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=False),
        sa.Column("type", sa.String(20), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("chief_complaint", sa.Text(), nullable=True),
        sa.Column("notes", sa.Text(), nullable=True),
        sa.Column("appointment_date", sa.Date(), nullable=False),
        sa.Column("appointment_time", sa.Time(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_appointments_patient_id", "appointments", ["patient_id"])
    op.create_index("ix_appointments_doctor_id", "appointments", ["doctor_id"])
    op.create_index("ix_appointments_appointment_date", "appointments", ["appointment_date"])

    # ── vitals ────────────────────────────────────────────────────────────
    op.create_table(
        "vitals",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("patient_id", _UUID, sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("bp_systolic", sa.Integer(), nullable=True),
        sa.Column("bp_diastolic", sa.Integer(), nullable=True),
        sa.Column("blood_sugar", sa.Integer(), nullable=True),
        sa.Column("heart_rate", sa.Integer(), nullable=True),
        sa.Column("spo2", sa.Integer(), nullable=True),
        sa.Column("weight_kg", sa.Numeric(5, 2), nullable=True),
        sa.Column("recorded_by", sa.String(10), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_vitals_patient_id", "vitals", ["patient_id"])

    # ── medications ───────────────────────────────────────────────────────
    op.create_table(
        "medications",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("patient_id", _UUID, sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("prescribed_by", _UUID, sa.ForeignKey("doctors.id"), nullable=True),
        sa.Column("name", sa.String(), nullable=False),
        sa.Column("generic_name", sa.String(), nullable=True),
        sa.Column("dose", sa.String(), nullable=False),
        sa.Column("frequency", sa.String(), nullable=False),
        sa.Column("with_food", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("refill_due", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("prescribed_at", sa.Date(), nullable=False),
        sa.Column("valid_until", sa.Date(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_medications_patient_id", "medications", ["patient_id"])

    # ── health_records ────────────────────────────────────────────────────
    op.create_table(
        "health_records",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("patient_id", _UUID, sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("record_type", sa.String(20), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("description", sa.Text(), nullable=True),
        sa.Column("recorded_by", _UUID, sa.ForeignKey("doctors.id"), nullable=True),
        sa.Column("recorded_date", sa.Date(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_health_records_patient_id", "health_records", ["patient_id"])

    # ── reports ───────────────────────────────────────────────────────────
    op.create_table(
        "reports",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("patient_id", _UUID, sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("appointment_id", _UUID, sa.ForeignKey("appointments.id"), nullable=True),
        sa.Column("report_type", sa.String(), nullable=False),
        sa.Column("ordered_by", _UUID, sa.ForeignKey("doctors.id"), nullable=True),
        sa.Column("report_date", sa.Date(), nullable=False),
        sa.Column("status", sa.String(20), nullable=False),
        sa.Column("findings", sa.JSON(), nullable=True),
        sa.Column("summary_en", sa.Text(), nullable=True),
        sa.Column("summary_hi", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_reports_patient_id", "reports", ["patient_id"])

    # ── consents ──────────────────────────────────────────────────────────
    op.create_table(
        "consents",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("patient_id", _UUID, sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("purpose", sa.String(), nullable=False),
        sa.Column("version", sa.String(), nullable=False),
        sa.Column("granted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("withdrawn_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ip_address", sa.String(45), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_consents_patient_id", "consents", ["patient_id"])

    # ── audit_logs ────────────────────────────────────────────────────────
    op.create_table(
        "audit_logs",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("user_id", _UUID, nullable=True),
        sa.Column("action", sa.String(), nullable=False),
        sa.Column("resource_type", sa.String(), nullable=False),
        sa.Column("resource_id", _UUID, nullable=True),
        sa.Column("ip_address", sa.String(45), nullable=True),
        sa.Column("user_agent", sa.Text(), nullable=True),
        sa.Column("request_id", _UUID, nullable=True),
        sa.Column("timestamp", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("metadata", sa.JSON(), server_default="{}", nullable=False),
    )
    op.create_index("ix_audit_logs_user_id", "audit_logs", ["user_id"])
    op.create_index("ix_audit_logs_timestamp", "audit_logs", ["timestamp"])

    # ── operations_metrics ────────────────────────────────────────────────
    op.create_table(
        "operations_metrics",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=False),
        sa.Column("metric_type", sa.String(), nullable=False),
        sa.Column("value_current", sa.Numeric(), nullable=False),
        sa.Column("value_total", sa.Numeric(), nullable=True),
        sa.Column("unit", sa.String(), nullable=True),
        sa.Column("trend_direction", sa.String(10), server_default="stable", nullable=False),
        sa.Column("trend_value", sa.Numeric(), server_default="0", nullable=False),
        sa.Column("ai_note", sa.Text(), nullable=True),
        sa.Column("alert_level", sa.String(10), server_default="ok", nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("hospital_id", "metric_type", name="uq_operations_metrics_hospital_type"),
    )
    op.create_index("ix_operations_metrics_hospital_id", "operations_metrics", ["hospital_id"])
    op.create_index("ix_operations_metrics_metric_type", "operations_metrics", ["metric_type"])

    # ── department_loads ──────────────────────────────────────────────────
    op.create_table(
        "department_loads",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=False),
        sa.Column("department_name", sa.String(), nullable=False),
        sa.Column("load_percent", sa.Integer(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_department_loads_hospital_id", "department_loads", ["hospital_id"])

    # ── ai_alerts ─────────────────────────────────────────────────────────
    op.create_table(
        "ai_alerts",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=False),
        sa.Column("alert_level", sa.String(10), nullable=False),
        sa.Column("title", sa.String(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("action_required", sa.Text(), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("generated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_ai_alerts_hospital_id", "ai_alerts", ["hospital_id"])

    # ── soap_notes ────────────────────────────────────────────────────────
    op.create_table(
        "soap_notes",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("appointment_id", _UUID, sa.ForeignKey("appointments.id"), nullable=False),
        sa.Column("generated_by", sa.String(10), nullable=False),
        sa.Column("subjective", sa.Text(), nullable=True),
        sa.Column("objective", sa.Text(), nullable=True),
        sa.Column("assessment", sa.Text(), nullable=True),
        sa.Column("plan", sa.Text(), nullable=True),
        sa.Column("status", sa.String(20), server_default="draft", nullable=False),
        sa.Column("doctor_notes", sa.Text(), nullable=True),
        sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("approved_by", _UUID, sa.ForeignKey("doctors.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_soap_notes_appointment_id", "soap_notes", ["appointment_id"])

    # ── grievance_tickets ─────────────────────────────────────────────────
    op.create_table(
        "grievance_tickets",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("patient_id", _UUID, sa.ForeignKey("patients.id"), nullable=True),
        sa.Column("submitter_name", sa.String(), nullable=False),
        sa.Column("submitter_email", sa.String(), nullable=False),
        sa.Column("subject", sa.String(), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("status", sa.String(20), server_default="open", nullable=False),
        sa.Column("assigned_to", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )


def downgrade() -> None:
    op.drop_table("grievance_tickets")
    op.drop_table("soap_notes")
    op.drop_table("ai_alerts")
    op.drop_table("department_loads")
    op.drop_table("operations_metrics")
    op.drop_table("audit_logs")
    op.drop_table("consents")
    op.drop_table("reports")
    op.drop_table("health_records")
    op.drop_table("medications")
    op.drop_table("vitals")
    op.drop_table("appointments")
    op.drop_table("slots")
    op.drop_table("doctors")
    op.drop_table("patients")
    op.drop_table("hospitals")
    op.drop_table("specialties")
    op.drop_table("users")
