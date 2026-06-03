# Billing & Payments Portal — Analysis & Design

> **Status:** Analysis + design proposal. Awaiting review / implementation green-light.
> **Author:** Platform engineering (design pass, 2026-06-03).
> **Scope:** The financial backbone of the Regency Healthcare Hospital SaaS — end-to-end
> billing, revenue cycle management (RCM), payments, insurance/TPA, corporate billing,
> refunds, reconciliation, collections, and financial reporting.
> **Companion docs:** [`ARCHITECTURE.md`](../ARCHITECTURE.md) · [`docs/database_schema.md`](./database_schema.md) ·
> [`docs/dual-mode-scheduling-design.md`](./dual-mode-scheduling-design.md) (format precedent).

This document is intentionally **analysis-first**. No code is proposed for merge here —
it is the brief that an implementation epic is cut from. It maps the ecosystem as it
exists today, benchmarks the market, and proposes an architecture, feature set, roles,
schema, integrations, UX strategy, screens, and a phased roadmap.

---

## 0. Executive summary

Regency already has **billing primitives** — an `Invoice` / `InvoiceLineItem` / `Payment`
trio, a patient-facing read-only billing view, a front-desk consultation-fee collector,
and a pharmacy auto-invoice generator. What it does **not** have is a **billing system**:
there is no charge/tariff master, no IPD/package billing, no insurance or TPA claim
lifecycle, no corporate billing, no refunds/credit notes, no advances/deposits, no
payment gateway, no reconciliation, no accounts-receivable/collections, no GST tax
invoice, and no financial reporting. Money is also represented **inconsistently** (invoices
store rupees as `Float`; pharmacy stores `mrp_paise` as `Integer`) — a correctness bug that
must be resolved before anything financial is built on top.

The recommendation is a dedicated **Billing & Payments portal** (`(billing)` route group +
`/api/billing-portal/*` and an expanded `/api/billing/*` surface) that becomes the single
charge-capture and settlement hub. It absorbs the scattered invoice-writing logic behind
one **billing service layer**, adds the missing revenue-cycle stages, and integrates with
every existing module (front desk, doctor/OPD, IPD, pharmacy, lab) as **charge sources**.
It is built so a hospital can run its complete financial operation without external billing
or payment software — while staying multi-tenant-ready for the SaaS roadmap.

**Top three things to fix before building features:** (1) money as integer **paise**
everywhere; (2) a **charge/tariff master** as the single source of truth for prices; (3) an
explicit **billing-account / bill** aggregate above the current per-invoice model so IPD
and multi-encounter episodes can accrue charges over days.

---

## 1. Repository & documentation analysis

### 1.1 Platform stack (confirmed from code)

| Layer | Tech | Notes for billing |
|---|---|---|
| Backend | FastAPI · SQLAlchemy 2 async · Alembic · Pydantic 2 · structlog | Routers are transport-only; business logic in `services/`; domain errors map to HTTP. |
| Data | PostgreSQL 16 (prod) / SQLite (dev) · Redis · Meilisearch | Portable types only (`sa.Uuid`, `sa.JSON`, `sa.String`, `sa.Float`, `sa.Integer`). Migrations head = **0015**. |
| Frontend | Next.js 14 App Router · TS · Tailwind · shadcn/ui · TanStack Query · Zustand · MSW | Route groups are layout boundaries; each portal has its own shell + guard. |
| Auth | JWT HS256 · staff username+password · patient mobile+OTP · `X-Acting-For` caregiver header | `UserRole` enum drives guards. |
| Cross-cutting | `AuditMiddleware` + `audit_logs`, DPDP consent capture, i18n en/hi parity | Every financial mutation must audit; every user-facing string needs en+hi. |

### 1.2 Delivered portals (the ecosystem billing must serve)

| Portal | Billing-relevant behaviour today |
|---|---|
| **Patient portal** (`(portal)`) | Read-only: invoice list, invoice detail (line items + payments), summary (billed/paid/outstanding). Dashboard shows "pending bills". Pharmacy-order tracking shows an invoice when ready. |
| **Doctor / OPD** (`(doctor)`) | Generates clinical work (encounters, prescriptions, IPD admissions, discharge) that **should** generate charges — but does not emit billing events today. Consultation fee lives on `Doctor.consultation_fee_inr`. |
| **Pharmacy** (`(admin)/pharmacy`) | On dispense `complete`, `_generate_invoice` builds an `Invoice` + line items from prescription items × `drug_master.mrp_paise` + per-drug GST + a senior/employee discount **stub**. Auto-token + auto-invoice. |
| **Front Desk** (`(frontdesk)`, M19.10) | `billing_board` (today's billable appointments) + `collect_fee` (idempotent consultation-fee → **paid** invoice + payment + receipt) + printable invoice overlay. Cash/card/UPI only; single consultation line. |
| **Operations / Admin** | KPI dashboard (no financial KPIs). Grievance, staff hub. |
| **Lab, Nurse, Inventory** | Lab produces reportable work (chargeable), no billing hooks. Nurse UI-only. Inventory feeds pharmacy cost. |

### 1.3 Existing billing data model (the foundation to extend, not replace)

From `backend/app/models/invoice.py` (+ migrations 0002, 0015):

```
Invoice(id, patient_id, encounter_id?, appointment_id?, hospital_id?,
        status[unpaid|partial|paid], subtotal, discount, tax, total,
        amount_paid, due_date?, invoice_date, invoice_number? UNIQUE,
        created_by?)
InvoiceLineItem(id, invoice_id, description, description_hi?,
        category[consultation|lab|pharmacy|procedure|room|other],
        quantity, unit_price, total)
Payment(id, invoice_id, amount, method[cash|card|upi|insurance],
        reference_no?, receipt_no?, recorded_by?, paid_at)
```

Three independent code paths currently write `Invoice` rows:
`front_desk_service.collect_fee`, `pharmacy_service._generate_invoice`, and the seed
scripts. The patient/billing router (`/api/billing/*`) is **read-only** and — notably —
carries **no auth dependency** on its routes (any caller can read any patient's invoices by
id). That is a security gap to close in the same epic.

### 1.4 What the docs say vs. what the code says

The `docs/` set is **stale**: `database_schema.md` and `api_reference.md` stop at migration
0011 and don't mention the front-desk billing endpoints, the `appointment_id` invoice
column (0015), or migrations 0012–0014 (slot blocks, dual-mode scheduling, appointment
check-in). `portals.md` lists "Billing & Finance portal" and "Insurance / TPA portal" as
**planned**. Any billing epic should also refresh these docs (via `/doc-feature`).

---

## 2. How billing flows across the ecosystem today (and where it breaks)

### 2.1 The one flow that actually works end-to-end

```
Patient books OPD ─▶ Front desk check-in ─▶ Front desk "Collect fee"
        │                                          │
        ▼                                          ▼
  Appointment row                    Invoice(status=paid, 1 line: consultation)
                                     + Payment(cash|card|upi) + receipt_no
                                          │
                                          ▼
                              Patient portal shows the invoice (read-only)
```

This is clean but **only covers the consultation fee** — a single line, paid immediately,
no partial payment, no tax, no discount approval, no refund path.

### 2.2 The pharmacy flow (parallel, not unified)

```
Dispense complete ─▶ _generate_invoice ─▶ Invoice + line items (drug × mrp_paise + GST)
                                          ↳ stored, surfaced on patient tracking screen
```

Pharmacy money is **integer paise**; front-desk/patient money is **float rupees**. The two
invoice writers disagree on units. Summaries that `sum(inv.total)` mix both.

### 2.3 The flows that don't exist (the gap surface)

- **OPD beyond the consultation fee** — procedures, injections, dressings, consumables.
- **IPD / admission billing** — bed/room charges per day, nursing, OT, ICU, doctor visits,
  investigations, pharmacy-to-bed, packages — accrued over a multi-day stay, with
  **advance/deposit** collection and a **final bill** at discharge. There is no "bill that
  accrues over time" concept — `Invoice` is a point-in-time document.
- **Lab billing** — lab reports exist; orders don't create charges.
- **Packages / bundles** — maternity, surgery, health-check packages with fixed price and
  inclusions/exclusions.
- **Insurance & TPA** — eligibility, pre-authorisation, cashless claim, co-pay, claim
  submission/tracking, settlement, short-payment/denial handling. `PaymentMethod.insurance`
  exists as an enum value with no machinery behind it.
- **Corporate / panel billing** — empanelled employers, monthly statements, credit terms.
- **Government schemes** — Ayushman Bharat PM-JAY / state schemes with package rates.
- **Refunds & credit notes**, **discounts with approval limits**, **write-offs**.
- **Payments online** — no gateway; everything is recorded as already-collected cash/card.
- **Reconciliation** — gateway settlement vs. recorded payments; cashier shift/day close.
- **Accounts receivable / collections** — aging, follow-up, dunning.
- **Financial reporting** — daily collection, revenue by department/payer/doctor, GST
  output register, refund register, outstanding/AR aging.
- **GST tax invoice** — compliant invoice numbering series, HSN/SAC, CGST/SGST split,
  e-invoice (IRN) for turnover > ₹5 cr.

---

## 3. Industry benchmarking

Research focused on (a) global RCM/EHR-billing leaders, (b) Indian HIS billing modules
(the closest functional peers for GST/TPA/PM-JAY), and (c) payment/claims infrastructure.

### 3.1 Global RCM / hospital-billing leaders — what "best in class" looks like

| System | Billing strengths worth emulating |
|---|---|
| **Epic Resolute** (Hospital + Professional Billing) | Single-billing-office, charge router from clinical events, claim scrubbing, contract/expected-reimbursement modelling, self-pay estimates, work queues. |
| **Oracle Health (Cerner) Revenue Cycle** | Integrated eligibility, charge capture from orders, denial work queues. |
| **athenahealth / NextGen / AdvancedMD / Tebra** | Rules-engine **claim scrubbing** (first-pass yield ~98%), eligibility checks, patient-pay estimates, payment plans, online patient pay. |
| Cross-cutting 2026 themes | **AI denial prevention** (root-cause patterns by payer/code), automated coding/charge capture, real-time eligibility, **patient cost estimates + price transparency**, automated payment posting & reconciliation, HIPAA-grade audit. U.S. denials cost hospitals an estimated **$262B/yr** — first-pass yield is the headline KPI. |

**Takeaways for us:** charge capture must be **event-driven from the clinical modules**;
claims need a **scrubbing/validation engine** and **denial work queues**; patients expect
**upfront estimates** and **online self-pay**; finance expects **automated posting +
reconciliation**.

### 3.2 Indian HIS billing modules — the directly comparable peers

| System | Relevant features |
|---|---|
| **KareXpert** | Cloud HIMS, 60+ modules, unified IPD admission-to-discharge billing, TPA management, mobile-first. |
| **Insta HMS (Practo), Napier HIS, Attune, Medinlocation, Birlamedisoft, Nutryah** | Unified billing across OPD/IPD/pharmacy/lab/procedures/packages, **automated charge capture**, **TPA & insurance claim management**, GST-compliant invoicing, real-time revenue visibility, tariff/rate-plan masters per payer. |
| GST reality | OPD vs IPD vs pharmacy vs diagnostics each have **different GST treatment** (healthcare services are largely exempt; pharmacy retail and some non-clinical items are taxable). **E-invoicing mandatory above ₹5 cr turnover.** A billing system must support exempt + taxable lines on one bill and a compliant numbering series. |

**Takeaways for us:** Indian peers converge on **one tariff master with payer-specific rate
plans**, **a single bill spanning all service lines**, **TPA/cashless claim tracking**, and
**GST-aware invoicing** with mixed exempt/taxable lines.

### 3.3 Payments & claims infrastructure (India)

| Capability | Market state (2026) | Implication |
|---|---|---|
| **Payment gateway** | Razorpay / Cashfree / PayU dominate; UPI is the default rail. Cashfree noted for lowest domestic fee + best **payout/split** API; Razorpay strong on **Subscriptions + UPI Autopay** + automated daily **reconciliation** dashboards. | Integrate **one gateway behind an adapter interface** (don't hard-couple). Use payment **links** for collect-from-patient + webhook-driven posting + settlement reconciliation. |
| **UPI Autopay (UPI 2.0)** | RBI-approved recurring mandate; 2026 split-tier limits (₹15k standard, up to ₹1L for insurance/MF/cards). | Enables **patient payment plans / instalments** for large self-pay bills. |
| **NHCX (National Health Claims Exchange)** | NHA + IRDAI digital exchange connecting providers, insurers, scheme administrators to standardise cashless claims. | Design the claims module against an **NHCX-compatible** claim object so future cashless automation is a connector, not a rebuild. |
| **PM-JAY / Ayushman Bharat** | ₹5L/family/yr cover, **fixed package rates**, empanelled-hospital claim portal. | Model **government scheme** as a payer type with **package-rate tariffs** + claim export. |
| **GST e-invoice (IRN)** | Mandatory > ₹5 cr turnover. | Tax-invoice series + IRN/QR fields on the invoice object (connector to IRP). |

### 3.4 Feature comparison — market baseline vs. Regency today

| Capability | Market baseline | Regency today | Gap |
|---|---|---|---|
| Unified bill (OPD/IPD/pharmacy/lab/procedure/package) | ✅ | OPD consult + pharmacy only, as separate invoices | **Large** |
| Tariff / rate-plan master | ✅ | Per-doctor fee + drug MRP only | **Large** |
| IPD running bill + advances + final settlement | ✅ | ✗ | **Large** |
| Insurance / TPA cashless + claims | ✅ | enum value only | **Large** |
| Corporate / panel billing | ✅ | ✗ | **Large** |
| Govt scheme (PM-JAY) packages | ✅ (India) | ✗ | **Medium** |
| Discounts with approval limits | ✅ | stub | **Medium** |
| Refunds / credit notes / write-offs | ✅ | ✗ | **Large** |
| Online payment + gateway + links | ✅ | ✗ | **Large** |
| Reconciliation + cashier day-close | ✅ | ✗ | **Large** |
| AR / collections / aging | ✅ | ✗ | **Medium** |
| GST tax invoice + e-invoice | ✅ (India) | float totals, no HSN/CGST-SGST | **Large** |
| Patient cost estimate / price transparency | ✅ | ✗ | **Medium** |
| Financial dashboards & reports | ✅ | ✗ | **Large** |
| Audit trail on financial mutations | ✅ | partial (middleware exists) | **Small** |

---

## 4. Gap analysis summary (current ecosystem vs. requirements)

**Foundational (must fix first — they block everything else):**

1. **Money units.** Standardise on **integer paise** (`*_paise`) across all financial
   columns. Migrate `Invoice`/`InvoiceLineItem`/`Payment` floats → paise. Never `Float` for
   money. (Pharmacy already uses paise — align everyone to it.)
2. **Charge/tariff master.** A single priced catalogue of every billable service
   (consultation, procedure, bed/day, OT, investigation, package, consumable) with
   payer-specific rate plans + GST/HSN metadata.
3. **Bill aggregate above Invoice.** A `BillingAccount` (per visit/episode) that accrues
   charges over time and supports advances; the GST `Invoice`/receipt becomes a document
   issued *from* an account, not the accrual container itself.
4. **One billing service layer.** Funnel front-desk, pharmacy, lab, OPD, IPD charge-writes
   through `billing_service` so there is a single source of truth and audit point. Secure
   the `/api/billing/*` read endpoints (currently unauthenticated).

**Capability gaps (the portal's feature backlog):** IPD running bills, packages, insurance/
TPA claims, corporate billing, govt schemes, discounts-with-approval, refunds/credit notes,
online payments + gateway adapter, reconciliation + day-close, AR/collections, GST tax
invoice/e-invoice, cost estimates, and financial reporting.

**Platform gap (SaaS):** "multi-tenant" is currently **multi-facility within one org**
(`hospital_id` FKs, no tenant entity). True multi-tenant SaaS needs a tenant/org boundary,
per-tenant numbering series, per-tenant tariff/config, and row-level scoping. See §6.4.

---

## 5. Recommended portal architecture

### 5.1 Shape — a dedicated portal + a consolidated billing core

```
                       ┌──────────────────────────────────────────────┐
   Clinical/ops modules│  CHARGE SOURCES (emit billable events)        │
   (existing)          │  Front Desk · OPD/Doctor · IPD · Pharmacy · Lab│
                       └───────────────┬──────────────────────────────┘
                                       │  charge events (service layer call)
                                       ▼
              ┌────────────────────────────────────────────────────────┐
              │  BILLING CORE  (backend/app/services/billing/*)          │
              │  • Tariff/rate-plan resolver  • BillingAccount accrual   │
              │  • Invoice + GST doc engine   • Payment + refund ledger  │
              │  • Discount/approval engine   • Insurance/claim engine   │
              │  • Payment-gateway adapter    • Reconciliation + day-close│
              │  • AR/collections             • Financial reporting      │
              └───────────────┬───────────────────────┬─────────────────┘
                              │                        │
        ┌─────────────────────┘                        └───────────────────┐
        ▼                                                                   ▼
  BILLING PORTAL  (frontend/(billing)/*)                         External connectors
  Billing execs · Cashier · Finance · Admin · Mgmt              Gateway · NHCX/TPA · GST IRP
        ▲
        │ (read views reused)
  Patient portal (self-pay + estimates) · Front Desk (quick collect) · Corporate portal (Phase 2)
```

**Why a dedicated portal (not just expand front desk):** billing executives, cashiers, and
finance are a distinct role set with workflows (claims, refunds approval, day-close, AR
follow-up, reporting) that don't belong in reception's quick-collect surface. Front desk
keeps its fast "collect consultation fee" path but now calls the shared billing core.

### 5.2 Backend module layout (follows existing conventions)

```
backend/app/
  models/billing/         tariff.py, billing_account.py, invoice.py (extend),
                          payment.py (extend), refund.py, claim.py, payer.py,
                          discount.py, package.py, reconciliation.py
  schemas/billing/        pydantic request/response per domain
  services/billing/       tariff_service, account_service, invoice_service,
                          payment_service, refund_service, claim_service,
                          discount_service, reconciliation_service, ar_service,
                          report_service, gateway/  (adapter + razorpay/cashfree impls)
  routers/                billing_portal.py  (staff-facing, role-gated)
                          billing.py         (patient read — secured + extended)
```

Services stay **vendor-agnostic** (no FastAPI imports, raise domain errors). The gateway
**adapter interface** means Razorpay/Cashfree/PayU are swappable and offline-stubbable
(mirrors how AI clients have a `DemoClient` fallback).

### 5.3 Frontend layout

A new `(billing)` route group with its own shell + `BillingGuard` (roles: `billing_exec`,
`cashier`, `finance`, `admin`). Pages under `/billing/*`. Reuse `shadcn/ui` primitives and
the established TanStack-Query + Zustand + i18n patterns. Scaffold with `/new-portal billing`.

### 5.4 Charge-capture pattern (the integration backbone)

Each clinical/ops module, at the right lifecycle point, calls
`billing_service.post_charge(account, tariff_item, qty, context)` rather than writing
`Invoice` rows directly. Examples: front-desk check-in → consultation charge; pharmacy
`complete` → drug charges; lab order release → investigation charges; IPD daily sweep →
bed/nursing charges; discharge → finalise account → tax invoice. This **inverts** today's
"each module writes its own invoice" into "modules emit charges; billing owns documents."

---

## 6. Data model & integration recommendations

### 6.1 New / changed tables (all portable types; money in **paise**)

| Table | Purpose | Key columns |
|---|---|---|
| `tariffs` | Priced catalogue of billable services | `code UNIQUE`, `name_en/hi`, `category`(enum incl. bed/ot/investigation/consumable/package), `base_price_paise`, `hsn_sac`, `gst_rate`, `is_taxable`, `is_active` |
| `rate_plans` / `tariff_rates` | Payer-specific pricing (self-pay, each TPA, corporate, PM-JAY) | `rate_plan_id`, `tariff_id`, `price_paise`, `effective_from/to` |
| `payers` | Self-pay / insurer / TPA / corporate / govt scheme | `type` enum, `name`, `rate_plan_id?`, `credit_terms`, `contact` |
| `billing_accounts` | Accrual container per visit/episode (OPD visit or IPD admission) | `patient_id`, `encounter_id?`, `admission_id?`, `hospital_id`, `payer_id`, `status`(open/finalised/closed), `advance_paise`, `accrued_paise`, `est_paise` |
| `charges` | One posted charge line (pre-invoice) | `account_id`, `tariff_id`, `source`(frontdesk/pharmacy/lab/opd/ipd), `qty`, `unit_price_paise`, `gst_paise`, `total_paise`, `posted_by`, `posted_at`, `reversed_by?` |
| `invoices` *(extend)* | GST document issued from an account | + `account_id`, `payer_id`, `invoice_series`, `tax_invoice_no`, `irn?`, `cgst_paise`, `sgst_paise`, `igst_paise`; **money → paise**; `status` += `draft/void/refunded` |
| `payments` *(extend)* | Receipts incl. gateway + advances | + `account_id`, `txn_type`(payment/advance/refund), `gateway`, `gateway_txn_id`, `status`(pending/success/failed), `reconciled_at`; method enum += `netbanking/wallet/cheque/corporate_credit` |
| `refunds` | Refund + credit-note ledger | `invoice_id?`, `account_id`, `amount_paise`, `reason`, `mode`, `approved_by`, `status` |
| `discounts` | Applied discounts w/ approval trail | `account_id` or `charge_id`, `type`(pct/flat/scheme), `amount_paise`, `reason`, `requested_by`, `approved_by`, `approval_tier` |
| `packages` / `package_items` | Bundled fixed-price offerings | inclusions, exclusions, `package_price_paise` |
| `insurance_claims` | Cashless + reimbursement lifecycle | `account_id`, `payer_id`, `policy_no`, `preauth_no`, `claim_no`, `status`(eligibility→preauth→submitted→queried→approved→settled→denied), `approved_paise`, `settled_paise`, `disallowed_paise`, NHCX-compatible payload JSON |
| `reconciliation_batches` / `cashier_sessions` | Day-close + gateway settlement matching | opening/closing float, totals by mode, variance, `closed_by` |

`audit_logs` (existing) records every financial mutation. No new audit table needed.

### 6.2 Money rule (hard invariant)

> **All monetary values are integer paise (`*_paise`).** Never `Float`. Format to rupees at
> the UI edge only. This includes the migration of the existing `Invoice`/`Payment` floats.

### 6.3 Integration points (who calls billing, when)

| Source | Trigger | Billing action |
|---|---|---|
| Front Desk | check-in / collect | open account (if none) → post consultation charge → collect payment/advance |
| OPD / Doctor | procedure ordered, encounter complete | post procedure/consumable charges to account |
| Pharmacy | dispense `complete` | post drug charges to account (replace direct `_generate_invoice`) |
| Lab | order placed / report released | post investigation charges |
| IPD | admission, daily sweep, discharge | open admission account → accrue bed/nursing/OT → finalise → tax invoice |
| Insurance/TPA | admission with policy | eligibility → preauth → claim; account payer = TPA, co-pay split |
| Patient portal | self-pay | view estimate, pay via gateway link, download GST invoice |

### 6.4 Multi-tenant SaaS readiness

Introduce a `tenant_id` (organisation) above `hospital_id`, with: per-tenant invoice
**numbering series**, per-tenant tariff/rate-plan/config, per-tenant gateway credentials
(secrets via env/secret store, never DB plaintext), and **row-level tenant scoping** in
every billing query. For MVP this can default to a single seeded tenant (Regency) so the
schema is tenant-ready without paying full isolation cost on day one.

---

## 7. User roles & workflow mapping

New `UserRole` values (stored as VARCHAR via `native_enum=False`, so no enum migration):
`billing_exec`, `cashier`, `finance`, plus reuse `admin` (super) and a read-only
`management` role.

| Role | Owns | Key workflows |
|---|---|---|
| **Front desk** (exists) | Quick consultation-fee collection, advances | Collect fee, take IPD advance, print receipt |
| **Cashier** | Counter collections, day-close | Collect against any bill, refunds (within limit), **shift/day reconciliation** |
| **Billing executive** | Bill assembly, claims, discounts | Build IPD final bill, apply package, raise/submit **TPA claim**, request discount approval, generate GST invoice |
| **Finance team** | AR, reconciliation, approvals | Gateway/bank **reconciliation**, **AR aging & collections**, approve refunds/discounts above tier, write-offs |
| **Hospital admin** | Config + oversight | Tariff/rate-plan/payer config, approval limits, corporate empanelment |
| **Management** (read-only) | Insight | Financial dashboards, revenue by dept/payer/doctor, collection trends |
| **Patient / caregiver** | Self-pay | View estimate/bill, pay online, download invoice, set up instalments |
| **Corporate sponsor** (Phase 2) | Panel billing | Monthly statements, approve employee bills |

**Approval matrix (discounts/refunds):** tiered limits — cashier ≤ X, billing exec ≤ Y,
finance ≤ Z, admin unlimited. Every override audited (mirrors pharmacy's HITL/override
pattern and the root "never auto-save" discipline).

---

## 8. UI/UX strategy & design system

**Principles:** speed (keyboard-first, minimal clicks for high-frequency actions),
clarity (always show payable/paid/balance), resilience under load (works fast during peak
OPD), low training cost (consistent with existing portals).

- **Design system:** reuse the existing `shadcn/ui` primitives + Tailwind tokens; do **not**
  introduce a second UI kit. Add billing-specific composites (amount input in paise, payer
  selector, claim-status stepper, bill summary panel) as shared components.
- **Money input/display:** a single `<MoneyInput>` (stores paise) + `formatINR()` util used
  everywhere; tabular-nums for alignment (front-desk billing already does this).
- **Workflow density:** counter screens optimise for one-hand keyboard flow — search →
  enter amount → pick method → Enter to collect → auto-print. Aim for ≤ 3 interactions to
  collect a routine payment.
- **Status-first layouts:** every bill/claim screen leads with a status chip + balance, so
  staff orient instantly during high volume.
- **i18n:** all strings under `t.billing.*` in both `en.ts` and `hi.ts` (parity enforced).
- **Print:** reuse the front-desk scoped-print pattern (`@media print` visibility scoping)
  for invoices/receipts; extend to GST tax invoice + claim forms.
- **Benchmarks borrowed:** fintech-style payment flows (clear amount, method chips,
  one-tap confirm), ERP-style work queues (claims/AR as filterable, bulk-actionable lists),
  and price-transparency cards (patient estimates) from leading RCM products.

---

## 9. Screen-by-screen breakdown

**Billing portal (`/billing/*`):**

1. **Dashboard** — today's collection by mode, outstanding/AR, pending claims, refunds
   awaiting approval, cashier sessions open. KPI tiles + alerts (reuses operations-dashboard
   shape).
2. **Bills / Accounts** — searchable list of billing accounts (open/finalised), filters by
   payer/ward/status; row → account detail.
3. **Account / Bill detail** — patient header, payer, accrued charges grouped by source,
   advances, balance; actions: add charge, apply package, apply discount (→ approval),
   collect payment, generate GST invoice, refund.
4. **Counter collection** — fast keyboard-first collect (search bill → amount → method →
   confirm → print). Cashier-optimised.
5. **IPD billing** — running bill per admission, daily charge sweep view, advance/deposit
   tracker, **provisional vs final** bill, discharge settlement.
6. **Packages** — manage bundles; apply to an account with inclusion/exclusion handling.
7. **Insurance / TPA claims** — claim work queue + claim detail with status stepper
   (eligibility → preauth → submitted → query → approved → settled/denied), document
   attachments, co-pay split, NHCX-ready payload.
8. **Corporate billing** (Phase 2) — empanelled employers, credit accounts, monthly
   statements.
9. **Refunds & credit notes** — request → approval → disbursement ledger.
10. **Reconciliation / Day-close** — cashier shift close, gateway settlement matching,
    variance report.
11. **AR / Collections** — aging buckets, follow-up queue, dunning actions.
12. **Reports** — daily collection, revenue by department/doctor/payer, GST output register,
    refund register, AR aging, claim realisation; export CSV/PDF.
13. **Tariff & config** (admin) — tariff master, rate plans, payers, approval limits,
    numbering series, gateway settings.

**Patient portal additions:** cost **estimate** card, **pay online** (gateway link),
download **GST invoice**, set up **instalment/UPI-autopay** plan.

**Front desk:** keep quick-collect; add **IPD advance** collection.

---

## 10. Feature list with priorities

> **Scope note (locked 2026-06-03):** MVP is expanded to **push into IPD + TPA claims**
> (epics E1–E6). The lists below keep the original phase labels for traceability, but
> **Phase 1 (MVP) now also includes IPD running bills + packages (was Phase 2) and TPA
> cashless claims (was Phase 2)**. Online payments (Razorpay), AR/collections, reporting,
> corporate + PM-JAY connectors move to the immediate **next** phase. See §11/§12.

### MVP (Phase 1) — make it a real bill, securely, with correct money
- Money → **paise** migration + `formatINR` edge formatting (foundational).
- **Tariff master** + self-pay rate plan + GST/HSN metadata.
- **BillingAccount + charges** accrual aggregate; **consolidated `billing_service`**;
  reroute front-desk + pharmacy charge-writes through it.
- **Secure** existing `/api/billing/*` reads (auth + ownership/role).
- **Multi-service invoice** (OPD consult + procedures + pharmacy + lab on one bill) with
  partial payments and GST split.
- **Counter collection** + receipt; **discounts with approval tiers**;
  **refunds/credit notes** (basic).
- **Billing portal shell** + dashboard + bills list + account detail + day-close (basic).
- New roles: `cashier`, `billing_exec`, `finance`.

### Phase 2 — revenue cycle depth
- **IPD running bill** + advances + discharge final settlement + bed/OT/nursing tariffs.
- **Packages** (surgery/maternity/health-check).
- **Insurance/TPA claims** lifecycle (eligibility → preauth → claim → settlement), co-pay.
- **Online payments**: gateway adapter (Razorpay/Cashfree) + payment links + webhook
  posting + **reconciliation**.
- **AR / collections** + aging + dunning.
- **Financial reports** suite + management dashboards.
- Patient **estimates** + online self-pay + GST invoice download.

### Future enhancements
- **Corporate/panel billing** + monthly statements.
- **PM-JAY / govt scheme** package billing + claim export; **NHCX** connector.
- **GST e-invoice (IRN/QR)** connector for > ₹5 cr turnover.
- **UPI-Autopay instalment plans** for large self-pay bills.
- **AI**: denial-prediction & claim scrubbing, charge-capture leakage detection, payment
  propensity — reusing the platform's pluggable-LLM pattern.
- Full **multi-tenant** isolation (per-tenant series/config/gateway/row-scoping) + a GL/
  accounting export (Tally/ERP).

---

## 11. Implementation roadmap, dependencies & risks

### 11.1 Sequenced epics (each is a mergeable slice)

| Order | Epic | Depends on | Output |
|---|---|---|---|
| E1 | **Money-to-paise migration** + `formatINR` | — | All financial columns integer paise; tests green on SQLite+PG. |
| E2 | **Tariff master + rate plans + payers** | E1 | Priced catalogue + self-pay plan; admin config screen. |
| E3 | **BillingAccount + charges + consolidated `billing_service`** | E1,E2 | Accrual aggregate; front-desk + pharmacy reroute through service; secured reads. |
| E4 | **Billing portal shell + counter collection + multi-service invoice + discounts/refunds** | E3 | Staff billing surface, GST invoice, day-close basic. |
| E5 | **IPD billing + packages** *(in MVP)* | E3,E4 | Running bills, advances, discharge settlement. |
| E6 | **Insurance/TPA cashless claims** *(in MVP)* | E4,E5 | Claim lifecycle (eligibility→preauth→claim→settle) + co-pay. |
| E7 | **Online payments + Razorpay adapter + reconciliation** | E4 | Adapter interface + Razorpay impl (links, webhooks, UPI Autopay) + settlement matching. |
| E8 | **AR/collections + reports + dashboards** | E4–E7 | Finance + management surfaces. |
| E9 | **Corporate / panel billing** | E4,E6 | Empanelled employers, credit accounts, monthly statements. |
| E10 | **PM-JAY / govt scheme packages + NHCX connector** | E6 | Package-rate billing + claim export. |
| E11+ | GST e-invoice (IRN) · full multi-tenant isolation · GL/Tally export · AI (denial prediction, charge-leakage) | E2–E8 | Future enhancements. |

> **MVP boundary = E1–E6.** E7+ is the immediate next phase. `tenant_id` columns are added
> in E1 (single seeded tenant; full isolation deferred to E11). Razorpay is the first
> concrete gateway behind the E7 adapter.

### 11.2 Key dependencies
- **Dual-mode scheduling / OPD sessions** (migrations 0012–0014) already provide the
  appointment/encounter anchors billing attaches to.
- **Pharmacy paise** model is the reference unit; its `_generate_invoice` must be refactored
  to call the shared service (don't break dispensing).
- **Doctor `consultation_fee_inr`** becomes a tariff seed, not the source of truth.
- Docs (`database_schema.md`, `api_reference.md`, `portals.md`) need refreshing in step.

### 11.3 Risks & mitigations

| Risk | Impact | Mitigation |
|---|---|---|
| **Float→paise migration on live invoices** | Data corruption / rounding | One-shot migration with `round(x*100)`; reconciliation test asserting totals preserved; do it first, in isolation. |
| **Two invoice writers diverge mid-migration** | Inconsistent money/units | Route both through `billing_service` in E3 before adding features; feature-flag the old paths off. |
| **Unauthenticated billing reads (current)** | PII/financial exposure | Secure in E3/E4 (auth + ownership/role); treat as a security fix, not a feature. |
| **GST/tax complexity** (exempt vs taxable lines, series, e-invoice) | Compliance/legal | Model `is_taxable`/HSN per tariff from day one; defer IRN connector to Future; consult finance on series rules. |
| **Gateway coupling** | Vendor lock-in / offline dev breaks | Adapter interface + stub (mirror AI `DemoClient` fallback); secrets via env. |
| **Scope explosion** (RCM is huge) | Never-ships | Strict MVP boundary (E1–E4); IPD/claims/online-pay are explicitly Phase 2. |
| **Multi-tenant retrofit later** | Expensive rework | Add `tenant_id` columns + scoping now (default single tenant) even if isolation is deferred. |
| **Reconciliation correctness** | Financial trust | Idempotent payment posting (front desk already models idempotency), webhook dedupe, append-only ledger. |

---

## 12. Locked decisions (stakeholder, 2026-06-03)

| # | Decision | Locked answer | Design impact |
|---|---|---|---|
| 1 | **Tenancy** | **Regency only for now** (single org, multi-facility). | Add `tenant_id` columns defaulted to one seeded tenant so the schema is future-ready; **defer** full row-level isolation / per-tenant gateway. Cheapest reversible path. |
| 2 | **Payment gateway** | **Razorpay** | Build the gateway **adapter interface** + offline stub, with **Razorpay** as the first concrete implementation (payment links, webhook posting, UPI Autopay for instalments, daily reconciliation). |
| 3 | **MVP depth** | **Push into IPD/claims now** | MVP is expanded from E1–E4 to **E1–E6** (foundation → portal → IPD/packages → TPA claims) as the first program. Higher value, larger slice — managed by keeping each epic independently mergeable and gating online-pay/AR/reports to the subsequent phase. |
| 4 | **Payer coverage** | **TPA cashless + Corporate + PM-JAY**, with **self-pay as the baseline** | *(Interpretation — "self-pay only" was selected alongside the others; read as: self-pay is the MVP baseline, **TPA cashless lands with the MVP claims work (E6)**, and **corporate + PM-JAY are confirmed program scope** immediately after. Correct me if wrong.)* All payer types are modelled in the `payers` + `rate_plans` schema from the start; only the claim **connectors** are sequenced. |

**Still open (lower-urgency, can default):** GST turnover band / whether e-invoice (IRN) applies
now and whether a Tally/GL export is required (§10 Future); concrete discount/refund
**approval-tier thresholds** per role (§7) — will default to placeholder limits pending finance input.

---

## Sources (industry benchmarking)
- [Best RCM Software 2026 — OmniMD](https://omnimd.com/blog/best-revenue-cycle-management-software/) ·
  [Affordable RCM 2026 — Innovaccer](https://innovaccer.com/blogs/top-10-affordable-healthcare-revenue-cycle-management-software-solutions-2026) ·
  [RCM Software Reviews — Gartner Peer Insights](https://www.gartner.com/reviews/market/revenue-cycle-management-software)
- [Hospital Billing Software with GST 2026 — Adrine](https://www.adrine.in/blog/hospital-billing-software-gst-guide) ·
  [Top Hospital Billing Software India — Raseed](https://www.raseedapp.com/blog/top-hospital-billing-software-india/) ·
  [KareXpert HIMS](https://www.karexpert.com/hospital-information-management-system/)
- [UPI Autopay 2026 Guide — Razorpay](https://razorpay.com/blog/master-recurring-payments-upi-autopay-guide/) ·
  [Best Payment Gateway India 2026 — Dhanaay](https://dhanaay.com/blog/best-payment-gateway-d2c-sellers-india)
- [About PM-JAY — National Health Authority](https://nha.gov.in/PM-JAY) ·
  [National Health Claim Exchange (NHCX)](https://vajiramandravi.com/current-affairs/national-health-claim-exchange/)
</content>
</invoke>
