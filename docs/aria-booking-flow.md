# Aria Booking Flow — State Diagrams & Sample Transcripts

**Scope:** the actual mechanism behind Aria's appointment booking, chat and
voice channels. **Note:** this is *not* a LangGraph diagram — Aria's
`StateGraph` (`backend/app/aria/graph.py`) only covers the free-text/RAG
chat turn (`detect_language → classify_intent → retrieve → generate`); the
booking flow documented here runs entirely outside it, as a client-side step
machine (`BookingFlow.tsx` / `useVoiceBooking.ts`) calling a stateless REST
facade (`/api/aria/booking/*` in `aria_service.py`). This doc is the
deliberate substitution for a literal LangGraph diagram, since booking was
never part of that graph to begin with.

Benchmarked against WhatsApp Flows (chips/quick-replies over free text, one
field confirmed per turn, an explicit review-and-confirm screen) — see
`frontend/ARCHITECTURE.md`'s "Booking-flow entry points" section for how
Aria's booking relates to the *formal* (non-Aria) booking entry points.

---

## 1. Chat flow — `BookingFlow.tsx`

```mermaid
stateDiagram-v2
    [*] --> search
    search --> mode: pick a doctor
    mode --> slots: In-person (OPD)
    mode --> slots: Video consultation
    slots --> confirm: session picked (OPD)\nor slot picked (Teleconsult)
    confirm --> done: Confirm booking (success)
    confirm --> confirm: booking failed (retry / friendly error)
    done --> [*]

    mode --> search: Back
    slots --> mode: Back
    confirm --> slots: Back
```

- **search** — specialty + city filters → up to 6 doctors.
- **mode** — In-person (OPD, token queue) vs Video (Teleconsult, clock-time
  slot). Genuinely different booking mechanisms (`AriaBookingRequest.appt_type`),
  not two labels over one path.
- **slots** — OPD renders `opd_sessions` (weekday/date/window + tokens
  remaining, disabled when full); Teleconsult renders the existing
  date-picker + time-slot grid.
- **confirm** — name / phone / chief complaint + the DPDP consent banner
  (skipped if already granted earlier in the chat) → one explicit review
  screen before submission.
- **done** — booking reference; OPD additionally shows the token number +
  estimated visit time.

### Manage (reschedule/cancel) — `ManageBookingFlow.tsx`

```mermaid
stateDiagram-v2
    [*] --> lookup
    lookup --> list: phone (+ optional reference) found bookings
    list --> cancel: tap Cancel
    list --> reschedule: tap Reschedule
    cancel --> done: confirmed
    reschedule --> done: new session/slot confirmed
    done --> [*]
```

Reschedule stays within the appointment's original `appt_type` — an OPD
booking can only reschedule onto a new OPD session, a Teleconsult onto a new
slot. Implemented as cancel-old + book-new (`aria_service.reschedule_via_aria`),
reusing the same proven booking paths rather than a new transactional
primitive.

---

## 2. Voice flow — `useVoiceBooking.ts`

```mermaid
stateDiagram-v2
    [*] --> consent
    consent --> mode: "yes"/"haan"
    consent --> [*]: "no" (declined, back to chat)
    mode --> specialty: in-person or video
    specialty --> city
    city --> doctor_pick
    doctor_pick --> session_pick: OPD mode
    doctor_pick --> date: Teleconsult mode
    date --> slot_pick
    session_pick --> phone
    slot_pick --> phone
    phone --> phone_confirm
    phone_confirm --> otp_verify: OTP sent (POST /api/auth/otp/send)
    otp_verify --> name: roster empty (new patient)
    otp_verify --> patient_confirm: roster has 1
    otp_verify --> patient_pick: roster has 2+
    patient_confirm --> complaint: "yes" (book for that person)
    patient_confirm --> name: "no" (new family member)
    patient_pick --> complaint
    name --> complaint
    complaint --> confirm
    confirm --> booking: "yes"
    confirm --> [*]: "no" (restart from specialty)
    booking --> done: success
    booking --> failed: booking rejected
```

**Phase 3 identity change:** `phone` moved earlier (right after the doctor's
session/slot is picked) and is followed by a real OTP round-trip —
`otp_verify` calls `POST /api/appointments/identify` (the same
OTP-verify-and-roster endpoint the formal booking flow trusts). No name is
even asked until the phone is verified: an existing family member under that
number is picked straight from the roster (`patient_confirm` for exactly
one match, `patient_pick` for several — both mirror the existing
doctor/slot/session tap-or-speak card pattern), and only a genuinely new
patient reaches the `name` step. `book_via_aria` enforces this
server-side too — a request with `appt_source: "voice"` is rejected unless
`booking_identity.is_phone_verified` is true for that phone (set by the
`/identify` call above); the chat/chip flow (`appt_source: "chat"`, the
default) is completely unaffected and still has zero OTP friction.

Every step accepts **either** a spoken answer (extracted via
`POST /api/aria/booking/extract`) **or** a tap on the equivalent chip/card —
the two paths share the same state, so a patient can mix voice and touch
freely. After **3 consecutive extraction failures on any step**,
`needsFallback` trips and the panel offers the manual `<BookingFlow>` form as
an escape hatch (voice-first, not voice-only).

> Phase 3 extends this diagram with a voice OTP identification branch
> (`phone → otp_send → otp_verify → patient_confirm/patient_pick → name`) —
> see that phase's section once it lands.

---

## 3. Sample transcripts

### 3.1 Happy path — OPD booking, chat channel

> **Aria:** *(after "book an appointment")* Tell me which specialty or city you need.
> **Patient:** *(picks "Cardiology", "Kanpur")*
> **Aria:** *(shows Dr. Abhijeet Gupta, Dr. ... )*
> **Patient:** *(taps Dr. Abhijeet Gupta)*
> **Aria:** How would you like to consult?
> **Patient:** *(taps "In-person (OPD)")*
> **Aria:** Pick a session — Mon 2026-07-06 · 09:00–11:00 (29 left) / Wed 2026-07-08 · 09:00–11:00 (30 left) / …
> **Patient:** *(taps Mon 2026-07-06)*
> **Aria:** *(consent banner — patient taps "I consent")* Your full name / phone / reason for visit?
> **Patient:** *(fills in Test Patient, 9123456780, "Routine checkup")*
> **Aria:** *(review screen: "Dr. Abhijeet Gupta — Mon 2026-07-06 · 09:00–11:00 (In-person (OPD))")*
> **Patient:** *(taps "Confirm booking")*
> **Aria:** ✅ Appointment confirmed! Your token number is 2, estimated visit time around 2026-07-06T09:10:00. Booking reference: ARIA-F2A43FF9.

### 3.2 Mid-flow correction — voice channel, patient changes their mind on the doctor

> **Aria:** *(TTS)* Before we book, I need your consent… Do you consent?
> **Patient:** *(speaks)* "Haan"
> **Aria:** Would you like an in-person OPD visit, or a video consultation?
> **Patient:** "Video"
> **Aria:** Which specialty do you need?
> **Patient:** "Cardiology"
> **Aria:** Which city?
> **Patient:** "Kanpur"
> **Aria:** Doctor 1 of 3: Dr. Abhijeet Gupta. Say YES to pick, NEXT for another, or say a number.
> **Patient:** "Next"
> **Aria:** *(cycles to doctor 2)* — patient says "yes" this time, picks doctor 2.
> **Aria:** Which day?
> **Patient:** "Tomorrow"
> **Aria:** *(slot list, patient picks one by voice)* … continues to confirm/booking as normal.

### 3.3 Edge case — OPD session fills up mid-flow, patient falls back

> **Patient:** *(chat channel, taps a Monday OPD session)*
> **Aria:** *(patient fills form, taps Confirm booking)*
> **Aria:** *(booking rejected — another patient took the last token in the meantime)* "This session is full. Please pick another day." *(returned as the `slots` step's friendly error, not a generic failure)*
> **Patient:** *(taps Back → picks the Wednesday session instead)*
> **Aria:** ✅ Appointment confirmed! Your token number is 1, estimated visit time around 2026-07-08T09:00:00.

---

## 4. Fallback rule (voice)

3 consecutive extraction failures on any single step **or** an OTP
verification failure (wrong code at `otp_verify`) → `needsFallback = true` →
the panel surfaces "Trouble hearing you. You can also fill the form below."
and the patient can switch to `<BookingFlow>` without losing anything they'd
already confirmed (voice-collected slots are discarded — the form's
dropdown-based mental model is different enough that carrying state across
would be confusing, not helpful).

---

## 5. Hands-free mode (Phase 3)

The mic used to be push-to-talk only (tap to start, tap to stop each turn —
a deliberate M19 fix to stop the assistant flipping to "thinking" while the
patient was still composing their answer). `useAriaVoice.ts`'s `handsFree`
option, used only by `VoiceBookingPanel.tsx` (the main chat mic in
`AriaChat.tsx` never sets it, so its push-to-talk behaviour is unchanged),
adds:

- **Auto-restart** — once Aria finishes speaking a prompt (TTS `onend`),
  the mic starts listening again on its own; no tap needed between turns.
- **Auto-stop** — the recogniser stops itself after `SILENCE_AUTO_STOP_MS`
  (2.2 s) of no new speech, rather than waiting for a tap. This threshold
  is deliberately much longer than a natural mid-sentence pause —
  specifically tuned to avoid reintroducing the M19 bug, which was caused
  by browsers' own much shorter silence heuristics, not a considered value
  like this one.
- **Manual override preserved** — a mic tap still force-starts/stops at
  any point, so a mis-tuned threshold (too eager or too slow) never
  strands the patient with no way to proceed. This is also why "no taps
  required" is satisfied as the *primary* path without removing the
  escape hatch.
- Auto-restart is suppressed once `needsFallback` trips (looping the mic
  serves no one once the fallback banner is the right next step) and
  during terminal steps (`booking`/`done`/`failed`).

## 6. TTS prompt script (voice)

Every prompt Aria speaks is an i18n key under `t.aria.booking.voice.prompts`
(EN + HI, mandatory parity) — tabled here for reviewability rather than
duplicating the copy:

| Step | Key | Purpose |
|---|---|---|
| `consent` | `prompts.consent` | DPDP notice (itemised data + purpose + withdrawal instructions) + yes/no |
| `mode` | `prompts.mode` | In-person vs video |
| `specialty` / `city` | `prompts.specialty` / `prompts.city` | Doctor search filters |
| `doctor_pick` | `prompts.doctor_pick` | Reads back candidate `{n} of {total}: {name}` |
| `date` / `slot_pick` | `prompts.date` / `prompts.slot_pick` | Teleconsult scheduling |
| `session_pick` | `prompts.session_pick` | OPD session `{day} {date}, {time}` |
| `phone` / `phone_confirm` | `prompts.phone` / `prompts.phone_confirm` | Digit-by-digit capture + read-back |
| `otp_verify` | `prompts.otp_verify` | "We've texted a 4-digit code… please say the code" |
| `patient_confirm` | `prompts.patient_confirm` | Roster read-back for a single match |
| `patient_pick` | `prompts.patient_pick` | Roster candidate `{n} of {total}: {name}` |
| `name` | `prompts.name` | Only reached for a genuinely new patient |
| `complaint` | `prompts.complaint` | Reason for visit |
| `confirm` / `confirmOpd` | `prompts.confirm` / `prompts.confirmOpd` | Full read-back before booking |
| `done` / `doneOpd` | `prompts.done` / `prompts.doneOpd` | Success (OPD includes token + ETA) |
| `failed` | `prompts.failed` | Generic failure fallback (backend's own message is preferred when present) |
