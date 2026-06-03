"""Request schemas for the insurance/TPA claims surface (Epic E6).

Responses are dicts assembled by ``claim_service`` (money integer paise).
"""

from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, Field


class CreateClaimRequest(BaseModel):
    account_id: UUID
    payer_id: UUID
    policy_no: str | None = Field(None, max_length=60)
    member_id: str | None = Field(None, max_length=60)
    claimed_paise: int = Field(ge=0)
    copay_paise: int = Field(0, ge=0)


class ClaimTransitionRequest(BaseModel):
    action: str  # preauth | submit | query | approve | settle | deny
    note: str | None = Field(None, max_length=500)
    preauth_no: str | None = Field(None, max_length=60)
    payer_claim_no: str | None = Field(None, max_length=60)
    approved_paise: int | None = Field(None, ge=0)
    disallowed_paise: int | None = Field(None, ge=0)
    copay_paise: int | None = Field(None, ge=0)
    settled_paise: int | None = Field(None, ge=0)
