---
paths:
  - "backend/app/routers/**"
  - "backend/app/services/**"
  - "frontend/app/(portal)/**"
---

<!-- Owner: prashant · Added 2026-07-07 (doc-architecture refactor, ADR 0008).
     Single source for the caregiver "acting-for" pattern — do not restate it
     in scoped CLAUDE.md files. -->

# Caregiver "acting-for" context (cross-cutting)

A caregiver acts for a dependent via the `X-Acting-For` header — never a URL
change. The server validates it against an active caregiver relationship.

- **Backend:** patient endpoints under `/api/patients/me/*` resolve the patient
  via `Depends(get_active_patient_id)` — never read JWT claims directly.
- **Audit:** every mutation on a dependent's data goes through
  `caregiver_service.write_audit()` (separate `caregiver_audit_log` table,
  DPDP §8(6) fields). Log UUIDs only, never PII.
- **Frontend:** every `useQuery` that depends on patient context includes
  `acting ?? "self"` in its key: `["portal", "<resource>", acting ?? "self"]`
  (where `acting = activeDependentId`). Missing this serves one patient's
  cached data to another.
- **Models:** `Patient.user_id` must remain nullable (dependents have no login).

Decision record: [`docs/adr/0005-caregiver-acting-for-header.md`](../../docs/adr/0005-caregiver-acting-for-header.md)
