# Pathology & Lab Diagnostics Portal — Analysis & Design

> Status: **Proposal / design** (no code yet). This doc is the L1→L3
> blueprint the Lab portal will be built against, in the style of
> [`billing-payments-portal-design.md`](./billing-payments-portal-design.md)
> and [`dual-mode-scheduling-design.md`](./dual-mode-scheduling-design.md).
>
> Author pass: 2026-06-03. Decisions locked with stakeholder are in §13.

---

## 0. Executive summary

Regency's platform already **produces** lab orders (doctor portal) and
**consumes** lab results (patient portal, with AI summaries + LOINC
trending), but the **entire laboratory operation in between does not
exist**: there is no accessioning, no specimen/barcode tracking, no
analyzer capture, no QC, no pathologist validation, and no automatic
charge posting. The `lab_reports` table is today a read-only artifact
seeded by `seed.py` — there is no service that *creates* an order and no
portal that *runs* the lab.

This document specifies a **native Lab & Pathology portal** that closes
the loop: a CBC ordered by a doctor flows automatically to the lab, gets
collected (barcoded) at the front desk / phlebotomy, runs on an analyzer
(or is entered manually), is autoverified or validated by a pathologist
behind a Human-in-the-Loop gate, posts a charge to the existing billing
ledger, and lands in the patient portal with a bilingual AI-assisted
interpretation — **with zero re-keying and one shared audit trail.**

**Key decision: we build, not buy.** ~70% of the cross-cutting plumbing a
commercial LIS sells as premium (queue+SLA engine, FEFO/lot accounting,
token display, audit middleware, billing ledger, AI HITL, i18n, consent)
already exists and is battle-tested in the **Pharmacy portal**, which is
a near-perfect structural analog. Building natively keeps one ledger, one
consent model, one audit trail — the exact "system of action" integration
advantage the 2026 LIS market charges a premium for.

**Three phases (each independently shippable):**

- **L1 — Core loop:** test catalog, orders, specimen/barcode, accessioning,
  result entry, pathologist HITL validation, release, billing charge,
  patient live tracker.
- **L2 — Smart lab:** analyzer interface (HL7/ASTM driver + offline
  simulator), autoverification rules, critical-value alerts, delta checks,
  TAT dashboard, public display TV, LangGraph AI interpretation.
- **L3 — Quality & outreach:** QC (Levey-Jennings / Westgard), reagent-lot
  tracking, NABL report formats, home collection, referral/send-out,
  histopathology.

---

## 1. Repository & documentation analysis

### 1.1 Platform stack (confirmed from code)

| Layer | Tech |
|---|---|
| Frontend | Next.js 14.2 (App Router) · TS 5 · Tailwind 3.4 · TanStack Query 5 · Zustand · shadcn/ui · MSW |
| Backend | FastAPI · SQLAlchemy 2 async · Alembic (head `0020`) · Pydantic 2 · structlog · APScheduler |
| Data | PostgreSQL 16 (prod) / SQLite (dev) · Redis 7 (optional, in-memory fallback) · Meilisearch v1.7 |
| AI | Anthropic Claude (doctor HITL) · OpenAI GPT-4o-mini + **LangChain + LangGraph** (Aria + health insights) · BM25 RAG · deterministic `DemoClient`/stub fallback when no key |
| Auth | JWT HS256 · mobile OTP (patient) · username+password (staff) · `X-Acting-For` caregiver header |
| Compliance | DPDP Act 2023 · IT Act 2000 · audit + consent middleware |

### 1.2 What already exists for labs (the foundation to extend, not replace)

| Asset | Where | State |
|---|---|---|
| `lab_reports` / `lab_result_items` / `lab_report_summaries` | `models/lab_report.py` (migration `0002`) | Read-only artifact. Status `processing→results_entered→released→viewed`. Per-item LOINC code, reference range, status (normal/low/high/critical), `has_critical` flag. |
| `lab_report_service.py` | list / detail / `mark_viewed` / **LOINC trending** | Patient-read only — no create/result/validate path. |
| `routers/lab_reports.py` | `GET /api/lab-reports/*` | Patient portal endpoints only. |
| Patient portal "Lab reports" tab | `frontend/app/(portal)/portal/` | Shows released reports + AI summary + trend. |
| Billing hooks | `TariffCategory.{lab,investigation,radiology}`, `charges.source="lab"` | **Already reserved** — lab just needs to post charges. |
| Doctor `ordered_by` + `encounter_id` FKs | on `lab_reports` | Order linkage points already modeled. |
| Lab portal | `docs/portals.md` | Listed `⬜ Planned`. |

### 1.3 The structural analog: the Pharmacy portal

The pharmacy MVP (B1–B4) is the template we clone. Concept-for-concept map:

| Pharmacy concept | Lab equivalent |
|---|---|
| 3-lane priority queue (P1/P2/P3 + SLA) | Department worklists × priority (routine/urgent/STAT) + TAT SLA |
| `PrescriptionFulfillment` extended with lifecycle timers | `lab_order_item` lifecycle timers |
| 6-check validation pipeline | Autoverification + reference-range/delta flagging |
| FEFO `inventory_batches` (reserve→consume) | `reagent_lots` consume + QC (L3) |
| `pharmacy_tokens` + `pharmacy_counters` | `lab_specimens` barcode + accession #, collection counters |
| `counter-display` (public TV, no auth) | `/lab/display` public TV |
| Guided dispensing (`dispense/[id]`) | Guided collection (`collection/[id]`) + result entry |
| Senior-pharmacist approval | Pathologist sign-out (HITL) |
| `audit/` paginated viewer | `audit/` paginated viewer |
| Emergency fast-track + WebAudio alert | STAT fast-track + critical-value WebAudio alert |

If a pattern shipped in pharmacy, the lab reuses it rather than inventing one.

---

## 2. How lab data flows today (and where it breaks)

### 2.1 The one thing that works
`seed.py` inserts released `lab_reports` → patient portal renders them with
a rule-based bilingual summary + LOINC trend chart. Good UX, but the data
is **fabricated at rest** — nothing in the running system creates it.

### 2.2 Everything between order and report is missing
```
Doctor "orders" a lab  ─►  ??? (no order record, no specimen, no
                              accession, no analyzer, no QC, no
                              validation, no charge)  ─►  released report
```
There is no:
- order entity a doctor can create from the clinical canvas,
- specimen / barcode / chain-of-custody,
- accessioning / department routing,
- result entry (manual or analyzer),
- pathologist validation / sign-out,
- critical-value escalation loop,
- TAT measurement,
- automatic billing charge for the test,
- live status for the patient ("collected / processing / ready").

L1 builds exactly this missing middle.

---

## 3. Industry benchmarking

Reviewed: LigoLab, NovoPath, Orchard Software, LabVantage (global);
CrelioHealth, Drlogy, SpeedsPath, Birlamedisoft (India/NABL). Patterns
that consistently create value, and our stance:

| Capability | Market best-in-class | Regency stance |
|---|---|---|
| Barcode specimen tracking | Unique barcode, full chain-of-custody, real-time status | **Adopt** (clone pharmacy token model) |
| Analyzer interfacing | HL7/ASTM auto-capture from 50+ analyzers (RS232/TCP-IP) | **Adopt as pluggable driver** — real in prod, deterministic simulator offline (`DemoClient` pattern) |
| Rules-based autoverification | Auto-release clean, in-range, non-critical results | **Adopt** — exceptions + abnormals always go to human (root rule #2) |
| Critical-value (panic) alerts | Immediate ordering-doctor + patient escalation w/ ack | **Adopt** — `has_critical` → `notification_service` |
| TAT / turnaround tracking | SLA timers collection→report, breach dashboards | **Adopt** — reuse pharmacy SLA-lane timers |
| QC (NABL/CAP) | Levey-Jennings, Westgard rules, reagent/lot tracking | **Adopt (L3)** |
| Unified billing / RCM | LIS + revenue cycle in one system — the 2026 differentiator | **Already have it** — `charges` ledger |
| Digital/AI pathology | AI flags abnormalities, drafts interpretation; human validates | **Adopt** — LangGraph pipeline, HITL, never auto-saved |
| Home collection / outreach | Phlebotomist app, home-draw scheduling | **Adopt (L3)** — fits patient + front-desk portals |

**Verdict:** native build. We don't license an external LIS; we extend the
pharmacy-proven operational spine.

---

## 4. AI strategy — LangGraph, with the model never on the critical path

Per locked decision (§13): result interpretation uses a **LangChain /
LangGraph pipeline** (same family as Aria and the patient health-insights
graph) — **never a hard dependency**. The graph degrades, it does not block.

```
            ┌──────────── lab_interpretation_graph ────────────┐
result set ─►│ gather → rule_flag → (llm_narrate?) → assemble  │─► draft
            └──────────────────────────────────────────────────┘
                                  │
                       model unavailable / no key / timeout
                                  │
                                  ▼
                     deterministic rule-based summary
                       (today's LabReportSummary engine)
```

Design rules:
1. **Rule engine is the floor, not a fallback bolt-on.** The existing
   rule-based `LabReportSummary` (LOINC + status → pre-written EN/HI text)
   is a graph node that *always* runs and *always* produces a valid,
   releasable summary. The LLM node only *enriches* narrative/correlation.
2. **LLM node is best-effort + bounded.** Hard timeout; on any error,
   missing key, or stub mode, the graph emits the rule-based summary and
   sets `ai_enriched=false`. No request ever waits on the model to release
   a report.
3. **HITL is mandatory (root rule #2).** No AI text is persisted or shown
   to a patient until a pathologist accepts it in the validation canvas.
   Reject → the rule-based summary ships instead.
4. **Routing through `app.ai`** — LLM access goes via the existing
   `get_llm_client()` / graph-builder seam so the offline demo path stays
   green with zero keys.
5. **Delta checks & critical flags are deterministic** (pure Python over
   the patient's own history) — these safety signals never depend on a
   model.

AI features delivered across phases: AI-drafted interpretation (L2),
delta-check narration (L2), Aria "explain my result" RAG over the
patient's own released report (L2), predictive-TAT bottleneck hints on
ops dashboard (L3).

---

## 5. Recommended portal architecture

### 5.1 Shape — a dedicated `(lab)` route group

Per locked decision (§13), the lab portal is its **own Next.js route
group** `frontend/app/(lab)/`, bootstrapped via `/new-portal lab` (matches
the `(frontdesk)` precedent — cleanest isolation). Patient-facing report
views stay in `(portal)`; doctor ordering widget stays in `(doctor)`.

### 5.2 End-to-end flow

```
Doctor portal ──e-order──► LAB ORDER (priority, fasting, account_id)
 (clinical canvas)               │  status: ordered
                                 ▼
Front desk / Phlebotomy ──► SPECIMEN COLLECTION (barcode, tubes, site)
 /lab/collection/[id]            │  status: collected
                                 ▼
 /lab/accession         ──► ACCESSIONING (receive, sort by dept, reject)
                                 │  status: received → in_progress
            ┌────────────────────┼─────────────────────┐
            ▼                    ▼                       ▼
   Analyzer (HL7/ASTM)     Manual entry           Send-out / referral
   lab_analyzer_service   /lab/result-entry/[id]   (L3)
            │                    │
            └─────────┬──────────┘
                      ▼
            AUTOVERIFY (rules) ──in-range, non-critical──► auto-release
                      │ exception / abnormal / critical
                      ▼
   PATHOLOGIST VALIDATION  /lab/validate/[id]
   (LangGraph AI draft → accept/reject HITL → sign-out)
                      │  status: validated → released
        ┌─────────────┼───────────────┬──────────────────┐
        ▼             ▼               ▼                  ▼
 Patient portal  Doctor portal   Billing charge    Critical-value
 (report + AI +  (result back    (charges,         alert → doctor
  live tracker)   on encounter)   source="lab")     + patient (ack)
```

### 5.3 Backend module layout (follows existing conventions)

```
backend/app/
  models/
    test_catalog.py     # TestCatalog, TestPanelItem
    lab_order.py        # LabOrder, LabOrderItem
    lab_specimen.py     # LabSpecimen, LabWorklist
    lab_analyzer.py     # AnalyzerResult (raw inbound)
    lab_qc.py           # QcRun, QcResult, ReagentLot   (L3)
    lab_report.py       # EXTEND existing (order_id, accession, validated_by…)
  services/
    lab_order_service.py      # order→accession→collect→result→validate→release
    lab_analyzer_service.py   # pluggable HL7/ASTM driver + offline simulator
    lab_interpretation_graph.py  # LangGraph: rule_flag → llm_narrate? → assemble
    lab_qc_service.py         # Levey-Jennings / Westgard  (L3)
    lab_report_service.py     # EXTEND existing patient-read service
  routers/
    lab_portal.py       # staff operations surface
    lab_reports.py      # EXTEND existing patient-read router
  schemas/
    lab.py
```

Service rules honored: vendor-agnostic services (no `HTTPException`),
domain exceptions mapped in routers (`ValueError`→400, `PermissionError`
→403, `LookupError`→404), LLM via `app.ai`, portable ORM types only.

### 5.4 Frontend layout (`(lab)` group)

| Page | Role | Purpose |
|---|---|---|
| `/lab` (dashboard) | Lab tech | Department worklists, TAT timers, pending / critical / breach counts |
| `/lab/collection/[id]` | Phlebotomist | Barcode print, tube/container guide, collection confirm, rejection capture |
| `/lab/accession` | Lab tech | Receive specimens, sort to departments, reject mismatches |
| `/lab/result-entry/[id]` | Lab tech | Manual + analyzer-fed entry, auto reference-range flagging |
| `/lab/validate/[id]` | Pathologist | Validation canvas — LangGraph AI draft behind accept/reject HITL, sign-out |
| `/lab/qc` | QC / tech | Levey-Jennings charts, Westgard rules (L3) |
| `/lab/display` | Public (no auth) | Waiting-area TV: sample status / report-ready (clones pharmacy counter-display) |
| `/lab/audit` | Supervisor | Paginated audit-log viewer |

Integrations into existing portals:
- **Doctor portal:** lab-ordering widget on the clinical canvas → `POST /api/lab/orders`.
- **Patient portal:** "Lab reports" tab gains a **live status tracker** (collected → received → processing → ready) like the pharmacy 5-step tracker, plus bilingual AI interpretation + NABL-format PDF download.
- **Front desk:** collection can be initiated at reception (walk-in lab).
- **Operations dashboard:** lab TAT / pending / critical KPIs.

### 5.5 Charge-capture pattern (integration backbone)

On pathologist **release** (not order), the lab service posts one
`charge` per billed test to the patient's open `billing_account`
(`source="lab"`, `tariff_id` from `test_catalog`, GST from tariff). If no
open account exists (walk-in), it opens an OPD account — mirrors the
pharmacy charge-capture path. Money stays integer **paise** end-to-end.

---

## 6. Data model & integration recommendations

All portable types (`sa.Uuid(as_uuid=True, native_uuid=True)`, `sa.JSON`,
`sa.String`, `sa.Float`, `sa.Integer`). Boolean defaults via
`sa.text("true")`/`sa.text("false")`. Money in paise. New migrations
`0021_lab_orders`, `0022_lab_analyzer`, `0023_lab_qc` (≤32-char revision
IDs).

### 6.1 New tables

| Table | Key columns | Purpose |
|---|---|---|
| `test_catalog` | `id`, `code UNIQUE`, `loinc_code`, `name_en/hi`, `department` (TestDepartment: haematology/biochemistry/microbiology/serology/histopathology/cytology/molecular), `specimen_type`, `container_type`, `method`, `reference_ranges JSON` (age/sex-aware), `unit`, `tat_minutes`, `tariff_id FK`, `is_panel BOOL`, `requires_fasting BOOL`, `critical_low FLOAT`, `critical_high FLOAT`, `is_active BOOL` | Master of orderable tests / panels. `tariff_id` is the billing bridge. |
| `test_panel_items` | `panel_id FK→test_catalog`, `component_id FK→test_catalog`, `sort_order` | Panel → analyte expansion (Lipid Profile → its tests). |
| `lab_orders` | `id`, `patient_id FK`, `encounter_id? FK`, `ordered_by? FK→doctors`, `hospital_id? FK`, `account_id? FK→billing_accounts`, `priority` (routine/urgent/stat), `status` (LabOrderStatus), `clinical_notes`, `fasting_confirmed BOOL`, `created_by` | Order header. |
| `lab_order_items` | `id`, `order_id FK`, `test_id FK→test_catalog`, `status` (per-test lifecycle), `sla_target_seconds INT`, `queued_at`, `collected_at`, `received_at`, `result_at`, `validated_at`, `released_at`, `tat_seconds INT` | One row per ordered test; carries SLA/TAT timers (pharmacy timer pattern). |
| `lab_specimens` | `id`, `order_id FK`, `barcode UNIQUE`, `accession_number UNIQUE`, `container_type`, `collection_site`, `collected_by`, `collected_at`, `received_at`, `status` (ordered/collected/received/rejected), `rejection_reason` (haemolysed/insufficient/clotted/mislabelled/expired) | Barcode + chain-of-custody. |
| `lab_worklists` | `id`, `hospital_id`, `department`, `analyzer_name?`, `label_en/hi`, `is_active` | Department/analyzer work queues (lab's lane equivalent). |
| `analyzer_results` | `id`, `worklist_id? FK`, `barcode`, `raw_payload JSON`, `protocol` (hl7/astm/manual/simulator), `received_at`, `matched_order_item_id? FK`, `status` (pending/matched/unmatched/error) | Raw inbound analyzer messages — audit/replay; matched to order items. |
| `qc_runs` / `qc_results` | control material, lot, level, `target`, `sd`, `measured`, `westgard_flag`, `run_at` | Levey-Jennings / Westgard (L3). |
| `reagent_lots` | `drug-like`: `test_id? FK`, `lot_number`, `expiry_date`, `qty_on_hand`, `status` | Reagent/lot tracking for NABL (L3). |

### 6.2 Extend existing `lab_reports`

Add (nullable, backfill-safe): `lab_order_id FK`, `accession_number`,
`validated_by FK→doctors` (pathologist), `validated_at`, `tat_seconds`,
`autoverified BOOL DEFAULT false`, `ai_enriched BOOL DEFAULT false`,
`amended BOOL DEFAULT false`, `amendment_reason`, `amended_by`,
`amended_at`. The existing `processing→results_entered→released→viewed`
lifecycle is preserved; internal order states `collected/received/
in_progress/validated` live on `lab_order_items`, keeping the patient-read
contract on `lab_reports` stable.

### 6.3 Enums (portable, `native_enum=False`)

- `LabOrderStatus`: `ordered → collected → received → in_progress → validated → released → cancelled`
- `LabOrderPriority`: `routine | urgent | stat`
- `TestDepartment`: `haematology | biochemistry | microbiology | serology | histopathology | cytology | molecular`
- `SpecimenStatus`: `ordered | collected | received | rejected`
- `AnalyzerProtocol`: `hl7 | astm | manual | simulator`

### 6.4 Integration points (who calls the lab, when)

| Caller | Trigger | Lab action |
|---|---|---|
| Doctor portal | e-order from clinical canvas | `create_order()` |
| Front desk | walk-in lab request | `create_order()` + open OPD account |
| Phlebotomy | collection confirm | `collect_specimen()` (barcode) |
| Analyzer / simulator | result message | `lab_analyzer_service.ingest()` → match → flag |
| Pathologist | sign-out | `validate_and_release()` → charge + notify |
| Critical result | on validate/ingest | `notification_service` panic alert + ack tracking |
| Billing | on release | `charges` row, `source="lab"` |
| Patient portal | poll | live tracker reads `lab_order_items` timers |

---

## 7. User roles & workflow mapping

New staff roles (username+password staff-login flow, JWT): `lab_tech`,
`phlebotomist`, `pathologist`, `lab_supervisor`. Seeded in `seed.py` with
demo creds (documented in README on delivery). Caregiver `X-Acting-For`
context honored on patient-facing report reads.

| Role | Can | Cannot |
|---|---|---|
| Phlebotomist | collect, barcode, reject specimen | enter/validate results |
| Lab tech | accession, enter results, run QC | release abnormal/critical (needs pathologist) |
| Pathologist | validate, sign-out, amend, override autoverify | — |
| Lab supervisor | all + audit + catalog/tariff config | — |

---

## 8. UI/UX strategy

- **One scan, full context** — barcode scan anywhere resolves order +
  patient + pending tests (pharmacy guided-dispensing pattern).
- **Color-coded status + live SLA/TAT timers** on every worklist row.
- **STAT fast-track + critical-value WebAudio alert** (reuse pharmacy
  emergency alert).
- **Pathologist focus mode** — validation canvas surfaces only what needs
  a human decision (autoverified normals collapse).
- **Zero re-keying** — one ID set order→collect→result→bill→patient.
- **Patient transparency** — live tracker, bilingual AI interpretation,
  one-tap NABL-format PDF, "ask Aria about this result".
- **i18n parity** — every string in `en.ts` + `hi.ts`.
- **Accessibility** — large-type TV display, high-contrast critical flags.

---

## 9. Feature list with priorities

### L1 — Core loop (MVP, self-contained, demoable)
1. `test_catalog` + panel expansion + seed (CBC, Lipid, LFT, KFT, Thyroid, HbA1c, Urine R/M…).
2. Doctor e-order widget → `lab_orders` + `lab_order_items`.
3. Specimen collection + barcode + accessioning + rejection.
4. Manual result entry with automatic reference-range flagging.
5. Pathologist validation canvas + sign-out (HITL) + rule-based bilingual summary.
6. Release → billing charge (`source="lab"`) + patient notification.
7. Patient live status tracker + report view + PDF.
8. Audit viewer.

### L2 — Smart lab
9. Analyzer interface: pluggable HL7/ASTM driver + **offline simulator**.
10. Autoverification rules engine (auto-release clean/in-range/non-critical).
11. Critical-value alert loop (doctor + patient, with acknowledgement).
12. Delta checks vs patient history (deterministic).
13. TAT / breach dashboard + STAT fast-track + WebAudio alert.
14. Public `/lab/display` TV.
15. **LangGraph AI interpretation** node (rule floor + best-effort LLM enrich, HITL) + Aria "explain my result".

### L3 — Quality & outreach
16. QC: Levey-Jennings + Westgard rules.
17. Reagent-lot tracking + NABL documentation/report formats.
18. Home-collection scheduling (patient + phlebotomist).
19. Referral / send-out (external lab) workflow.
20. Histopathology / cytology gross+micro workflow.
21. Predictive-TAT bottleneck hints on ops dashboard.

---

## 10. Implementation roadmap, dependencies & risks

### 10.1 Sequenced epics (each a mergeable slice)

| Epic | Scope | Migration |
|---|---|---|
| L1-A | Models + `0021_lab_orders` + seed test catalog | `0021` |
| L1-B | `lab_order_service` + `lab_portal` router (order/collect/accession) | — |
| L1-C | Result entry + flagging + pathologist validation (HITL) + release + charge | — |
| L1-D | `(lab)` route group (`/new-portal lab`) + dashboard/collection/accession/result/validate pages | — |
| L1-E | Patient live tracker + report view + audit viewer | — |
| L2-A | `0022_lab_analyzer` + `lab_analyzer_service` (HL7/ASTM driver + simulator) | `0022` |
| L2-B | Autoverification + critical-value alerts + delta checks | — |
| L2-C | `lab_interpretation_graph` (LangGraph) + Aria result explainer | — |
| L2-D | TAT dashboard + public display TV | — |
| L3-A | `0023_lab_qc` + QC service + Levey-Jennings UI | `0023` |
| L3-B | Reagent lots + NABL formats + home collection + referrals | — |

### 10.2 Key dependencies
- Billing `charges` ledger + open-account resolver (exists).
- `notification_service` for critical alerts (exists).
- `app.ai` LLM seam + LangGraph (exists — Aria / health insights).
- Staff-login role plumbing (exists — extend role enum).
- Seed data for demoability (`seed.py`).

### 10.3 Risks & mitigations
| Risk | Mitigation |
|---|---|
| AI model latency/availability blocks release | Rule engine is the floor; LLM node is bounded best-effort, never on the critical path (§4). |
| Auto-releasing an abnormal result | Autoverify excludes abnormal/critical/delta-flagged; HITL gate enforced (root rule #2). |
| Specimen mislabel / mix-up | Barcode + accession uniqueness + rejection workflow + chain-of-custody audit. |
| SQLite/Postgres drift | Portable types only; `render_as_batch=True`; boolean text defaults. |
| Scope creep into full NABL/histopath | Phased; L3 is explicitly separable. |
| Money rounding | Paise integers end-to-end; format only at UI edge. |

---

## 11. Compliance (DPDP + NABL)

- **DPDP/IT Act:** consent stamped (already at registration); every result
  mutation + validation + release writes `audit_logs`; caregiver consent
  honored on patient report reads; no PII in logs (UUIDs only).
- **NABL groundwork:** chain-of-custody on specimens, TAT capture, QC
  (L3), reagent-lot traceability (L3), pathologist sign-out identity on
  every released report, amendment trail — the documentation surface a
  NABL audit requires.

---

## 12. Non-goals (this programme)
- Replacing or migrating off the existing patient-read `lab_reports` contract.
- Real analyzer hardware drivers in dev (prod-only; simulator in dev).
- Radiology/PACS imaging (separate portal).
- Blood bank (separate planned portal).
- Genomics pipelines beyond a molecular-department result slot.

---

## 13. Locked decisions (stakeholder, 2026-06-03)

1. **Scope:** deliver the **full L1+L2+L3 design as this doc first**, then
   implement phase-by-phase starting at L1.
2. **AI interpretation:** **rule-based floor + LangChain/LangGraph
   enrichment**, architected so **the model can never be a bottleneck** —
   the graph always returns a valid rule-based summary; the LLM only
   enriches, behind a bounded best-effort node and a pathologist HITL gate.
3. **Portal location:** a **new `(lab)` Next.js route group**
   (`/new-portal lab`), matching the `(frontdesk)` precedent.

---

## Sources (industry benchmarking)
- LigoLab — *Best LIS Systems in 2026* — https://www.ligolab.com/industry-insights/best-lis-systems-in-2026-top-laboratory-information-systems-compared-for-clinical-pathology-and-outreach-labs
- NovoPath — *Top LIS Companies 2026* — https://www.novopath.com/blog/laboratory-information-systems/top-lis-companies/
- SpeedsPath — *Pathology Lab Software / LIS Guide 2026* — https://blog.speedspath.com/pathology-lab-software-lis/
- SpeedsPath — *HL7 & LIS Integration Guide* — https://blog.speedspath.com/hl7-lis-integration-complete-guide/
- Adrine — *LIS Software Guide 2026 (Indian Labs)* — https://www.adrine.in/blog/lis-software-guide-indian-labs
- LabVantage — *Pathology LIS* — https://www.labvantageclinical.com/laboratory-disciplines/pathology/
- Drlogy — *Pathology Lab Software* — https://www.drlogy.com/pathology-lab-software
