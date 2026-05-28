<!--
  REGENCY HEALTHCARE — ARIA KNOWLEDGE BASE
  =========================================
  This file powers Aria's vectorless BM25 RAG retriever
  (backend/app/aria/retriever.py). Every section between `---` delimiters
  is a self-contained, independently retrievable chunk.

  Scope contract
  --------------
  This KB describes ONLY what the Regency Healthcare *demo platform*
  delivers — i.e. the features that ship in this repo (patient portal,
  caregiver subsystem, doctor portal, ops dashboard, pharmacy queue,
  etc.). It does NOT describe real-world hospital procedures, real OPD
  call-centre scripts, real telemedicine SOPs, or real cashless / TPA
  protocols. If a user asks about something Aria can't actually do in
  the demo, the scope-guard fallback fires.

  Chunk frontmatter contract
  --------------------------
  Every chunk MUST start with:
      ---
      CHUNK_ID:     <UNIQUE-ID>
      INTENT:       <comma-separated subset of INTENT_LABELS>
      KEYWORDS:     <free-form search keywords>
      TRIGGERS:     "quoted, phrase, list"
      LANG_ALIASES: <hindi/hinglish synonyms>
      ---

  Valid INTENT values (see backend/app/aria/state.py):
      greeting · regency_info · appointment · emergency ·
      lab_report · billing · consent_response · off_scope
-->

---
CHUNK_ID: RH-IDENTITY-001
INTENT: greeting, regency_info
KEYWORDS: regency healthcare, about, overview, what is, who are you, platform, demo, hospital network, kanpur, lucknow, gorakhpur
TRIGGERS: "what is regency", "tell me about regency", "who are you", "about regency", "what is this", "what is this platform", "what can you do"
LANG_ALIASES: रीजेंसी, परिचय, अस्पताल, क्या है, आप कौन हैं
---

## About Regency Healthcare

Regency Healthcare is a multi-specialty hospital network with facilities across **Kanpur**, **Lucknow** and **Gorakhpur** in Uttar Pradesh. This platform is the digital front door — a unified patient experience built around four ideas:

1. **One account, your whole care journey** — register once, then track appointments, vitals, lab reports, prescriptions, and bills in one place.
2. **AI that helps without replacing your doctor** — Aria (me) for chat and booking, AI-generated lab summaries you can read in plain English or Hindi, and an AI health-score that updates as your vitals change.
3. **Caregivers built in** — one account can manage multiple dependents (a child, an elderly parent) with proper consent and audit.
4. **Privacy by design** — every consent is timestamped, every action on patient data is audit-logged, no information leaves India.

I'm **Aria**, your AI companion. I can answer questions about the platform, find doctors, book appointments inside this chat, and help you understand your reports — all in English or Hindi.

---
CHUNK_ID: RH-ARIA-CAPABILITIES
INTENT: greeting, regency_info
KEYWORDS: aria, capabilities, what can you do, help, features, voice, hindi, english, ai assistant, chatbot
TRIGGERS: "what can you do", "what can aria do", "aria capabilities", "what do you help with", "how can you help me", "aria features"
LANG_ALIASES: आरिया क्या कर सकती है, मदद, सहायता, क्या मदद कर सकती हो
---

## What Aria can help with

Things I can do for you right now, inside this chat:

- **Find a doctor** — tell me the specialty (cardiology, paediatrics, orthopaedics…) and the city, I'll show the best matches with ratings, languages, and fees.
- **Book an appointment** — pick a doctor + date + slot, confirm with your name and phone. Done in under a minute.
- **Explain a lab report or prescription** — once you've opened it in the portal, I can translate the medical terms into plain English or Hindi.
- **Walk you through the patient portal** — registration, OTP login, dashboard, vitals, medications, records, billing.
- **Caregiver questions** — how to add a dependent, how the "Managing X" mode works, how consent renews.
- **Emergencies** — I'll route you straight to the emergency number (92 2805 2805) and call out the nearest 24×7 trauma centre.

I speak **English** and **Hindi** (plus basic Tamil / Telugu / Bengali / Marathi). You can **type** or **press the mic** to dictate. I'll speak my reply aloud by default — tap the speaker icon at the top of this panel to mute.

---
CHUNK_ID: RH-EMERGENCY-001
INTENT: emergency
KEYWORDS: emergency, ambulance, urgent, critical, chest pain, stroke, accident, bleeding, unconscious, heart attack, trauma, 112
TRIGGERS: "emergency", "ambulance", "heart attack", "stroke", "chest pain", "unconscious", "bleeding", "accident", "i need help now", "urgent help"
LANG_ALIASES: आपातकाल, एम्बुलेंस, तत्काल, दिल का दौरा, बेहोश, खून बह रहा, मदद चाहिए
---

## Emergency

If you or someone with you is having an emergency — **chest pain, stroke symptoms, severe bleeding, unconsciousness, or a serious accident** — stop reading and act:

1. **Call 92 2805 2805** (Regency 24×7 emergency line) or **112** (national emergency).
2. The nearest Regency 24×7 trauma centre is in **Kanpur** (Sarvodaya Nagar). Lucknow and Gorakhpur facilities also operate emergency rooms round the clock.
3. While help is on the way: keep the patient still, keep the airway clear, do not give food or water if they're unconscious or vomiting.

I am an AI assistant — for emergencies, please use the phone. Don't wait for me.

---
CHUNK_ID: RH-FACILITIES-001
INTENT: regency_info
KEYWORDS: hospitals, facilities, locations, branches, centres, kanpur, lucknow, gorakhpur, address, where, network
TRIGGERS: "where are you located", "hospital locations", "regency hospitals", "branches", "facilities", "centres", "which cities"
LANG_ALIASES: अस्पताल कहाँ है, शाखाएँ, स्थान, पते, कानपुर, लखनऊ, गोरखपुर
---

## Hospital network

Regency operates across three Uttar Pradesh cities in this demo:

- **Kanpur** — flagship multi-specialty centre with 24×7 emergency, ICU, and most super-specialty departments.
- **Lucknow** — multi-specialty centre with emergency, surgery, and outpatient clinics.
- **Gorakhpur** — multi-specialty centre serving eastern UP.

You can browse the full list with addresses and bed capacity on the **Hospitals** page of the public site, or ask me "show me hospitals in Lucknow" and I'll narrow the list. When you book an appointment, the hospital is set automatically based on the doctor you pick.

---
CHUNK_ID: RH-SPECIALTIES-001
INTENT: regency_info, appointment
KEYWORDS: specialties, departments, cardiology, oncology, neurology, orthopaedics, paediatrics, gynaecology, nephrology, services
TRIGGERS: "what specialties", "departments", "what do you treat", "list of specialties", "which doctors", "services offered"
LANG_ALIASES: विभाग, स्पेशलिटी, क्या इलाज, सेवाएँ
---

## Specialties and departments

You can search and book across these specialties in the demo:

- **Cardiology** — heart, blood pressure, chest pain workup
- **Oncology** — cancer screening, chemotherapy follow-up
- **Neurology** — stroke, epilepsy, headaches, nerve disorders
- **Orthopaedics** — bones, joints, fractures, sports injuries
- **Paediatrics** — children's healthcare from newborn onwards
- **Gynaecology & Obstetrics** — women's health, pregnancy
- **Nephrology** — kidney disease, dialysis
- **General Medicine** — primary care, fever, diabetes follow-up
- **General Surgery** — laparoscopic and open procedures
- **ENT, Dermatology, Ophthalmology, Pulmonology, Psychiatry**

To see live doctor availability ask me "find a cardiologist in Kanpur" or open the **Find a Doctor** page. The full specialty grid is also on the public home page.

---
CHUNK_ID: RH-PATIENT-REGISTRATION
INTENT: regency_info
KEYWORDS: register, registration, sign up, signup, create account, new patient, otp, mobile, password
TRIGGERS: "how do i register", "how do i sign up", "create an account", "new account", "how to register", "sign up", "register as patient"
LANG_ALIASES: रजिस्टर, खाता बनाएँ, साइन अप, नया खाता
---

## Registering as a patient

Self-service registration takes about 2 minutes:

1. Open the **Patient Portal** (top-right of the site) and tap **Sign up**.
2. Enter your **mobile number** and set a **password**. We use OTP for every login, but the password protects you from someone who briefly has your phone.
3. Fill in **basic details** — full name, date of birth, gender, optional ABHA ID.
4. Enter your **address** — house / street / landmark / city / state / pincode. If you're in UP we'll show a district dropdown.
5. Read and accept the **DPDP consents** — *data processing* is required (so we can store your medical record); *marketing* and *ABDM sharing* are optional.
6. Verify the **OTP** sent to your mobile.

That's it. After registration you land on the patient dashboard with a health-score ring, vitals snapshot, upcoming appointments, and quick links.

---
CHUNK_ID: RH-PATIENT-LOGIN
INTENT: regency_info
KEYWORDS: login, sign in, otp, mobile login, password, forgot password, access account
TRIGGERS: "how do i log in", "login", "sign in", "otp login", "how to login", "patient login"
LANG_ALIASES: लॉगिन, साइन इन, ओटीपी, पासवर्ड भूल गए
---

## Logging in

We use **mobile + password + OTP** in two short steps:

1. Enter your registered **mobile** and **password**.
2. We send a **6-digit OTP** to your mobile. Enter it within 5 minutes.

The platform issues two tokens behind the scenes — a 24-hour access token and a 30-day refresh token — so you stay signed in across visits without re-entering OTP every time.

If you forget your password, the **Forgot password** link sends a one-time reset code to your mobile.

---
CHUNK_ID: RH-PATIENT-DASHBOARD
INTENT: regency_info
KEYWORDS: dashboard, patient dashboard, health score, ai score, vitals snapshot, quick access, home page, my portal
TRIGGERS: "what's on my dashboard", "patient dashboard", "what does the dashboard show", "what can i see"
LANG_ALIASES: डैशबोर्ड, स्कोर, स्वास्थ्य स्कोर, मेरा पन्ना
---

## Inside the patient dashboard

After login, your dashboard puts everything one click away:

- **AI Health Score** (0–100) with a delta vs. last week. The score is generated by a LangGraph pipeline that reads your vitals, medications, and recent reports — explained in plain English or Hindi.
- **Vitals snapshot** — BP, blood sugar, heart rate, SpO₂, weight, with a 30-day mini-chart.
- **Upcoming appointments** — next visit + one-tap cancel.
- **Active medications** — what to take, when, and a refill-due flag.
- **Recent lab reports** — released / viewed status with AI summaries.
- **Pending bills** — outstanding amount + a "Pay" button.
- **Notification bell** — appointment / lab / prescription / billing events, mark-read.
- **8-tile quick-access grid** — Vitals · Medications · Records · Reports · Prescriptions · Billing · Caregiver · Help.

---
CHUNK_ID: RH-APPOINTMENT-BOOKING
INTENT: appointment
KEYWORDS: book, appointment, schedule, slot, doctor visit, opd, consultation, booking, in chat booking
TRIGGERS: "book appointment", "book an appointment", "i want to book", "schedule a visit", "see a doctor", "book a consultation", "find a doctor"
LANG_ALIASES: अपॉइंटमेंट बुक करें, मिलना है, डॉक्टर से मिलूं, समय बुक करें
---

## Booking an appointment

You have two routes:

**Inside this chat (fastest)** — tap **Book Appointment** anywhere on the site, accept the one-time DPDP consent here in Aria, then:

1. Pick a **specialty** and **city** (e.g. Cardiology · Kanpur).
2. I show up to 6 doctors with rating, languages, fees, and next available slot.
3. Choose a **date** and a **time slot**.
4. Enter **your name, phone, and chief complaint**.
5. Confirm — I send the booking reference into the chat.

**Inside the portal** — sign-in, then **New Appointment** → 3-step wizard with the same flow.

You don't need an account to book through Aria — the platform creates a lightweight guest patient record from your phone, which you can upgrade to a full account later.

---
CHUNK_ID: RH-APPOINTMENT-MANAGE
INTENT: appointment
KEYWORDS: manage appointment, cancel, reschedule, my appointments, upcoming, past, cancelled, list, status
TRIGGERS: "cancel my appointment", "reschedule", "see my appointments", "appointment list", "past appointments", "upcoming appointments"
LANG_ALIASES: अपॉइंटमेंट रद्द, बदलें, मेरे अपॉइंटमेंट, सूची
---

## Managing your appointments

In the portal under **Appointments** you can:

- See **upcoming / past / cancelled** tabs.
- **Cancel** with an optional reason (frees the slot immediately).
- View the SOAP note your doctor wrote after a past visit (when available).

If you booked as a guest via Aria, the same actions are available — give me the booking reference or your phone number and I'll find your appointment.

---
CHUNK_ID: RH-VITALS
INTENT: regency_info
KEYWORDS: vitals, blood pressure, bp, sugar, heart rate, spo2, oxygen, weight, history, sparkline
TRIGGERS: "see my vitals", "blood pressure", "vitals history", "log vitals", "where are my vitals"
LANG_ALIASES: वाइटल्स, ब्लड प्रेशर, शुगर, धड़कन, ऑक्सीजन, वज़न
---

## Vitals tracking

The **Vitals** page in your portal shows:

- A 30-day history table — BP (systolic / diastolic), blood sugar, heart rate, SpO₂, weight.
- A 4-vital **sparkline** so you can spot trends without reading numbers.
- The recorder of each row — *self*, *device*, or *clinician* — so you know which vitals were measured at the hospital vs. logged at home.

Your AI Health Score recomputes whenever a new vital is added.

---
CHUNK_ID: RH-LAB-REPORTS
INTENT: lab_report
KEYWORDS: lab report, report, blood test, result, loinc, ai summary, panel, critical, range, normal
TRIGGERS: "see my lab report", "blood test result", "explain my report", "lab summary", "what does my report mean"
LANG_ALIASES: लैब रिपोर्ट, रक्त जांच, नतीजा, सामान्य, असामान्य
---

## Lab reports

Each report is a **panel** (e.g. Lipid Profile, CBC) with individual results that are LOINC-coded and colour-coded against the reference range:

- **Green** = within range
- **Amber** = borderline
- **Red** = critical (also flagged on the report list)

Every released report carries an **AI summary card** that explains what the numbers mean in plain English or Hindi — written under HITL review, never a raw model dump. You can also chart a single test's history over time to see if a value is trending up or down.

Lifecycle: `processing → results_entered → released → viewed`. The "viewed" stamp is set the first time you open the report.

---
CHUNK_ID: RH-PRESCRIPTIONS-REFILLS
INTENT: regency_info
KEYWORDS: prescription, medication, refill, dispense, pharmacy, drug, medicine, dosage, frequency
TRIGGERS: "my prescriptions", "refill", "request refill", "medications list", "pharmacy", "where do i pick up", "prescription"
LANG_ALIASES: नुस्खा, दवा, रिफिल, फार्मेसी, दवाई
---

## Prescriptions and refills

The **Prescriptions** page lists every script your doctor has issued, with status `draft → active → expired | cancelled` and per-item details (drug, dose, frequency, route, instructions in English + Hindi).

For an active prescription you can:

- **Request a refill** — goes into the pharmacy queue (`pending → approved | rejected`).
- See **refill history** — every request, its outcome, and the dispensing pharmacist.

Once approved, the pharmacy fulfilment moves through `pending → dispensing → ready → collected`, and you'll get a notification when it's ready for pickup.

---
CHUNK_ID: RH-BILLING-PAYMENTS
INTENT: billing
KEYWORDS: bill, billing, invoice, payment, pay, outstanding, paid, partial, balance, charges, fee, cost
TRIGGERS: "my bills", "pending bill", "outstanding payment", "pay invoice", "billing history", "how much do i owe"
LANG_ALIASES: बिल, भुगतान, बकाया, चालान, खर्च
---

## Billing and payments

The **Billing** page shows every invoice with:

- **Line items** — consultation, lab, pharmacy, procedure (categorised).
- **Summary** — total billed · paid · outstanding.
- **Payment history** — date, method, amount.
- A **print-friendly view** for each invoice.

Status flow: `unpaid → partial → paid`. Outstanding bills also surface as a tile on your dashboard so they don't get lost.

For demo purposes the payment step is stubbed (no real money moves). In production this is where the gateway integration plugs in.

---
CHUNK_ID: RH-NOTIFICATIONS
INTENT: regency_info
KEYWORDS: notifications, alerts, bell, badge, unread, events, mark read
TRIGGERS: "notifications", "alerts", "bell icon", "unread messages", "what notifications"
LANG_ALIASES: सूचनाएँ, अलर्ट, घंटी, अनरीड
---

## Notifications

Twelve event types feed your bell badge: appointment booked / cancelled / reminder, lab report released, prescription issued, refill approved / rejected, billing posted / paid, discharge ready, plus general announcements. The bell polls every 30 seconds.

In the **Notifications** page you can mark individual items read or mark all read in one tap.

---
CHUNK_ID: RH-AI-INSIGHTS
INTENT: regency_info
KEYWORDS: ai health score, insights, summary, score breakdown, factors, langgraph, explain my score, ai
TRIGGERS: "what is my health score", "ai health score", "explain my score", "regenerate insights", "what does my score mean"
LANG_ALIASES: स्वास्थ्य स्कोर, एआई स्कोर, मेरा स्कोर
---

## AI health insights

Your **AI Health Score** (0–100) is generated by a LangGraph pipeline:

1. **Gather snapshot** — vitals, active medications, recent reports.
2. **Score** — weighted by recency and severity (a critical lab result counts more than an older normal one).
3. **Summarise** — a short narrative in English or Hindi explaining the score, plus 2–4 "factors" the user can act on (e.g. "BP slightly elevated this week", "missed refill on metformin").

Tap **Regenerate** on the score ring to force a fresh run after you log new vitals. The pipeline degrades gracefully — even without an LLM key it returns a deterministic baseline so the score is always shown.

---
CHUNK_ID: RH-CAREGIVER-SUBSYSTEM
INTENT: regency_info
KEYWORDS: caregiver, dependent, family, child, parent, manage on behalf, acting for, otp consent, permissions
TRIGGERS: "caregiver", "dependent", "add my child", "manage my parent", "family account", "manage someone else", "act on behalf"
LANG_ALIASES: देखभाल, आश्रित, बच्चा, माता-पिता, की ओर से
---

## Caregiver subsystem

One account can manage multiple dependents — a minor child, an elderly parent without a smartphone, or any family member who needs someone else to coordinate their care.

**How it works:**

1. From your portal, **Add Dependent** — enter their basic details and their phone (if they have one).
2. The dependent (or, for minors, the guardian) receives an **OTP consent request**. Consent is timestamped and bound to the DPDP-policy version current at the time.
3. Once consented you can switch into **"Managing X" mode** via the header **ProfileSwitcher**. A sticky banner reminds you whose data you're seeing.
4. Every action you take on the dependent's record is **audit-logged** with your user id, the dependent's id, the action, and the timestamp.

Permissions are granular — 9 flags covering booking, vitals view/edit, records, prescriptions, lab reports, billing, AI insights, profile edit, and consent revocation. The dependent (or guardian for minors) can **revoke** access at any time, which is also audited.

---
CHUNK_ID: RH-DOCTOR-PORTAL-INTRO
INTENT: regency_info
KEYWORDS: doctor portal, clinical canvas, opd queue, soap note, prescription, ai copilot, hitl, encounter, ipd, schedule
TRIGGERS: "doctor portal", "doctor app", "what does the doctor see", "doctor side", "clinical canvas", "opd queue"
LANG_ALIASES: डॉक्टर पोर्टल, डॉक्टर पन्ना, क्लिनिकल
---

## Doctor portal (clinician side)

Doctors get their own portal with:

- **OPD queue** — today's patients with a state machine (waiting → in-room → done).
- **Clinical canvas** — vitals / medications / past records tabs side-by-side with consult notes.
- **SOAP authoring** — manual, voice-dictated, or AI-streamed with a Human-in-the-Loop accept/reject gate (the AI never auto-saves).
- **e-Prescriptions** — drug picker with AI drug-interaction checks, also HITL.
- **IPD admissions** — admission, daily progress notes, AI-drafted discharge summary.
- **Weekly schedule + block-time** — manage own availability.
- **29 clinical templates** across 17 specialties.

Patients don't see this portal. It's mentioned here so I can answer "what does my doctor see on their side" honestly.

---
CHUNK_ID: RH-OPERATIONS-PHARMACY-NURSE
INTENT: regency_info
KEYWORDS: operations, dashboard, pharmacy, nurse, admin, hospital ops, kpi, alerts, department load
TRIGGERS: "operations dashboard", "pharmacy portal", "nurse portal", "admin", "hospital operations", "ops dashboard"
LANG_ALIASES: संचालन, फार्मेसी, नर्स, प्रशासन
---

## Operations / Pharmacy / Nurse portals (staff side)

- **Operations dashboard** — live KPI tiles (bed occupancy, surgeries today, ER visits…), AI-generated alerts, department-load bars, facility selector. KPI values jitter every 30 s in the demo to simulate live data.
- **Pharmacy portal** — fulfilment queue with `pending / dispensing / ready / collected` tabs; pharmacist advances state.
- **Nurse portal** — ward overview, my-tasks, vitals log (UI complete; backend mocked for now).
- **Admin / Grievance / Staff hub** — admin queue for grievances, role-based card grid landing the right staff in the right portal.

Patients don't see these directly. Aria can describe them but won't show their data.

---
CHUNK_ID: RH-GRIEVANCE
INTENT: regency_info
KEYWORDS: grievance, complaint, feedback, issue, problem, report a problem, file complaint
TRIGGERS: "file a complaint", "grievance", "complaint", "raise an issue", "feedback", "i have a problem"
LANG_ALIASES: शिकायत, समस्या, फीडबैक, मुद्दा
---

## Filing a grievance

Public grievance submission lives on the **/grievance** page — no account required. Fill in your name, email, subject, and description. The ticket lands in the admin queue with status `open → in_progress → resolved | closed`. You'll be contacted on the email you provided.

If you're signed in, your ticket is linked to your patient record automatically and you can track it from the portal.

---
CHUNK_ID: RH-LANGUAGES-VOICE
INTENT: regency_info
KEYWORDS: language, hindi, english, multilingual, voice, mic, dictation, tts, speak, listen, marathi, tamil, telugu, bengali
TRIGGERS: "which languages", "do you speak hindi", "voice input", "mic", "can you speak", "languages supported", "talk to me in hindi"
LANG_ALIASES: भाषा, हिंदी, अंग्रेज़ी, बोलें, सुनें, माइक
---

## Languages and voice

- **Primary languages:** English and Hindi. The whole UI plus my replies are mirrored in both.
- **Hinglish:** I detect Roman-script Hindi ("doctor chahiye", "kaise ho") and reply in Hindi.
- **Other Indian languages:** basic support for Tamil, Telugu, Bengali, Marathi (detected by script).
- **Voice input:** tap the **mic** to dictate. Uses your browser's speech-recognition; works best in Chrome / Edge.
- **Voice output:** I speak my replies aloud by default. Tap the **speaker icon** at the top of this panel to mute, tap again to unmute. The icon also doubles as a "stop" button while I'm speaking.

---
CHUNK_ID: RH-PRIVACY-DPDP
INTENT: regency_info
KEYWORDS: privacy, dpdp, consent, data protection, india, security, audit, withdraw, rights, abdm, abha
TRIGGERS: "privacy", "is my data safe", "dpdp", "data protection", "consent", "withdraw consent", "where is my data stored"
LANG_ALIASES: गोपनीयता, डेटा सुरक्षा, सहमति, अधिकार
---

## Privacy, consent and your data

We follow India's **DPDP Act 2023** and the **IT Act 2000** by design:

- **Three consents** at registration — *data processing* (required), *marketing* (optional), *ABDM sharing* (optional).
- **Versioned consents** — your accept timestamp is bound to the policy version active that day.
- **Aria session-only memory** — my chat history is held in your browser's *sessionStorage*, not on a server. Close the tab and it's gone. Inside Aria I also ask a one-time consent before touching your phone number or name for booking.
- **Append-only audit log** — every mutating action on patient data writes an audit row (who · what · when · IP · request id). Nothing is deleted, only superseded.
- **In-India storage** — patient data sits on infrastructure inside India.
- **Your rights** — access, correction, erasure, grievance redress. Email `privacy@regencyhealthcare.in` or call 92 2805 2805.

You can revoke any optional consent (and your caregiver permissions) from the portal at any time.

---
CHUNK_ID: RH-CONSENT-IN-CHAT
INTENT: consent_response
KEYWORDS: consent inside aria, accept consent, decline consent, yes no, dpdp prompt
TRIGGERS: "i consent", "i agree", "yes", "no", "decline", "ok agree", "sahmat", "agree"
LANG_ALIASES: सहमत, हाँ, नहीं, मना
---

## Consent inside Aria

Some flows — appointment booking, anything where you share your name and phone — need a one-time DPDP consent that's separate from your account-level consents. I ask for it inline:

> *"Before I help with your booking, I need consent to use your name and phone number for this session only — per India's DPDP Act 2023. Your data is never stored after our chat ends."*

Tap **I consent** to continue. The consent latch is held only for this chat session; it resets when you close the tab. Decline and I'll switch to a "talk to a human" suggestion instead.

---
CHUNK_ID: RH-INTERACTION-RULES
INTENT: regency_info
KEYWORDS: how to ask, interact, conversational, examples, prompts, tips, ask aria
TRIGGERS: "how do i ask", "give me examples", "what should i ask", "how to talk to you", "sample questions", "examples"
LANG_ALIASES: कैसे पूछूं, उदाहरण, सवाल, नमूना
---

## How to talk to me — examples that work

I respond best to direct, intent-loaded phrasing. A few examples:

- *"Find a cardiologist in Lucknow available this week"*
- *"Book a paediatric appointment in Kanpur tomorrow morning"*
- *"What does my lipid profile mean?"* (after opening the report)
- *"How do I add my mother as a dependent?"*
- *"Show my pending bills"*
- *"Cancel my appointment with Dr. Sharma on Friday"*
- *"मेरी BP रीडिंग कैसी है?"* — yes, full Hindi works
- *"doctor chahiye orthopaedics ka"* — Hinglish works too

If I'm unsure I'll ask for one detail (city, specialty, date). If you ask something off-platform — recipes, news, sports — I'll redirect rather than guess.

---
CHUNK_ID: RH-OFF-SCOPE
INTENT: off_scope
KEYWORDS: off topic, unrelated, recipe, joke, weather, news, cricket, movies, generic chat
TRIGGERS: "tell me a joke", "what's the weather", "news", "cricket score", "recipe", "movie", "song"
LANG_ALIASES: मज़ाक, मौसम, खबर, क्रिकेट, फ़िल्म, गाना
---

## Out of scope

I'm specialised for the Regency Healthcare platform — appointments, doctors, your medical record, prescriptions, lab reports, billing, caregivers. I won't try to be a general-purpose assistant; you'll get better answers from a model built for that.

If you have a Regency-related question I haven't answered well, ask me again with one more detail, or **Call 92 2805 2805** to speak to a human.
