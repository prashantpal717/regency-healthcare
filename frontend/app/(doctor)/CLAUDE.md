# Doctor Portal — Claude Code Context

Refer to the `document-fullstack-codebase` skill (`references/frontend-standards.md`) for detailed DoctorGuard configuration details, SOAP voice-dictation integrations, and SSE streaming handlers.

## Local Inventory

| Path | File | Status |
|---|---|---|
| `/doctor/dashboard`             | `doctor/dashboard/page.tsx`             | ✅ |
| `/doctor/queue`                 | `doctor/queue/page.tsx`                 | ✅ |
| `/doctor/queue/today`           | `doctor/queue/today/page.tsx`           | ✅ (M19.9-P2C live OPD token queue) |
| `/doctor/patients/[id]`         | `doctor/patients/[id]/page.tsx`         | ✅ |
| `/doctor/prescriptions/[id]`    | `doctor/prescriptions/[id]/page.tsx`    | ✅ |
| `/doctor/prescriptions/[id]/print` | `.../print/page.tsx`                 | ✅ |
| `/doctor/ipd`                   | `doctor/ipd/page.tsx`                   | ✅ |
| `/doctor/ipd/[admissionId]`     | `doctor/ipd/[admissionId]/page.tsx`     | ✅ |
| `/doctor/schedule`              | `doctor/schedule/page.tsx`              | ✅ |

## Local Invariants

1. **Guard Wrap:** Every doctor portal page must wrap in `<DoctorGuard>` or sit inside `DoctorShell`.
2. **AI Streams (HITL):** All AI-generated outputs (SOAP, briefs, drug checks, summaries) must stream into `<AIOutputReview>`. No AI content is saved until the doctor explicitly accepts it.
3. **Notes Lifecycle:** Signed SOAP notes are immutable. Future edits must use `NoteAmendModal` to write separate amendment rows.
4. **i18n Namespace:** Place strings inside `t.doctor.*` in both English and Hindi.

## When to update

Adding a new page → list it above + in [`frontend/ARCHITECTURE.md §8`](../../ARCHITECTURE.md#8-doctor-portal--feature-map).
