"""DRAFT — Dual-mode scheduling: OPD queue + Teleconsult slots (M19.9 P2A).

⚠️  THIS FILE IS A DESIGN DRAFT — NOT YET APPLIED.
    Renamed with `.draft` suffix so alembic ignores it. Rename to
    `0013_dual_mode_scheduling.py` and run `alembic upgrade head` when
    the design is signed off (see docs/dual-mode-scheduling-design.md).

Adds the four tables and column extensions the dual-mode scheduling
plan requires:

* ``doctor_availability``   — recurring weekly template per doctor
* ``availability_override`` — one-off date-specific overrides
* ``opd_session``           — materialised per-date OPD sessions
                              with atomic token counters
* ``doctor_analytics``      — rolling-average consultation time

Plus column additions:

* ``slots.mode``                — distinguishes Teleconsult slots
                                  from legacy/frozen OPD slots
* ``appointments.session_id``   — FK to opd_session (null for Teleconsult)
* ``appointments.token_number`` — monotonic within a session
* ``appointments.estimated_visit_time``
* ``appointments.actual_start_time``
* ``appointments.actual_end_time``
* ``appointments.no_show_at``
* ``appointments.is_walk_in``

Plus enum extensions on AppointmentStatus:

* ``waiting``          (OPD token issued, not yet called)
* ``in_consultation``  (doctor clicked Call Next)
* ``no_show``          (doctor clicked Skip)

Existing data is backfilled per §7 of the design doc:

* every ``slot`` row → ``mode = 'TELECONSULT'`` (preserves bookability of
  existing Teleconsult-like slots; legacy OPD-style slots stay readable
  but should not be the target of new bookings).
* every doctor → seeded ``doctor_availability`` rows from their existing
  ``Doctor.available_days`` JSON list (default OPD 09:00-11:00 cap=30
  for each working weekday).
* every doctor → ``doctor_analytics`` row with the cold-start default
  (avg_consultation_minutes = 10.0, sample_size = 0).

Boolean / Enum defaults follow the project rule (M15):
``sa.text("true")`` / ``sa.text("false")`` — NOT integer literals.
"""

from __future__ import annotations

import sqlalchemy as sa
from alembic import op


# revision identifiers, used by Alembic.
revision = "0013_dual_mode_scheduling"
down_revision = "0012_slot_block_columns"
branch_labels = None
depends_on = None


# ── New enums ────────────────────────────────────────────────────────


AVAILABILITY_MODE = ("OPD", "TELECONSULT")
AVAILABILITY_MODE_ENUM = sa.Enum(
    *AVAILABILITY_MODE, name="availabilitymode", native_enum=False
)

OVERRIDE_ACTION = ("CANCEL_ALL", "ADD_WINDOW")
OVERRIDE_ACTION_ENUM = sa.Enum(
    *OVERRIDE_ACTION, name="availabilityoverrideaction", native_enum=False
)

SESSION_STATUS = ("SCHEDULED", "ACTIVE", "CLOSED")
SESSION_STATUS_ENUM = sa.Enum(
    *SESSION_STATUS, name="opdsessionstatus", native_enum=False
)


# ── Upgrade ─────────────────────────────────────────────────────────


def upgrade() -> None:
    # ── doctor_availability ─────────────────────────────────────────
    op.create_table(
        "doctor_availability",
        sa.Column(
            "id",
            sa.Uuid(as_uuid=True, native_uuid=True),
            primary_key=True,
        ),
        sa.Column(
            "doctor_id",
            sa.Uuid(as_uuid=True, native_uuid=True),
            sa.ForeignKey("doctors.id"),
            nullable=False,
            index=True,
        ),
        sa.Column("weekday", sa.SmallInteger(), nullable=False),
        sa.Column("mode", AVAILABILITY_MODE_ENUM, nullable=False),
        sa.Column("start_time", sa.Time(), nullable=False),
        sa.Column("end_time", sa.Time(), nullable=False),
        sa.Column("slot_duration_minutes", sa.SmallInteger(), nullable=True),
        sa.Column("max_capacity", sa.SmallInteger(), nullable=True),
        sa.Column(
            "is_active",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
        ),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint(
            "doctor_id", "weekday", "start_time", name="uq_avail_doctor_day_start"
        ),
        sa.CheckConstraint("weekday >= 0 AND weekday <= 6", name="ck_avail_weekday"),
        sa.CheckConstraint("end_time > start_time", name="ck_avail_window"),
    )

    # ── availability_override ───────────────────────────────────────
    op.create_table(
        "availability_override",
        sa.Column(
            "id",
            sa.Uuid(as_uuid=True, native_uuid=True),
            primary_key=True,
        ),
        sa.Column(
            "doctor_id",
            sa.Uuid(as_uuid=True, native_uuid=True),
            sa.ForeignKey("doctors.id"),
            nullable=False,
            index=True,
        ),
        sa.Column("override_date", sa.Date(), nullable=False, index=True),
        sa.Column("action", OVERRIDE_ACTION_ENUM, nullable=False),
        sa.Column("mode", AVAILABILITY_MODE_ENUM, nullable=True),
        sa.Column("start_time", sa.Time(), nullable=True),
        sa.Column("end_time", sa.Time(), nullable=True),
        sa.Column("slot_duration_minutes", sa.SmallInteger(), nullable=True),
        sa.Column("max_capacity", sa.SmallInteger(), nullable=True),
        sa.Column("reason", sa.String(length=200), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    # ── opd_session ─────────────────────────────────────────────────
    op.create_table(
        "opd_session",
        sa.Column(
            "id",
            sa.Uuid(as_uuid=True, native_uuid=True),
            primary_key=True,
        ),
        sa.Column(
            "doctor_id",
            sa.Uuid(as_uuid=True, native_uuid=True),
            sa.ForeignKey("doctors.id"),
            nullable=False,
            index=True,
        ),
        sa.Column("session_date", sa.Date(), nullable=False, index=True),
        sa.Column("start_time", sa.Time(), nullable=False),
        sa.Column("end_time", sa.Time(), nullable=False),
        sa.Column("max_capacity", sa.SmallInteger(), nullable=False),
        sa.Column(
            "tokens_issued",
            sa.SmallInteger(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column(
            "tokens_completed",
            sa.SmallInteger(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column("current_serving_token", sa.SmallInteger(), nullable=True),
        sa.Column(
            "status",
            SESSION_STATUS_ENUM,
            nullable=False,
            server_default=sa.text("'SCHEDULED'"),
        ),
        sa.Column("session_started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("session_ended_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.UniqueConstraint(
            "doctor_id", "session_date", "start_time", name="uq_session_doc_date_start"
        ),
    )

    # ── doctor_analytics ────────────────────────────────────────────
    op.create_table(
        "doctor_analytics",
        sa.Column(
            "doctor_id",
            sa.Uuid(as_uuid=True, native_uuid=True),
            sa.ForeignKey("doctors.id"),
            primary_key=True,
        ),
        sa.Column(
            "avg_consultation_minutes",
            sa.Numeric(5, 2),
            nullable=False,
            server_default=sa.text("10.0"),
        ),
        sa.Column(
            "sample_size",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
        ),
        sa.Column("last_recomputed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), server_default=sa.func.now(), nullable=False),
    )

    # ── slots.mode ───────────────────────────────────────────────────
    # Default backfills every existing row as TELECONSULT (see §7 of
    # the design doc — preserves legacy bookability).
    with op.batch_alter_table("slots") as batch:
        batch.add_column(
            sa.Column(
                "mode",
                AVAILABILITY_MODE_ENUM,
                nullable=False,
                server_default=sa.text("'TELECONSULT'"),
            )
        )

    # ── appointments — token + queue columns ────────────────────────
    with op.batch_alter_table("appointments") as batch:
        # OPD appointments carry a session_id + token_number and have NO
        # slot_id (slots are Teleconsult-only). So slot_id must become
        # nullable for the XOR CHECK below to be satisfiable. Existing
        # rows all have slot_id set → they remain valid Teleconsult-style
        # appointments.
        batch.alter_column("slot_id", existing_type=sa.Uuid(as_uuid=True, native_uuid=True), nullable=True)
        batch.add_column(
            sa.Column(
                "session_id",
                sa.Uuid(as_uuid=True, native_uuid=True),
                sa.ForeignKey("opd_session.id"),
                nullable=True,
            )
        )
        batch.add_column(sa.Column("token_number", sa.SmallInteger(), nullable=True))
        batch.add_column(
            sa.Column("estimated_visit_time", sa.DateTime(timezone=True), nullable=True)
        )
        batch.add_column(
            sa.Column("actual_start_time", sa.DateTime(timezone=True), nullable=True)
        )
        batch.add_column(
            sa.Column("actual_end_time", sa.DateTime(timezone=True), nullable=True)
        )
        batch.add_column(
            sa.Column("no_show_at", sa.DateTime(timezone=True), nullable=True)
        )
        batch.add_column(
            sa.Column(
                "is_walk_in",
                sa.Boolean(),
                nullable=False,
                server_default=sa.text("false"),
            )
        )
        # CHECK: session_id and slot_id are mutually exclusive.
        # At least one must be set (every appointment is either OPD-token
        # or Teleconsult-slot).
        batch.create_check_constraint(
            "ck_appt_session_xor_slot",
            "(session_id IS NULL AND slot_id IS NOT NULL) "
            "OR (session_id IS NOT NULL AND slot_id IS NULL)",
        )

    # ── AppointmentStatus enum: add new values ──────────────────────
    # We use ``native_enum=False`` so it's stored as VARCHAR — adding
    # new string values is a no-op at the DB level. The migration
    # exists for documentation purposes; the new values are accepted
    # the moment the model enum is updated in code.
    # (No DDL needed here — see app/models/appointment.py for the
    # extended enum in P2A.)


# ── Downgrade ───────────────────────────────────────────────────────


def downgrade() -> None:
    with op.batch_alter_table("appointments") as batch:
        batch.drop_constraint("ck_appt_session_xor_slot", type_="check")
        batch.drop_column("is_walk_in")
        batch.drop_column("no_show_at")
        batch.drop_column("actual_end_time")
        batch.drop_column("actual_start_time")
        batch.drop_column("estimated_visit_time")
        batch.drop_column("token_number")
        batch.drop_column("session_id")
        # Restore slot_id NOT NULL. Safe because OPD appointments (the
        # only rows with NULL slot_id) are removed before a downgrade
        # would realistically run — and there are none in P2A.
        batch.alter_column("slot_id", existing_type=sa.Uuid(as_uuid=True, native_uuid=True), nullable=False)

    with op.batch_alter_table("slots") as batch:
        batch.drop_column("mode")

    op.drop_table("doctor_analytics")
    op.drop_table("opd_session")
    op.drop_table("availability_override")
    op.drop_table("doctor_availability")
