# ADR-0003: Human-in-the-loop gate on every AI mutation

- **Status:** Accepted
- **Date:** 2026-06-04 (back-filled)

## Context
Clinical and patient-facing AI (SOAP notes, e-prescriptions, discharge
summaries, health insights, lab interpretation) carries safety and DPDP
liability if persisted automatically.

## Decision
No LLM-generated mutation is auto-saved. Every AI output streams into an
explicit accept/reject surface (`<AIOutputReview>` on the frontend; lab
validation canvas for results) before it is persisted.

## Consequences
- Slightly more clicks for clinicians; full human accountability.
- Enforced by: root `CLAUDE.md` rule 2, `frontend/app/(doctor)/CLAUDE.md`,
  `frontend/app/(lab)/CLAUDE.md`, `backend/ARCHITECTURE.md §7`.
