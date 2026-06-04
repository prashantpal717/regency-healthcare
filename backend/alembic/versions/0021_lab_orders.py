"""Lab & Pathology portal L1 — test catalogue, orders, specimens, worklists.

Revision ID: 0021_lab_orders
Revises: 0020_insurance_claims
Create Date: 2026-06-03 19:00:00.000000

What this migration does
------------------------
Adds the data foundation for the Lab & Pathology portal (phase L1 — the
order→collect→accession→result→validate→release loop):

New tables
~~~~~~~~~~
- ``test_catalog``     — master of orderable tests / panels (LOINC, ranges,
                          critical thresholds, TAT, billing tariff bridge)
- ``test_panel_items`` — panel → component-test mapping
- ``lab_orders``       — order header (patient × doctor × hospital × priority)
- ``lab_order_items``  — one ordered test; carries the SLA / TAT clock
- ``lab_specimens``    — barcode + accession chain-of-custody
- ``lab_worklists``    — department / analyzer work queues

Schema changes
~~~~~~~~~~~~~~
- ``lab_reports`` — adds the lab-portal linkage columns (order id, accession,
  pathologist sign-out, TAT, autoverify / ai-enriched flags, amendment trail).
  All nullable / defaulted so existing seeded reports stay valid and the
  patient-read contract is unchanged.

Portable types only — runs identically on Postgres (prod) and SQLite (tests).
Boolean defaults use ``sa.text("true")`` / ``sa.text("false")``; enum columns
are stored as VARCHAR (models use ``native_enum=False``).
"""
from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "0021_lab_orders"
down_revision: Union[str, None] = "0020_insurance_claims"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


# Portable UUID type — matches every other migration in this project.
_UUID = sa.Uuid(as_uuid=True, native_uuid=True)


def upgrade() -> None:
    # ── test_catalog ──────────────────────────────────────────────────────
    op.create_table(
        "test_catalog",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("code", sa.String(40), nullable=False),
        sa.Column("loinc_code", sa.String(20), nullable=True),
        sa.Column("name_en", sa.String(200), nullable=False),
        sa.Column("name_hi", sa.String(200), nullable=True),
        sa.Column("department", sa.String(20), nullable=False),
        sa.Column("specimen_type", sa.String(60), nullable=True),
        sa.Column("container_type", sa.String(60), nullable=True),
        sa.Column("method", sa.String(120), nullable=True),
        sa.Column("unit", sa.String(30), nullable=True),
        sa.Column("reference_ranges", sa.JSON(), server_default="[]", nullable=False),
        sa.Column("critical_low", sa.Float(), nullable=True),
        sa.Column("critical_high", sa.Float(), nullable=True),
        sa.Column("tat_minutes", sa.Integer(), server_default="120", nullable=False),
        sa.Column("tariff_id", _UUID, sa.ForeignKey("tariffs.id"), nullable=True),
        sa.Column("is_panel", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("requires_fasting", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("notes_en", sa.Text(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("code", name="uq_test_catalog_code"),
    )
    op.create_index("ix_test_catalog_code", "test_catalog", ["code"])
    op.create_index("ix_test_catalog_name_en", "test_catalog", ["name_en"])
    op.create_index("ix_test_catalog_department", "test_catalog", ["department"])

    # ── test_panel_items ──────────────────────────────────────────────────
    op.create_table(
        "test_panel_items",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("panel_id", _UUID, sa.ForeignKey("test_catalog.id"), nullable=False),
        sa.Column("component_id", _UUID, sa.ForeignKey("test_catalog.id"), nullable=False),
        sa.Column("sort_order", sa.Integer(), server_default="0", nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("panel_id", "component_id", name="uq_test_panel_items_pair"),
    )
    op.create_index("ix_test_panel_items_panel_id", "test_panel_items", ["panel_id"])
    op.create_index("ix_test_panel_items_component_id", "test_panel_items", ["component_id"])

    # ── lab_orders ────────────────────────────────────────────────────────
    op.create_table(
        "lab_orders",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("patient_id", _UUID, sa.ForeignKey("patients.id"), nullable=False),
        sa.Column("encounter_id", _UUID, sa.ForeignKey("encounters.id"), nullable=True),
        sa.Column("ordered_by", _UUID, sa.ForeignKey("doctors.id"), nullable=True),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=True),
        sa.Column("account_id", _UUID, sa.ForeignKey("billing_accounts.id"), nullable=True),
        sa.Column("priority", sa.String(10), server_default="routine", nullable=False),
        sa.Column("status", sa.String(20), server_default="ordered", nullable=False),
        sa.Column("clinical_notes", sa.Text(), nullable=True),
        sa.Column("fasting_confirmed", sa.Boolean(), server_default=sa.text("false"), nullable=False),
        sa.Column("created_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_lab_orders_patient_id", "lab_orders", ["patient_id"])
    op.create_index("ix_lab_orders_hospital_id", "lab_orders", ["hospital_id"])
    op.create_index("ix_lab_orders_priority", "lab_orders", ["priority"])
    op.create_index("ix_lab_orders_status", "lab_orders", ["status"])

    # ── lab_order_items ───────────────────────────────────────────────────
    op.create_table(
        "lab_order_items",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("order_id", _UUID, sa.ForeignKey("lab_orders.id"), nullable=False),
        sa.Column("test_id", _UUID, sa.ForeignKey("test_catalog.id"), nullable=False),
        sa.Column("status", sa.String(20), server_default="ordered", nullable=False),
        sa.Column("sla_target_seconds", sa.Integer(), server_default="7200", nullable=False),
        sa.Column("queued_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("result_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("validated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("released_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("tat_seconds", sa.Integer(), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )
    op.create_index("ix_lab_order_items_order_id", "lab_order_items", ["order_id"])
    op.create_index("ix_lab_order_items_test_id", "lab_order_items", ["test_id"])
    op.create_index("ix_lab_order_items_status", "lab_order_items", ["status"])

    # ── lab_specimens ─────────────────────────────────────────────────────
    op.create_table(
        "lab_specimens",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("order_id", _UUID, sa.ForeignKey("lab_orders.id"), nullable=False),
        sa.Column("barcode", sa.String(64), nullable=False),
        sa.Column("accession_number", sa.String(40), nullable=True),
        sa.Column("container_type", sa.String(60), nullable=True),
        sa.Column("collection_site", sa.String(120), nullable=True),
        sa.Column("collected_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("collected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("received_by", _UUID, sa.ForeignKey("users.id"), nullable=True),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(20), server_default="ordered", nullable=False),
        sa.Column("rejection_reason", sa.String(20), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint("barcode", name="uq_lab_specimens_barcode"),
        sa.UniqueConstraint("accession_number", name="uq_lab_specimens_accession"),
    )
    op.create_index("ix_lab_specimens_order_id", "lab_specimens", ["order_id"])
    op.create_index("ix_lab_specimens_barcode", "lab_specimens", ["barcode"])
    op.create_index("ix_lab_specimens_status", "lab_specimens", ["status"])

    # ── lab_worklists ─────────────────────────────────────────────────────
    op.create_table(
        "lab_worklists",
        sa.Column("id", _UUID, primary_key=True),
        sa.Column("hospital_id", _UUID, sa.ForeignKey("hospitals.id"), nullable=False),
        sa.Column("department", sa.String(20), nullable=False),
        sa.Column("analyzer_name", sa.String(120), nullable=True),
        sa.Column("label_en", sa.String(80), nullable=False),
        sa.Column("label_hi", sa.String(80), nullable=True),
        sa.Column("is_active", sa.Boolean(), server_default=sa.text("true"), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint(
            "hospital_id", "department", "analyzer_name",
            name="uq_lab_worklists_hospital_dept_analyzer",
        ),
    )
    op.create_index("ix_lab_worklists_hospital_id", "lab_worklists", ["hospital_id"])
    op.create_index("ix_lab_worklists_department", "lab_worklists", ["department"])

    # ── lab_reports — alter (add lab-portal linkage columns) ──────────────
    # FK columns are added plain then bound with a named create_foreign_key:
    # SQLite batch mode rejects unnamed inline FK constraints.
    with op.batch_alter_table("lab_reports") as batch:
        batch.add_column(sa.Column("lab_order_id", _UUID, nullable=True))
        batch.add_column(sa.Column("accession_number", sa.String(40), nullable=True))
        batch.add_column(sa.Column("validated_by", _UUID, nullable=True))
        batch.add_column(sa.Column("validated_at", sa.DateTime(timezone=True), nullable=True))
        batch.add_column(sa.Column("tat_seconds", sa.Integer(), nullable=True))
        batch.add_column(sa.Column("autoverified", sa.Boolean(), server_default=sa.text("false"), nullable=False))
        batch.add_column(sa.Column("ai_enriched", sa.Boolean(), server_default=sa.text("false"), nullable=False))
        batch.add_column(sa.Column("amended", sa.Boolean(), server_default=sa.text("false"), nullable=False))
        batch.add_column(sa.Column("amendment_reason", sa.Text(), nullable=True))
        batch.add_column(sa.Column("amended_by", _UUID, nullable=True))
        batch.add_column(sa.Column("amended_at", sa.DateTime(timezone=True), nullable=True))
        batch.create_foreign_key(
            "fk_lab_reports_lab_order_id", "lab_orders", ["lab_order_id"], ["id"]
        )
        batch.create_foreign_key(
            "fk_lab_reports_validated_by", "doctors", ["validated_by"], ["id"]
        )
        batch.create_foreign_key(
            "fk_lab_reports_amended_by", "doctors", ["amended_by"], ["id"]
        )


def downgrade() -> None:
    with op.batch_alter_table("lab_reports") as batch:
        batch.drop_constraint("fk_lab_reports_amended_by", type_="foreignkey")
        batch.drop_constraint("fk_lab_reports_validated_by", type_="foreignkey")
        batch.drop_constraint("fk_lab_reports_lab_order_id", type_="foreignkey")
        for col in (
            "amended_at",
            "amended_by",
            "amendment_reason",
            "amended",
            "ai_enriched",
            "autoverified",
            "tat_seconds",
            "validated_at",
            "validated_by",
            "accession_number",
            "lab_order_id",
        ):
            batch.drop_column(col)

    op.drop_table("lab_worklists")
    op.drop_table("lab_specimens")
    op.drop_table("lab_order_items")
    op.drop_table("lab_orders")
    op.drop_table("test_panel_items")
    op.drop_table("test_catalog")
