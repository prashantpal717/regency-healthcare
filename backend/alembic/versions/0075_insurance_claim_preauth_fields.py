"""insurance_claims preauth fields — TPA pre-auth capture (IPD portal Phase 3, D4).

The admit wizard's TPA pre-auth step (D4 — payer, policy/member ID, sum
insured, pre-auth no + approved amount + validity, document ref) needs three
fields `insurance_claims` doesn't have yet: an estimate of the cover
(`sum_insured_paise`), the pre-auth's expiry (`preauth_valid_until`), and a
reference to the uploaded supporting document. Per-TPA quirks still live in
`nhcx_payload` (E6 pattern) — these three are the generic common denominator.

Revision ID: 0075_insurance_claim_preauth_fields
Revises: 0074_discharge_workflows
"""

from __future__ import annotations

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0075_insurance_claim_preauth_fields"
down_revision: str | None = "0074_discharge_workflows"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "insurance_claims", sa.Column("sum_insured_paise", sa.Integer(), nullable=True)
    )
    op.add_column(
        "insurance_claims", sa.Column("preauth_valid_until", sa.Date(), nullable=True)
    )
    op.add_column(
        "insurance_claims", sa.Column("document_ref", sa.String(200), nullable=True)
    )


def downgrade() -> None:
    op.drop_column("insurance_claims", "document_ref")
    op.drop_column("insurance_claims", "preauth_valid_until")
    op.drop_column("insurance_claims", "sum_insured_paise")
