# Inventory Portal — Claude Code Context

General (non-drug) hospital supply chain: item master, store hierarchy,
batch-level stock, and (later phases) GRN, indents/transfers, purchase
orders, vendors, compliance registers, and analytics. **Drug stock stays
owned by the Pharmacy portal** — never read/write `drug_master` or
`inventory_batches` from here.

Backend: `backend/app/routers/inventory_portal.py` ·
`services/inventory_portal_service.py` · `models/inventory_portal.py`
(tables `inventory_items`, `inventory_stores`, `inventory_supply_batches`).

## Local Inventory

| Path | File | Guard | Backend | Status |
|---|---|---|---|---|
| `/inventory`          | `page.tsx`          | `inventory_manager, store_keeper, procurement_officer, admin` | `routers/inventory_portal.py` | ✅ Live (Phase 1 — KPI dashboard + at-risk zone) |
| `/inventory/items`    | `items/page.tsx`    | `inventory_manager, store_keeper, procurement_officer, admin` | `routers/inventory_portal.py` | ✅ Live (Phase 1 — item master + create) |
| `/inventory/vendors`  | `vendors/page.tsx`  | `inventory_manager, store_keeper, procurement_officer, admin` | `routers/inventory_portal.py` | ✅ Live (Phase 2 — vendor master + create) |
| `/inventory/receive`  | `receive/page.tsx`  | `inventory_manager, store_keeper, procurement_officer, admin` | `routers/inventory_portal.py` | ✅ Live (Phase 2 — goods receipt: scan-to-fill GRN + history) |
| `/inventory/indents`  | `indents/page.tsx`  | `inventory_manager, store_keeper, procurement_officer, admin` | `routers/inventory_portal.py` | ✅ Live (Phase 3 — requisitions: raise/approve/issue FEFO transfer) |
| `/inventory/counts`   | `counts/page.tsx` · `counts/[id]/page.tsx` | `inventory_manager, store_keeper, procurement_officer, admin` | `routers/inventory_portal.py` | ✅ Live (Phase 3 — cycle counts: open/enter/complete) |
| `/inventory/requisitions`     | `requisitions/page.tsx`     | `inventory_manager, store_keeper, procurement_officer, admin` | `routers/inventory_portal.py` | ✅ Live (Phase 4 — requisitions: raise/approve/convert→PO) |
| `/inventory/purchase-orders`  | `purchase-orders/page.tsx`  | `inventory_manager, store_keeper, procurement_officer, admin` | `routers/inventory_portal.py` | ✅ Live (Phase 4 — POs: reorder-suggest/create/approve/send; receive via GRN po_id) |
| `/inventory/returns`          | `returns/page.tsx`          | `inventory_manager, store_keeper, procurement_officer, admin` | `routers/inventory_portal.py` | ✅ Live (Phase 4 — vendor returns / debit notes) |
| `/inventory/expiry`           | `expiry/page.tsx`           | `inventory_manager, store_keeper, procurement_officer, admin` | `routers/inventory_portal.py` | ✅ Live (Phase 5 — tiered expiry report 90/30/7) |
| `/inventory/recalls`          | `recalls/page.tsx`          | `inventory_manager, store_keeper, procurement_officer, admin` | `routers/inventory_portal.py` | ✅ Live (Phase 5 — recall + batch trace + quarantine) |
| `/inventory/cold-chain`       | `cold-chain/page.tsx`       | `inventory_manager, store_keeper, procurement_officer, admin` | `routers/inventory_portal.py` | ✅ Live (Phase 5 — excursion register, auto-quarantine) |
| `/inventory/controlled`       | `controlled/page.tsx`       | `inventory_manager, store_keeper, procurement_officer, admin` | `routers/inventory_portal.py` | ✅ Live (Phase 5 — controlled-substance register) |
| `/inventory/analytics`        | `analytics/page.tsx`        | `inventory_manager, store_keeper, procurement_officer, admin` | `routers/inventory_portal.py` | ✅ Live (Phase 6 — analytics, digest, CSV exports) |
| `/inventory/forecasts`        | `forecasts/page.tsx`        | `inventory_manager, store_keeper, procurement_officer, admin` | `routers/inventory_portal.py` | ✅ Live (Phase 6 — AI demand forecast, HITL) |

## Local Invariants

1. **Guard Wrap:** every page wraps in `<AdminGuard allow={[...]}>` with the
   inventory roles + `admin`. Pass `portal="inventory"`.
2. **i18n Namespace:** strings live under `t.inventory.*` in **both**
   `en.ts` and `hi.ts` (parity is enforced).
3. **Query keys:** `["inventory", <resource>, ...params]` so a single
   `invalidateQueries({ queryKey: ["inventory"] })` refreshes the portal.
4. **Polling:** dashboard summary + alerts poll at 60s (admin convention).
5. **Money:** all amounts are integer **paise**; render with `formatINR`.
6. **Separation of duties** (Phase 4+): receiving ≠ PO approval ≠ payment.
   `store_keeper` receives/issues/counts; `procurement_officer` raises/
   approves POs + manages vendors; `inventory_manager` oversees.

## Roadmap (phase by phase)

- **P1 (done):** item master · stores · batch stock visibility · dashboard.
- **P2 (done):** vendor master · GRN receiving (scan-to-fill via GS1 parse,
  batch/expiry capture, batch top-up) · receiving history.
- **P3 (done):** indents (raise→approve→issue) · FEFO inter-store transfer
  (batch identity preserved) · cycle counting (snapshot→count→adjust). SoD:
  approver ≠ raiser enforced server-side.
- **P4 (done):** reorder suggestions (open-PO suppression) · requisition
  (raise→approve→convert) · purchase order (create/approve/send, SoD) ·
  receive-against-PO (GRN ``po_id`` bumps received qty + status) · vendor
  returns (FEFO decrement, debit note).
- **P5 (done):** tiered expiry report (90/30/7) · recall (quarantine matching
  batches + trace locations/GRN provenance) · cold-chain excursion register
  (auto-quarantine, release/discard) · controlled-substance register
  (Sch. H1/X & NDPS movement ledger).
- **P6 (done):** analytics dashboard (value-by-category · ABC · fast/slow
  movers) · daily at-risk digest · CSV report exports (valuation, expiry) ·
  **AI demand-forecast (HITL)** — statistical reorder suggestions + LLM
  briefing; accept raises a draft requisition, never auto-orders.

**All six phases delivered.** Remaining ideas (not scheduled): barcode/label
printing, offline PWA scanning, real notification-channel dispatch
(SMS/WhatsApp) via the platform notification layer, ABDM/UDI hooks.
