# ADR-0005: Caregiver context via `X-Acting-For` + cache-key suffix

- **Status:** Accepted
- **Date:** 2026-06-04 (back-filled)

## Context
One account can manage multiple dependents. PHI access for a dependent
must be authorised without changing every `/me/*` URL shape, and the
frontend must never show one profile's data under another.

## Decision
Carry the active dependent as an `X-Acting-For: <patient_uuid>` request
header, validated server-side against an active relationship
(`get_active_patient_id`). On the frontend, every patient-context query
key ends with `acting ?? "self"` so each profile gets its own cache slot.

## Consequences
- No URL churn; server-side authorisation on every access.
- The cache-key suffix is mandatory and review-enforced (no lint rule) —
  omitting it caused the May-26 data-leak bug class.
- Enforced by: `backend/ARCHITECTURE.md §3,§11`,
  `frontend/app/(portal)/CLAUDE.md`, `docs/domains/patient.md`.
