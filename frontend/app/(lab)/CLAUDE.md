# Lab & Pathology Portal — Claude Code Context

The `(lab)` route group — the staff-facing Lab & Pathology portal (L1).
Backend: `routers/lab_portal.py` (services `lab_order_service` +
`lab_result_service`). Design: [`docs/lab-pathology-portal-design.md`](../../../docs/lab-pathology-portal-design.md).

## Local Inventory

| Path | File | Guard | Backend | Status |
|---|---|---|---|---|
| `/lab`                          | `lab/page.tsx`                          | `admin` | `routers/lab_portal.py` | ✅ Live |
| `/lab/accession`                | `lab/accession/page.tsx`                | `admin` | `routers/lab_portal.py` | ✅ Live |
| `/lab/validations`              | `lab/validations/page.tsx`              | `admin` | `routers/lab_portal.py` | ✅ Live |
| `/lab/collection/[orderId]`     | `lab/collection/[orderId]/page.tsx`     | `admin` | `routers/lab_portal.py` | ✅ Live |
| `/lab/result-entry/[itemId]`    | `lab/result-entry/[itemId]/page.tsx`    | `admin` | `routers/lab_portal.py` | ✅ Live |
| `/lab/validate/[reportId]`      | `lab/validate/[reportId]/page.tsx`      | `admin` | `routers/lab_portal.py` | ✅ Live |
| `/lab/qc`                       | `lab/qc/page.tsx`                       | `admin` | `routers/lab_portal.py` (`/api/lab/qc/*`) | ✅ Live (L3-A: Levey-Jennings + Westgard) |
| `/lab/reagents`                 | `lab/reagents/page.tsx`                 | `admin` | `routers/lab_portal.py` (`/api/lab/reagents*`) | ✅ Live (L3-B: lot traceability + alerts) |
| `/lab/home-collections`         | `lab/home-collections/page.tsx`         | `admin` | `routers/lab_portal.py` (`/api/lab/home-collections`) | ✅ Live (L3-C: phlebotomy worklist) |
| `/lab/report/[reportId]`        | `lab/report/[reportId]/page.tsx`        | `admin` | `GET /api/lab/reports/{id}/validation` | ✅ Live (L3-D: NABL print layout) |
| `/lab/histopath`                | `lab/histopath/page.tsx`                | `admin` | `routers/lab_portal.py` (`/api/lab/histopath*`) | ✅ Live (L3-E: anatomic-pathology cases) |

L3-C also adds home-collection scheduling + referral/send-out on the order
workspace (`/lab/collection/[orderId]`).
| `/lab/audit`                    | `lab/audit/page.tsx`                    | `admin` | `routers/lab_portal.py` (`GET /api/lab/audit`) | ✅ Live |
| `/lab-display`                  | `lab-display/page.tsx`                  | **none (public)** | `GET /api/lab/display` | ✅ Live (L2-D, outside the guarded shell) |

L2 surfaces: analyzer simulator (order workspace), AI interpretation button
(validation canvas, `POST .../interpret`), KPI strip (`GET /api/lab/metrics`),
public status board (`/lab-display`).

Patient-facing live tracker: `components/patient/LabTracker.tsx` (mounted on
`/portal/reports`) polls `GET /api/lab-reports/patient/{id}/orders`.

## Local Invariants

1. **Guard Wrap:** The shell (`lab/layout.tsx`) wraps everything in
   `<AdminGuard allow={["admin"]} portal="lab">`. Dedicated lab roles
   (lab_tech / phlebotomist / pathologist) are a later auth slice — the
   backend already accepts the calls (`get_optional_user`) and attributes
   audit rows when a token is present.
2. **i18n Namespace:** All strings live under `t.lab.*` in both `en.ts`
   and `hi.ts` (key structures must stay identical).
3. **HITL gate:** Results are never auto-released — release happens only
   through the validation canvas (`/lab/validate/[reportId]`). The
   interpretation textarea is the human-in-the-loop edit surface.
4. **Polling:** Worklist + sign-out queue poll at 5 s (admin-portal
   live-queue convention).
5. **API:** All calls go through `labApi` in `lib/api.ts`; badge variants
   via `lib/lab/labStatus.ts`.

## When to update

Adding a new lab page → table above. Whole-portal status →
`docs/portals.md` + `docs/features_delivered.md` (when requested).
