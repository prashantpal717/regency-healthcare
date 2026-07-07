# Domain: Front Desk

Reception operations (M19.10): today dashboard, patient register/search,
OPD/Teleconsult booking with walk-in override, check-in board, fee
collection, enquiry — plus IPD admissions desk pages.

| Layer | Owns |
|---|---|
| Router | `front_desk.py` |
| Service | `front_desk_service.py` |
| Frontend | `frontend/app/(frontdesk)/**` (see its `CLAUDE.md`) |
| API client | `frontDeskApi` |

**Key contracts**
- Roles `front_desk` + `admin` only; clinical roles intentionally blocked;
  no clinical data (SOAP/Rx/labs) rendered.
- Walk-in override: `is_walk_in: true` bypasses the booking guard; a
  genuine clash returns `overlap_warning: true` (soft confirm, not a block).
- Hospital scope via `useFrontDeskHospital().hospitalId` context — not a
  global Zustand slice.

**Deep docs:** [`frontend/app/(frontdesk)/CLAUDE.md`](../../frontend/app/(frontdesk)/CLAUDE.md) ·
booking model [`docs/dual-mode-scheduling-design.md`](../dual-mode-scheduling-design.md).
