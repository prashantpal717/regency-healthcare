# Doctor Portal — Claude Code Context

Loaded when working in `frontend/app/(doctor)/**`. Inherits
[`frontend/CLAUDE.md`](../../CLAUDE.md).

What lives here: doctor's authenticated workspace — dashboard, OPD
queue, patient clinical canvas, SOAP notes, prescriptions, IPD, weekly
schedule. Self-contained chrome (no public Navbar / Footer).

---

## Hard rules

1. **Every page wraps in `<DoctorGuard>`** (or is inside `DoctorShell`
   which sits inside the guard). No raw page rendering without role
   verification.
2. **AI output ALWAYS goes through `<AIOutputReview>`.** Patient brief,
   SOAP generation, drug interactions, discharge summaries — every
   stream wraps in the HITL gate. Accept = persist, Reject = discard.
   No exceptions.
3. **Notes lifecycle is `DRAFT → SIGNED → AMENDMENT*`.** SIGNED is
   immutable. Amendments are separate rows, not edits. Use
   `NoteAmendModal` — never mutate a signed note.
4. **Voice dictation is per-section.** Transcribed text is **appended**
   to the active S/O/A/P section, never replaces. Falls back gracefully
   when `webkitSpeechRecognition` isn't supported.
5. **Sticky `AICopilotSidebar`** on the clinical canvas — `position:
   sticky` on `lg:` screens. Banner scrolls naturally, sidebar stays.
6. **i18n parity.** Doctor portal strings live in `t.doctor.*` in both
   `en.ts` and `hi.ts`.

---

## Page inventory

| Path | File | Status |
|---|---|---|
| `/doctor/dashboard`             | `doctor/dashboard/page.tsx`             | ✅ |
| `/doctor/queue`                 | `doctor/queue/page.tsx`                 | ✅ |
| `/doctor/patients/[id]`         | `doctor/patients/[id]/page.tsx`         | ✅ |
| `/doctor/prescriptions/[id]`    | `doctor/prescriptions/[id]/page.tsx`    | ✅ |
| `/doctor/prescriptions/[id]/print` | `.../print/page.tsx`                 | ✅ |
| `/doctor/ipd`                   | `doctor/ipd/page.tsx`                   | ✅ |
| `/doctor/ipd/[admissionId]`     | `doctor/ipd/[admissionId]/page.tsx`     | ✅ |
| `/doctor/schedule`              | `doctor/schedule/page.tsx`              | ✅ |

---

## Shell

```
DoctorShell
├── DoctorSidebar          Dashboard / Queue / Patients / Rx / IPD / Schedule
├── DoctorHeader           Breadcrumb + NotificationBell + user chip + Sign Out
└── <main>                 Scrollable content area
```

`NotificationBell` polls `/api/doctor/notifications` every 30 s.
Unread count capped at 99+. Click → popover with 10 most recent +
mark-read actions.

---

## Clinical Canvas (the main surface)

```
┌──────────────────────────────────────┬────────────────────┐
│ PatientBanner (name, MRN, allergies) │                    │
├──────────────────────────────────────┤ AICopilotSidebar   │
│ CanvasTabs                           │  PatientBrief      │
│   Summary / Notes / Prescriptions /  │  DrugInteractions  │
│   Vitals / Medications / History     │  AIStatusBadge     │
└──────────────────────────────────────┴────────────────────┘
```

Components live in `components/doctor/canvas/` + `components/doctor/ai/`.

---

## SOAP authoring (3 modes)

| Mode | Component | Source |
|---|---|---|
| Manual | `<SOAPEditor>` textareas | doctor types |
| Voice  | `<VoiceDictation>` | Web Speech API → appends to active section |
| AI Generate | `<AISOAPStream>` | SSE from `/api/doctor/ai/soap-generate` → wrapped in `<AIOutputReview>` |

`TemplateSelector` (29 templates × 17 specialties) — search + filter +
confirmation dialog before overwriting the current draft.

---

## IPD discharge flow (canonical HITL pattern)

```
"Generate Discharge Summary" button
    ↓ POST /api/doctor/ai/discharge-summary (SSE)
Tokens stream into <AIOutputReview>
    ├ Accept → editable 5-section form
    │              ↓ "Sign & Discharge Patient"
    │              ↓ POST /api/doctor/ipd/{id}/discharge
    │              → admission flips to DISCHARGED
    │              → immutable DISCHARGE note created
    └ Reject → nothing persisted, regenerate
```

---

## Drug interaction check (canonical HITL pattern)

`PrescriptionBuilder` → `DrugSearchInput` → add `DrugRow`s → "Check
Interactions" → SSE from `/api/doctor/ai/drug-interaction` → results
in `<InteractionResultCard>` (wrapped in `AIOutputReview`).

---

## Anti-patterns

- ❌ Editing a SIGNED note — create an amendment instead.
- ❌ Auto-saving AI stream output — always go through `AIOutputReview`.
- ❌ Hard-coded drug names — they come from the search service.
- ❌ Skipping the confirmation dialog when applying a template over
  an existing draft.
- ❌ Mutating clinical data outside a service-backed mutation —
  every write must hit a `/api/doctor/*` POST/PATCH that the backend
  audits.

---

## Streaming SSE — frontend protocol

`streamSSE<T>(url, body, onEvent, signal)` from `lib/utils/sse.ts`.
Event types emitted by the backend:

| Event | Payload | Use |
|---|---|---|
| `token`      | `{ text: string }` | append to live preview |
| `soap`       | `{ subjective, objective, assessment, plan }` | structured SOAP output |
| `discharge`  | `{ admission_reason, ... }` | structured discharge summary |
| `interaction`| `{ interactions: InteractionResult[] }` | drug interaction results |
| `done`       | `{}` | end-of-stream sentinel — show Accept/Reject |
| `error`      | `{ message: string }` | show error toast, allow retry |

Always pass an `AbortController.signal` so navigation cancels the stream.

---

## When to update

Adding a new page → list it above + in
[`frontend/ARCHITECTURE.md §8`](../../ARCHITECTURE.md#8-doctor-portal--feature-map).
Adding a new AI endpoint → also update root `Architecture.md §11`
(AI features & streaming).
