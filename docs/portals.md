# Active Portal Inventory — Regency Healthcare

This inventory lists the status, folder structure, and release state of all platform portals.

---

## Active Portals

| Portal | Status | Folder |
|---|---|---|
| Public marketing site         | ✅ Live | `frontend/app/(public)/` |
| Patient portal                | ✅ Live | `frontend/app/(portal)/portal/` |
| Caregiver subsystem (in patient portal) | ✅ Live | `frontend/app/(portal)/portal/caregiver/` |
| Doctor portal                 | ✅ Live | `frontend/app/(doctor)/doctor/` |
| Operations dashboard          | ✅ Live | `frontend/app/(admin)/operations/` |
| Pharmacy portal (MVP B1–B4)   | ✅ Live | `frontend/app/(admin)/pharmacy/` — main + `dispense/[id]` + `counter-display` (public) + `audit` |
| Patient pharmacy tracking     | ✅ Live | `frontend/app/(portal)/portal/pharmacy-orders/[id]/` |
| Nurse portal                  | 🟡 UI only (backend pending) | `frontend/app/(admin)/nurse/` |
| Admin / grievance / staff hub | ✅ Live | `frontend/app/(admin)/admin/`, `staff-portal/` |
| Employee portal               | ⬜ Planned | — |
| Lab & diagnostic portal       | ⬜ Planned | — |
| Inventory portal              | ⬜ Planned | — |
| Front-desk portal             | ⬜ Planned | — |
| Super-admin portal            | ⬜ Planned | — |
| Vendor / Supplier portal      | ⬜ Planned | — |
| Blood Bank portal             | ⬜ Planned | — |
| Analytics / BI Dashboard      | ⬜ Planned | — |
| CSSD portal                   | ⬜ Planned | — |
| Referral Management           | ⬜ Planned | — |
| Dietitian / Nutrition portal  | ⬜ Planned | — |
| Billing & Finance portal      | ⬜ Planned | — |
| Insurance / TPA portal        | ⬜ Planned | — |
| OT Management portal          | ⬜ Planned | — |

---

## Adding a planned portal
Run `/new-portal <name>` — it scaffolds the folder, local `CLAUDE.md`, layout, and sample page following all established conventions.
