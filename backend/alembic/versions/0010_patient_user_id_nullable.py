"""Make patients.user_id nullable + backfill dependent rows.

Revision ID: 0010_patient_user_id_nullable
Revises: 0009_caregiver_tables
Create Date: 2026-05-26 09:30:00.000000

Why
---
Before the caregiver subsystem, every Patient was a self-managed account
holder, so ``patients.user_id`` was 1:1 with ``users.id`` and enforced
NOT NULL. Once caregivers can add dependents — minors, elders without a
phone, anyone who isn't going to log in themselves — that constraint
breaks down. A dependent Patient row exists for clinical record-keeping
but doesn't own an account.

``caregiver_service.add_dependent`` originally worked around this by
reusing the caregiver's User row when the dependent's phone matched.
That caused two Patient rows to share one user_id, which in turn
crashed every auth lookup (``select(Patient).where(user_id=…)
.scalar_one_or_none()`` → ``MultipleResultsFound``). The fix is twofold:

  1. Schema — allow ``user_id`` to be NULL (this migration).
  2. Service — never share a User row across self-Patient + dependent.
     See ``caregiver_service.add_dependent`` for the prevention side.
  3. Backfill — for every Patient referenced as a dependent in
     ``caregiver_relationships``, clear ``user_id`` so the OTP-verify /
     refresh / register paths' "oldest patient wins" tiebreaker
     consistently returns the self-Patient.

Existing rows
-------------
Pure self-Patients keep their ``user_id`` set. Only dependents that
were created BEFORE the bugfix get their ``user_id`` nulled.
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op


revision: str = "0010_patient_user_id_nullable"
down_revision: Union[str, None] = "0009_caregiver_tables"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    # SQLite needs batch mode for ALTER COLUMN.
    with op.batch_alter_table("patients") as batch:
        batch.alter_column("user_id", existing_type=sa.Uuid(), nullable=True)

    # Backfill — null out the user_id for any Patient that's recorded as
    # a dependent_patient_id in caregiver_relationships. Safe to run on a
    # fresh DB (the subquery is just empty).
    op.execute(
        """
        UPDATE patients
        SET user_id = NULL
        WHERE id IN (
            SELECT dependent_patient_id FROM caregiver_relationships
        )
        """
    )


def downgrade() -> None:
    # Downgrade re-tightens the NOT NULL. This would fail if any
    # dependent rows are still NULL — operator should restore data first.
    with op.batch_alter_table("patients") as batch:
        batch.alter_column("user_id", existing_type=sa.Uuid(), nullable=False)
