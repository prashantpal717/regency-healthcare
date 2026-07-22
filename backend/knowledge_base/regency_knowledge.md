<!--
  REGENCY HEALTHCARE — ARIA KNOWLEDGE BASE
  =========================================
  This file powers Aria's vectorless BM25 RAG retriever
  (backend/app/aria/retriever.py). Every section between `---` delimiters
  is a self-contained, independently retrievable chunk.

  Scope contract
  --------------
  This KB covers two things:

  1. **Real Regency network facts** — facility names, addresses,
     phones, accreditations, specialties offered. Sourced from
     regencyhealthcare.in (see the RH-IDENTITY-001 / RH-FACILITY-* /
     RH-SPECIALTIES-001 chunks). Last verified May 2026. Update these
     chunks if the website changes.
  2. **Platform features delivered in this repo** — what the patient
     portal, caregiver subsystem, doctor portal, ops dashboard,
     pharmacy queue, etc. actually do.

  Aria does NOT describe real-world clinical procedures, OPD call-
  centre scripts, telemedicine SOPs, or cashless / TPA protocols. If
  a user asks something outside these two scopes, the scope-guard
  fallback fires.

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
KEYWORDS: regency healthcare, about, overview, what is, who are you, platform, hospital network, kanpur, lucknow, gorakhpur, kannauj, founded, 1995, dr atul kapoor, founder, partner in health
TRIGGERS: "what is regency", "tell me about regency", "who are you", "about regency", "founded", "founder", "history", "since when", "how old is regency"
LANG_ALIASES: रीजेंसी, परिचय, अस्पताल, क्या है, आप कौन हैं, स्थापना, संस्थापक
---

## About Regency Healthcare

**Regency Healthcare** is a multi-specialty hospital network operating across **Kanpur**, **Lucknow**, **Gorakhpur** and **Kannauj** in Uttar Pradesh. The network was founded in **1995** by **Dr. Atul Kapoor** (Founder & Managing Director) and remains trusted 30+ years on.

At a glance (from regencyhealthcare.in):

- **1,000+ beds** across the network
- **200+ super-specialists** + **4,000+ committed staff**
- **6 hospitals + 1 satellite clinic** across 4 cities
- **First multi-specialty tertiary care corporate hospital in Uttar Pradesh**
- **60 lakh+ lives touched** since founding
- Tagline: **"Your Partner In Health For Life"**

This platform is the digital front door for the network — one account for the whole care journey: book appointments, track vitals, read lab reports, manage prescriptions, pay bills. All AI features (lab summary, health-score, Aria booking) are designed to assist, never to replace, your doctor.

I'm **Aria**, your AI companion. I speak English and Hindi, can find a doctor at any Regency hospital, book inside this chat, and answer questions about the network's facilities, specialties, and services.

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
KEYWORDS: emergency, ambulance, urgent, critical, chest pain, stroke, accident, bleeding, unconscious, heart attack, trauma, 112, 1800 123 1337, 9228052805
TRIGGERS: "emergency", "ambulance", "heart attack", "stroke", "chest pain", "unconscious", "bleeding", "accident", "i need help now", "urgent help", "ambulance number"
LANG_ALIASES: आपातकाल, एम्बुलेंस, तत्काल, दिल का दौरा, बेहोश, खून बह रहा, मदद चाहिए
---

## Emergency

If you or someone with you is having an emergency — **chest pain, stroke symptoms, severe bleeding, unconsciousness, or a serious accident** — stop reading and act:

1. **Regency 24×7 helpline: 9228052805** (network-wide emergency + appointments).
2. **Ambulance: 1800 123 1337** (Regency toll-free).
3. **National Emergency: 112**.

All Regency hospitals operate **round-the-clock emergency and trauma services**: Kanpur (Sarvodaya Nagar flagship + Govind Nagar + Cancer & Gastro Tower-2), Lucknow (Khurram Nagar) and Gorakhpur (Medical College Road).

While help is on the way: keep the patient still, keep the airway clear, do not give food or water if they're unconscious or vomiting.

I am an AI assistant — for emergencies, please use the phone. **Don't wait for me.**

---
CHUNK_ID: RH-FACILITIES-001
INTENT: regency_info
KEYWORDS: hospitals, facilities, locations, branches, centres, kanpur, lucknow, gorakhpur, kannauj, address, addresses, pata, where, kahan, network, list of hospitals, all hospitals, hospital kahan hain, aapka pata, address chahiye, pata batao, kahan kahan hai
TRIGGERS: "where are you located", "hospital locations", "regency hospitals", "your hospital", "your hospitals", "saare hospital", "sare hospital", "branches", "facilities", "centres", "which cities", "list hospitals", "all hospitals", "kahan hain", "kahan hai", "kaha hai", "kaha hain", "aap kahan", "aap kaha", "hospital kahan", "hospital kaha", "kahan par", "kaha par", "kaha kaha", "kahan kahan", "pata kya", "pata bata", "pata batao", "pata chahiye", "address chahiye", "address kya", "address bata", "address of", "full address", "hospitals address", "hospital address", "hospital ka address", "hospitals ka address", "regency located", "hospital located", "where located", "aap kanpur", "aap lucknow", "aap gorakhpur", "aap kannauj", "एड्रेस", "एड्रेस बताओ", "एड्रेस चाहिए", "हॉस्पिटल एड्रेस", "हॉस्पिटल का पता", "हॉस्पिटल्स एड्रेस", "आप कहाँ", "आप कहां", "कहाँ हैं", "कहाँ है", "कहां है", "पता क्या", "पता बता", "पता बताओ", "पता बताइए", "पता चाहिए", "कहाँ कहाँ", "अस्पताल कहाँ"
LANG_ALIASES: अस्पताल कहाँ है, शाखाएँ, स्थान, पते, पता, कानपुर, लखनऊ, गोरखपुर, कन्नौज, hospital kahan hain, aapka pata kya hai, mujhe address chahiye, pata batao, kahan kahan hai, aap kahan ho
---

## Hospital network overview

Regency Healthcare operates **6 hospitals + 1 satellite clinic** across **4 Uttar Pradesh cities**. Every facility runs 24×7 emergency. The single helpline **9228052805** reaches all of them; local landlines are listed in the per-hospital chunks below.

These are the exact, complete addresses for every Regency facility. When a caller asks for a hospital's address in any city, read back the matching one directly — this is the authoritative source, do not defer to another line. For a bare "Regency Hospital" in Kanpur, the flagship is Tower-1.

**Kanpur (headquarters — 5 facilities)**
1. **Regency Hospital, Tower-1** — A2, Sarvodaya Nagar, Kanpur, Uttar Pradesh — 208005 — multi-specialty flagship (1995).
2. **Regency Cancer & Gastro Care Centre, Tower-2** — A4, Sarvodaya Nagar, Kanpur, Uttar Pradesh — 208005 — oncology + GI.
3. **Regency Renal Sciences Hospital** — 113/104A, Swaroop Nagar, Kanpur, Uttar Pradesh — 208002 — nephrology, dialysis, kidney transplant.
4. **Regency Superspeciality Clinic** — 14/122, Opposite PPN Market, Kanpur, Uttar Pradesh — 208001 — outpatient super-specialty.
5. **Regency Hospital, Govind Nagar** — 16/17, Block K, Govind Nagar, Kanpur, Uttar Pradesh — 208006 — community multi-specialty.

**Lucknow**
6. **Regency Superspeciality Hospital** — Khurram Nagar, Tedhi Pulia Ring Road, Lucknow, Uttar Pradesh — 226022 (2003).

**Gorakhpur**
7. **Regency Hospital** — Medical College Road, Jhungia Bazar, Gorakhpur, Uttar Pradesh — 273013 (2010).

**Kannauj (satellite OPD)**
8. **Regency Clinic** — Kazi Tola, Kannauj, Uttar Pradesh — 209725.

The 24×7 helpline **9228052805** reaches every location.

---
CHUNK_ID: RH-FACILITY-KANPUR-T1
INTENT: regency_info
KEYWORDS: kanpur, tower 1, tower-1, sarvodaya nagar, a2 sarvodaya, flagship, main hospital, regency hospital kanpur, address, pin code, pincode, 208005, phone, beds, 215 beds, staff, nabh, 0512 3501111, 0512 350 1111
TRIGGERS: "regency kanpur", "tower 1", "tower-1", "main hospital kanpur", "flagship kanpur", "address of kanpur hospital", "phone kanpur hospital", "where is regency kanpur", "pin code tower 1", "tower 1 pin code", "208005", "how many beds kanpur", "sarvodaya nagar address", "a2 sarvodaya", "kanpur ka pata", "kanpur ka address", "kanpur kahan", "kanpur mein hospital", "kanpur hospital kahan", "kanpur hospital", "kanpur address", "hospital in kanpur", "कानपुर हॉस्पिटल", "कानपुर एड्रेस", "कानपुर का पता", "कानपुर कहाँ"
LANG_ALIASES: कानपुर अस्पताल, सर्वोदय नगर, मुख्य अस्पताल, टावर 1, टावर 1 का पता, टावर 1 पिन कोड, कानपुर का पता, पिन कोड कानपुर, kanpur ka pata, kanpur ka address, kanpur kahan hai
---

## Regency Hospital, Tower-1 — Kanpur (flagship)

The original Regency facility, opened in **1995** in central Kanpur.

- **Address:** A2, Sarvodaya Nagar, Kanpur, Uttar Pradesh — **208005**.
- **Phone:** **9228052805** (24×7 helpline) · **0512 3501111** (Tower-1 reception).
- **Email:** info@regencyhealthcare.in
- **Capacity:** **215 beds**, ICU, 24×7 emergency + trauma. Staffed by **~140 expert doctors** and **~945 healthcare staff**.
- **Accreditation:** NABH accredited.
- **Specialties on site:** Cardiology, Cardiac surgery, Neurology, Neurosurgery, Orthopedics, Pulmonology, ENT, Internal Medicine, Pediatrics, OB-GYN, Dermatology, Ophthalmology, Endocrinology, Rheumatology, Plastic surgery, Pathology, Radiology, Blood Bank, Dental.

This is the network's flagship — most major surgeries, ICU admissions, and tertiary referrals route here.

---
CHUNK_ID: RH-FACILITY-KANPUR-T2
INTENT: regency_info
KEYWORDS: kanpur, tower 2, tower-2, cancer care, oncology, gastro, gastroenterology, sarvodaya nagar, a4 sarvodaya, pin code, pincode, 208005, 0512 3502525, 0512 350 2525, cancer hospital kanpur
TRIGGERS: "tower 2", "tower-2", "cancer care kanpur", "oncology kanpur", "gastro kanpur", "where to go for cancer", "gi surgery kanpur", "pin code tower 2", "tower 2 pin code", "cancer centre address", "a4 sarvodaya"
LANG_ALIASES: कैंसर अस्पताल कानपुर, ऑन्कोलॉजी, जठरांत्र विज्ञान कानपुर, टावर 2, कैंसर सेंटर कानपुर, टावर 2 का पता, टावर 2 पिन कोड
---

## Regency Hospital — Cancer & Gastro Care Centre (Tower-2), Kanpur

A dedicated super-specialty wing focused on oncology and gastrointestinal disease, alongside Tower-1.

- **Address:** A4, Sarvodaya Nagar, Kanpur, Uttar Pradesh — **208005**.
- **Phone:** **9228052805** · **0512 3502525** (Tower-2 reception).
- **Email:** info@regencyhealthcare.in
- **Focus:** medical and surgical oncology (chemotherapy, radiation referral, PET-CT), gastroenterology (endoscopy, ERCP), surgical gastroenterology (HPB, colorectal).
- One of the **first-of-its-kind cancer centres in Uttar Pradesh**.

---
CHUNK_ID: RH-FACILITY-KANPUR-RENAL
INTENT: regency_info
KEYWORDS: kanpur, renal, nephrology, kidney, dialysis, hemodialysis, peritoneal dialysis, transplant, kidney transplant, dialysis center, dialysis kanpur, kidney hospital, swaroop nagar, 113/104a swaroop nagar, regency renal sciences, pin code, pincode, 208002, 0512 3501616, 0512 350 1616
TRIGGERS: "renal hospital kanpur", "kidney hospital", "dialysis kanpur", "where can i do dialysis", "where is dialysis", "nephrology kanpur", "regency renal sciences", "kidney transplant kanpur", "dialysis centre", "dialysis center kanpur", "where to get dialysis", "renal sciences address", "pin code renal", "renal pin code", "208002", "swaroop nagar"
LANG_ALIASES: किडनी अस्पताल कानपुर, गुर्दा रोग, डायलिसिस, डायलिसिस कानपुर, नेफ्रोलॉजी, गुर्दा प्रत्यारोपण, स्वरूप नगर, रीनल साइंसेज का पता, स्वरूप नगर का पता
---

## Regency Renal Sciences Hospital — Kanpur

A super-specialty hospital dedicated entirely to kidney care — the **first kidney-dedicated hospital in Uttar Pradesh**. This is where Regency does **dialysis** (hemodialysis + peritoneal), **kidney transplant** workup, and all nephrology + dialysis-access surgery.

- **Address:** 113/104A, Swaroop Nagar, Kanpur, Uttar Pradesh — **208002**.
- **Phone:** **9228052805** · **0512 3501616** (Renal Sciences direct line).
- **Email:** info@regencyhealthcare.in
- **Services on site:**
  - **Hemodialysis** (HD) — outpatient + inpatient
  - **Peritoneal dialysis** (CAPD / APD)
  - **Kidney transplant** — donor + recipient workup, surgery, post-transplant follow-up
  - Nephrology consultation, dialysis-access creation (AV fistula / catheter), urology referrals.

If you or a family member needs dialysis in Kanpur, this is the Regency facility to go to. Call **0512 3501616** to schedule.

---
CHUNK_ID: RH-FACILITY-KANPUR-SUPER
INTENT: regency_info
KEYWORDS: kanpur, superspeciality clinic, opd, outpatient, ppn market, opposite ppn market, 14/122, pin code, pincode, 208001, 0512 3501818, 0512 350 1818
TRIGGERS: "superspeciality clinic kanpur", "ppn market kanpur", "ppn market", "regency clinic kanpur", "opd clinic kanpur", "pin code clinic kanpur", "clinic pin code", "opposite ppn", "208001", "14/122"
LANG_ALIASES: सुपरस्पेशियलिटी क्लिनिक कानपुर, ओपीडी, पीपीएन मार्केट, क्लिनिक का पता, पीपीएन मार्केट का पता
---

## Regency Superspeciality Clinic — Kanpur

A dedicated outpatient (OPD) facility offering super-specialty consultations without the overhead of an inpatient hospital.

- **Address:** 14/122, Opposite PPN Market, Kanpur, Uttar Pradesh — **208001**.
- **Phone:** **9228052805** · **0512 3501818**.
- **Email:** info@regencyhealthcare.in
- **Best for:** specialist follow-ups, second opinions, diagnostic consultations.

---
CHUNK_ID: RH-FACILITY-KANPUR-GOVIND
INTENT: regency_info
KEYWORDS: govind nagar, kanpur, community hospital, pin code, pincode, 208006, 0512 3502222, 0512 350 2222, block k, 16/17
TRIGGERS: "regency govind nagar", "govind nagar", "kanpur govind nagar hospital", "address govind nagar kanpur", "pin code govind nagar", "govind nagar pin code", "govind nagar pincode", "208006", "block k"
LANG_ALIASES: गोविन्द नगर अस्पताल कानपुर, ब्लॉक K, गोविन्द नगर का पता, गोविन्द नगर पिन कोड
---

## Regency Hospital — Govind Nagar, Kanpur

A community multi-specialty hospital serving south-west Kanpur.

- **Address:** 16/17, Block K, Govind Nagar, Kanpur, Uttar Pradesh — **208006**.
- **Phone:** **9228052805** · **0512 3502222**.
- **Email:** info@regencyhealthcare.in
- **Best for:** primary + secondary care, emergency, routine surgery, OPD for the Govind Nagar catchment.

---
CHUNK_ID: RH-FACILITY-LUCKNOW
INTENT: regency_info
KEYWORDS: lucknow, regency hospital lucknow, superspeciality hospital lucknow, khurram nagar, tedhi pulia, tedhi pulia ring road, ring road, hotel vijay paradise, opposite hotel vijay paradise, pin code, pincode, 226022, 0522 3503232, 0522 350 3232, mahanagar, address lucknow, 75 beds, icu beds, kidney transplant lucknow
TRIGGERS: "regency lucknow", "address lucknow hospital", "lucknow address", "phone lucknow", "where is regency in lucknow", "lucknow hospital", "pin code lucknow", "lucknow pin code", "lucknow pincode", "lucknow pin", "226022", "how many beds lucknow", "tedhi pulia", "vijay paradise", "opposite vijay paradise", "kidney transplant lucknow", "lucknow ka pata", "lucknow ka address", "lucknow kahan", "lucknow mein hospital", "lucknow hospital kahan", "hospital in lucknow", "लखनऊ हॉस्पिटल", "लखनऊ एड्रेस", "लखनऊ का पता", "लखनऊ कहाँ"
LANG_ALIASES: लखनऊ अस्पताल, खुर्रम नगर, महानगर, टेढ़ी पुलिया, विजय पैराडाइज़, लखनऊ का पता
---

## Regency Superspeciality Hospital — Lucknow

The network's Lucknow flagship, established **2003**.

- **Address:** Khurram Nagar, Tedhi Pulia Ring Road, Lucknow, Uttar Pradesh — **226022** (opposite Hotel Vijay Paradise).
- **Phone:** **9228052805** · **0522 3503232**.
- **Email:** info@regencyhealthcare.in
- **Capacity:** **75+ beds** including **13 ICU beds**, 24×7 emergency.
- **Accreditation:** NABH accredited.
- **Focus:** Kidney Transplant workflows, advanced Urology, Hepatology, Neurosurgery, Non-Invasive Cardiology.
- **Specialties:** Cardiology + cardiac surgery, Neurology + neurosurgery, Orthopedics, Oncology, GI sciences, Nephrology + dialysis, Pulmonology, Pediatrics, OB-GYN, Critical Care, Endocrinology, Urology, Plastic surgery, Ophthalmology, ENT, Internal Medicine.

---
CHUNK_ID: RH-FACILITY-GORAKHPUR
INTENT: regency_info
KEYWORDS: gorakhpur, regency hospital gorakhpur, medical college road, jhungia bazar, pin code, pincode, 273013, 08090578811, 080905 78811, eastern up, address gorakhpur, 250 beds, pet ct, operation theaters, modular ot, polytrauma
TRIGGERS: "regency gorakhpur", "address gorakhpur hospital", "gorakhpur address", "phone gorakhpur", "where is regency in gorakhpur", "gorakhpur hospital", "pin code gorakhpur", "gorakhpur pin code", "gorakhpur pincode", "gorakhpur pin", "273013", "how many beds gorakhpur", "jhungia bazar", "pet ct gorakhpur", "gorakhpur ka pata", "gorakhpur ka address", "gorakhpur kahan", "gorakhpur mein hospital", "gorakhpur hospital kahan", "hospital in gorakhpur", "गोरखपुर हॉस्पिटल", "गोरखपुर एड्रेस", "गोरखपुर का पता", "गोरखपुर कहाँ"
LANG_ALIASES: गोरखपुर अस्पताल, मेडिकल कॉलेज रोड, झुंगिया बाज़ार, गोरखपुर का पता
---

## Regency Hospital — Gorakhpur

The network's eastern UP flagship, established **2010**.

- **Address:** Medical College Road, Jhungia Bazar, Gorakhpur, Uttar Pradesh — **273013**.
- **Phone:** **9228052805** · **08090578811** (Gorakhpur reception).
- **Email:** info.gkp@regencyhealthcare.in
- **Capacity:** **250+ beds**, multiple specialized ICU beds, **8 modular Operation Theaters**, 24×7 emergency.
- **Focus:** advanced Medical & Surgical Oncology (integrated **PET-CT** scan systems), Minimally Invasive Urology, Complex Polytrauma Management.
- **Specialties:** Cardiology, Neurology, Orthopedics, Oncology, Gastroenterology, Nephrology, Pulmonology, Pediatrics, OB-GYN, Critical Care, Internal Medicine, Urology, ENT, Ophthalmology, Dermatology.

Serves Gorakhpur city + the surrounding eastern Uttar Pradesh region.

---
CHUNK_ID: RH-FACILITY-KANNAUJ
INTENT: regency_info
KEYWORDS: kannauj, regency clinic kannauj, kazi tola, satellite, pin code, pincode, 209725, 08381833324, 083818 33324
TRIGGERS: "regency kannauj", "address kannauj", "kannauj address", "phone kannauj", "pin code kannauj", "kannauj pin code", "kannauj pincode", "kannauj pin", "209725", "kazi tola", "kannauj ka pata", "kannauj ka address", "kannauj kahan", "kannauj mein hospital", "kannauj hospital kahan", "kannauj hospital", "kannauj address", "hospital in kannauj", "कन्नौज हॉस्पिटल", "कन्नौज एड्रेस", "कन्नौज का पता", "कन्नौज कहाँ"
LANG_ALIASES: कन्नौज क्लिनिक, काज़ी टोला, कन्नौज का पता, कन्नौज क्लिनिक का पता, कन्नौज पिन कोड
---

## Regency Clinic — Kannauj

A satellite OPD clinic that extends Regency's reach to the Kannauj region for routine consultations and specialist follow-ups.

- **Address:** Kazi Tola, Kannauj, Uttar Pradesh — **209725**.
- **Phone:** **9228052805** · **08381833324**.
- **Email:** info.rck@regencyhealthcare.in
- **Best for:** OPD consultations, prescription refills, lab sample collection, follow-ups for patients treated at the main Kanpur facilities.

---
CHUNK_ID: RH-SPECIALTIES-001
INTENT: regency_info, appointment
KEYWORDS: specialties, departments, cardiology, oncology, neurology, orthopaedics, paediatrics, gynaecology, nephrology, services, urology, ent, dental, dermatology, list of specialties
TRIGGERS: "what specialties", "departments", "what do you treat", "list of specialties", "which doctors", "services offered", "what specialties do you have"
LANG_ALIASES: विभाग, स्पेशलिटी, क्या इलाज, सेवाएँ
---

## Specialties available across the Regency network

The network offers **23 medical specialties**. Live doctor counts shown are from the appointment system today.

**Cardiac + Vascular**
- Cardiology — heart conditions, blood pressure, chest pain.
- Cardiothoracic / Cardiac Surgery — bypass, valve replacement (Kanpur, Lucknow).

**Cancer Care**
- Oncology — medical oncology, chemotherapy. PET-CT available at Kanpur Tower-2.

**Brain + Nerves**
- Neurology — stroke, epilepsy, headache, nerve disorders.
- Neurosurgery — brain + spine surgery.

**Bones + Joints**
- Orthopedics — fractures, joint replacement, sports injuries.
- Rheumatology — arthritis, autoimmune joint disease.

**Kidney + Urology**
- Nephrology — kidney disease, dialysis, transplant (Regency Renal Sciences specialty hospital in Kanpur).
- Urology — bladder, prostate, stones.

**Digestive**
- Gastroenterology — endoscopy, ERCP, liver disease.
- Surgical Gastroenterology / GI Surgery — HPB, colorectal (Kanpur Tower-2 focus).

**Lungs + Chest**
- Pulmonology — asthma, COPD, TB.

**Hormones + Metabolism**
- Endocrinology — diabetes, thyroid, hormonal disorders.

**Women + Children**
- Gynecology / Obstetrics — women's health, pregnancy.
- Pediatrics — newborn to adolescent care.

**Skin / Eye / ENT / Dental**
- Dermatology · Ophthalmology · ENT · Dentistry.

**Surgery + Reconstruction**
- General Medicine · Plastic Surgery.

**Diagnostics + Support**
- Pathology · Radiology (incl. PET-CT, MRI, CT) · Blood Bank · Emergency Medicine + Critical Care.

To find a doctor in any specialty at any city ask me "find a cardiologist in Lucknow" or "ENT in Gorakhpur" — I'll list matches with ratings, fees, and next available slot.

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
