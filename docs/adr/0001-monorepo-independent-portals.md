# ADR-0001: Monorepo of independently-deployable portals

- **Status:** Accepted
- **Date:** 2026-06-04 (back-filled)

## Context
The platform spans many audiences (public, patient, doctor, pharmacy,
front-desk, billing, lab, admin). They share types, auth, and a backend
but ship on different cadences.

## Decision
Keep one repository with a single FastAPI backend and a single Next.js
app whose route groups (`(public)`, `(portal)`, `(doctor)`, `(admin)`,
`(frontdesk)`, `(lab)`) are layout boundaries. Portals are documented as
"deployed independently in production".

## Consequences
- Shared `lib/api.ts` contract + Pydantic schemas prevent drift.
- Per-portal isolation is enforced by guards and scoped `CLAUDE.md`, not
  by separate repos. Enforced by: `frontend/ARCHITECTURE.md §1`, root
  `ARCHITECTURE.md` portal table.
