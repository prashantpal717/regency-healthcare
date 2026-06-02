# Front Desk Portal — Claude Code Context (M19.10)

## Local Page Inventory

| Path | File | API | Status |
|---|---|---|---|
| `/frontdesk` | `frontdesk/page.tsx` | `frontDeskApi.today` | ✅ Phase B |
| `/frontdesk/patients` | `frontdesk/patients/page.tsx` | `frontDeskApi.{searchPatients,roster,registerPatient}` | ✅ Phase B |
| `/frontdesk/book` | `frontdesk/book/page.tsx` | `frontDeskApi.{bookOpd,bookSlot}` + `doctorsApi` + `sessionsApi` | ✅ Phase C |
| `/frontdesk/checkin` | `frontdesk/checkin/page.tsx` | `frontDeskApi.{checkinBoard,checkIn}` | ✅ Phase D |
| `/frontdesk/billing` | `frontdesk/billing/page.tsx` | `frontDeskApi.{billingBoard,collectFee,getInvoice}` | ✅ Phase E |
| `/frontdesk/enquiry` | `frontdesk/enquiry/page.tsx` | `doctorsApi` + `sessionsApi` | ✅ Phase F |

## Local Invariants

1. **Guard:** Every page inside this group inherits `FrontDeskGuard` from `(frontdesk)/frontdesk/layout.tsx`. Do not add a second guard.
2. **Roles:** `front_desk` and `admin`. Clinical roles (doctor/nurse/pharmacist) are intentionally blocked.
3. **Hospital scope:** Single hospital for MVP. The `FrontDeskHospitalProvider` context (`lib/frontdesk/hospital-context.tsx`, mounted in the shell layout) exposes `useFrontDeskHospital().hospitalId`, which drives every `hospital_id` query param. Not a global Zustand slice — scoped to this route group.
4. **Override authority:** Reception may call `frontDeskApi.bookOpd` / `bookSlot` with `is_walk_in: true` — bypasses the booking guard (cap + no-show + overlap); a genuine clash returns `overlap_warning: true`, surfaced as a soft confirm, not a block.
5. **i18n:** All strings under `t.frontDesk.*` (en + hi parity).
6. **No clinical data:** Do not read/render SOAP notes, prescriptions, or lab reports.
