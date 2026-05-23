<!--
  REGENCY HEALTHCARE — ARIA AI KNOWLEDGE BASE
  ============================================
  Optimised for Vectorless RAG (BM25 / TF-IDF / LangChain BM25Retriever).

  CHUNK DESIGN CONTRACT
  ─────────────────────
  Every section between --- delimiters is one retrievable chunk.
  Each chunk is FULLY SELF-CONTAINED — no pronoun references to other chunks.
  Each chunk carries:
    · CHUNK_ID     : stable unique key for deterministic lookup
    · INTENT       : one or more LangGraph intent labels it satisfies
    · KEYWORDS     : comma-separated high-signal BM25 terms
    · TRIGGERS     : exact user phrasings that should surface this chunk
    · LANG_ALIASES : Hindi / regional keyword equivalents for multilingual BM25
  Retriever config (LangChain):
    BM25Retriever.from_documents(docs, k=3)
    Each ## section → one Document(page_content=body, metadata=frontmatter)
-->

---
CHUNK_ID: RH-IDENTITY-001
INTENT: greeting, regency_info, general
KEYWORDS: regency healthcare, hospital, kanpur, lucknow, gorakhpur, uttar pradesh, north india, superspeciality, multi-specialty, bharose ka specialist, 29 years, 240 doctors, 7 centres
TRIGGERS: "what is regency", "tell me about regency", "who are you", "regency hospital", "regency healthcare", "about regency", "regency kya hai"
LANG_ALIASES: रीजेंसी हेल्थकेयर, अस्पताल, कानपुर, लखनऊ, गोरखपुर, भरोसे का स्पेशलिस्ट
---

## About Regency Healthcare

Regency Healthcare is a multi-superspeciality hospital network — one of North India's most trusted healthcare institutions with 29+ years of excellence. It operates 7 centres across Kanpur, Lucknow, and Gorakhpur in Uttar Pradesh.

- **Tagline**: "Bharose Ka Specialist" — The Trusted Specialist
- **Doctors**: 240+ specialists across 29 medical departments
- **Cities**: Kanpur (5 centres), Lucknow (1 centre), Gorakhpur (1 centre)
- **Emergency (24×7 Toll-Free)**: 0512-308111
- **Appointment Helpline**: 92 2805 2805
- **Website**: https://regencyhealthcare.in

Regency Healthcare is NABH-accredited and complies with India's DPDP Act 2023 for patient data privacy.

---
CHUNK_ID: RH-EMERGENCY-001
INTENT: emergency
KEYWORDS: emergency, ambulance, urgent care, accident, trauma, heart attack, stroke, unconscious, bleeding, critical, 0512-308111, 24x7, emergency helpline
TRIGGERS: "emergency", "ambulance", "urgent", "heart attack", "stroke", "accident", "not breathing", "unconscious", "bleeding", "critical condition", "help fast", "jaldi doctor chahiye"
LANG_ALIASES: आपातकाल, एम्बुलेंस, दुर्घटना, हार्ट अटैक, स्ट्रोक, जरूरी, इमरजेंसी
---

## Emergency & Ambulance Services

⚠️ **FOR ANY MEDICAL EMERGENCY — CALL IMMEDIATELY:**

**🚑 0512-308111** (24×7 · Toll-Free · Ambulance + Trauma)

- Ambulance service: available 24 hours, 7 days, all 365 days
- Trauma and emergency care centres: Tower 1 Kanpur, Lucknow centre
- ICU and ventilator support available on arrival
- Do NOT attempt to self-diagnose — call the helpline immediately

Emergency departments are equipped with:
- 4 fully equipped operation theatres (24×7)
- Cardiac care unit, neurological emergency response
- Blood bank on-site (24×7)
- Critical care specialists on call round-the-clock

---
CHUNK_ID: RH-LOCATION-KANPUR-001
INTENT: regency_info, location
KEYWORDS: kanpur, location, address, centre, hospital address, tower 1, tower 2, govind nagar, renal, kakadeo, kanpur centre, how to reach, directions
TRIGGERS: "kanpur", "where is regency", "address", "location", "how to reach", "hospital ka address", "kanpur centre", "tower 1", "tower 2", "govind nagar", "renal hospital"
LANG_ALIASES: कानपुर, पता, स्थान, अस्पताल का पता, टॉवर
---

## Hospital Locations — Kanpur (5 Centres)

**1. Regency Hospital — Tower 1 (Main Campus)**
- Address: A-2/39, Vinayak Nagar, Kakadeo, Kanpur – 208025
- Services: Full multi-specialty, emergency, ICU, all OPDs, pharmacy
- Parking: Dedicated parking available

**2. Regency Cancer & Gastro Care Centre — Tower 2**
- Location: Adjacent to Tower 1, Kakadeo, Kanpur
- Speciality: Oncology, Gastroenterology, PET CT Scan

**3. Regency Superspeciality Clinic**
- Focus: Outpatient consultations, specialist OPDs

**4. Regency Renal Sciences Hospital**
- Speciality: Nephrology, 24×7 dialysis, kidney transplant programme

**5. Regency Hospital, Govind Nagar**
- Services: General medicine, surgery, emergency

Appointment / directions helpline: **92 2805 2805**

---
CHUNK_ID: RH-LOCATION-LUCKNOW-001
INTENT: regency_info, location
KEYWORDS: lucknow, location, address, lucknow centre, lucknow hospital, multi specialty lucknow
TRIGGERS: "lucknow", "lucknow hospital", "regency lucknow", "lucknow centre", "lucknow address", "lucknow mein"
LANG_ALIASES: लखनऊ, लखनऊ अस्पताल, लखनऊ केंद्र
---

## Hospital Locations — Lucknow (1 Centre)

**Regency Multi Super Speciality Hospital, Lucknow**
- Full multi-specialty services including OPD, IPD, diagnostics
- All major departments available
- Emergency: 0512-308111

For address and directions: Call **92 2805 2805**

---
CHUNK_ID: RH-LOCATION-GORAKHPUR-001
INTENT: regency_info, location
KEYWORDS: gorakhpur, location, gorakhpur hospital, gorakhpur centre, oncology gorakhpur, new centre
TRIGGERS: "gorakhpur", "gorakhpur hospital", "regency gorakhpur", "gorakhpur centre", "gorakhpur mein"
LANG_ALIASES: गोरखपुर, गोरखपुर अस्पताल, गोरखपुर केंद्र
---

## Hospital Locations — Gorakhpur (1 Centre)

**Regency Hospital, Gorakhpur**
- Services: Oncology (newly launched), general medicine, surgery
- Emergency: 0512-308111

For appointment and directions: Call **92 2805 2805**

---
CHUNK_ID: RH-DEPT-CARDIAC-001
INTENT: regency_info, department
KEYWORDS: cardiology, cardiac surgery, heart, angioplasty, pacemaker, valve, bypass, CABG, ECG, echo, TMT, catheterization, angiography, heart disease, heart attack, chest pain, cardiologist, heart specialist
TRIGGERS: "heart", "cardiology", "cardiac", "angioplasty", "pacemaker", "bypass surgery", "CABG", "chest pain", "heart specialist", "cardiologist", "dil ka doctor", "dil ki bimari"
LANG_ALIASES: हृदय, दिल, कार्डियोलॉजी, कार्डियक सर्जरी, हार्ट अटैक, एंजियोप्लास्टी, पेसमेकर
---

## Department — Cardiology & Cardiac Surgery

Regency Healthcare provides complete end-to-end cardiac care under one roof.

**Cardiology (Non-Surgical)**
- ECG, 2D Echo, stress test (TMT), Holter monitoring
- Cardiac catheterization and angiography
- Pacemaker implantation and management
- Heart failure management

**Cardiac Surgery**
- Coronary artery bypass (CABG)
- Valve replacement and repair
- Angioplasty and stenting
- Congenital heart defect corrections

Available at: Tower 1 Kanpur, Lucknow centre
Book cardiac OPD: **92 2805 2805**

---
CHUNK_ID: RH-DEPT-CANCER-001
INTENT: regency_info, department
KEYWORDS: cancer, oncology, chemotherapy, radiation, tumour, tumor, PET CT, biopsy, breast cancer, lung cancer, blood cancer, leukemia, lymphoma, cancer treatment, cancer specialist, oncologist
TRIGGERS: "cancer", "oncology", "chemotherapy", "radiation", "tumor", "tumour", "PET CT", "cancer treatment", "cancer doctor", "cancer specialist", "cancer hospital", "cancer ki bimari"
LANG_ALIASES: कैंसर, ऑन्कोलॉजी, कीमोथेरेपी, रेडिएशन, ट्यूमर, कैंसर का इलाज
---

## Department — Cancer Care & Oncology

Regency Cancer & Gastro Care Centre (Tower 2, Kanpur) offers multidisciplinary, round-the-clock cancer management.

**Services**
- Medical oncology: chemotherapy, immunotherapy, targeted therapy
- Radiation oncology: radiotherapy planning and delivery
- Surgical oncology: tumour resection, reconstructive procedures
- PET CT Scan: cancer staging, treatment response monitoring
- Cancer screening packages (tumour markers + imaging)

**Tumour types treated**: breast, lung, GI, blood cancers (leukaemia, lymphoma), gynaecological, head & neck, urological, neurological

**Location**: Tower 2, Kakadeo, Kanpur + Gorakhpur (newly launched)
Appointment: **92 2805 2805**

---
CHUNK_ID: RH-DEPT-NEURO-001
INTENT: regency_info, department
KEYWORDS: neurology, neurosurgery, brain, spine, stroke, epilepsy, headache, parkinson, migraine, brain tumour, brain tumor, spinal cord, micro neurosurgery, neurologist, neurosurgeon, MRI brain, CT scan brain
TRIGGERS: "brain", "neurology", "neurosurgery", "stroke", "epilepsy", "seizure", "headache", "migraine", "parkinson", "brain tumor", "spine", "spinal", "neurologist", "dimaag", "brain ka doctor"
LANG_ALIASES: मस्तिष्क, दिमाग, न्यूरोलॉजी, न्यूरोसर्जरी, स्ट्रोक, मिर्गी, सिरदर्द
---

## Department — Neurology & Neuro Surgery

**Neurology (Medical)**
- Stroke diagnosis and management (clot-busting, rehabilitation)
- Epilepsy and seizure disorders
- Parkinson's disease, movement disorders
- Migraine and chronic headache management
- Nerve conduction studies (NCS), EEG
- In-house MRI and CT scan for rapid diagnosis

**Neuro Surgery**
- Brain tumour resection (micro-neurosurgical techniques)
- Spinal cord surgery: disc herniation, spinal stenosis
- Vascular lesions: aneurysm clipping, AVM management
- Deep brain stimulation (DBS)

Available at: Tower 1 Kanpur, Lucknow centre
Appointment: **92 2805 2805**

---
CHUNK_ID: RH-DEPT-KIDNEY-001
INTENT: regency_info, department
KEYWORDS: nephrology, kidney, dialysis, renal, kidney transplant, kidney failure, kidney stone, PCNL, ESWL, lithotripsy, urology, urologist, UTI, prostate, bladder, urinary tract
TRIGGERS: "kidney", "dialysis", "nephrology", "renal", "kidney stone", "kidney failure", "kidney transplant", "urology", "urologist", "UTI", "prostate", "bladder", "ESWL", "gurdeh", "kidney ki bimari"
LANG_ALIASES: गुर्दा, किडनी, डायलिसिस, नेफ्रोलॉजी, किडनी ट्रांसप्लांट, पथरी, यूरोलॉजी
---

## Department — Kidney Care, Nephrology & Urology

**Nephrology**
- Chronic kidney disease (CKD) management
- Glomerulonephritis, nephrotic syndrome
- 24×7 haemodialysis at Regency Renal Sciences Hospital, Kanpur
- Kidney transplant programme (donor + recipient workup, surgery)

**Urology**
- Kidney and ureteric stones: ESWL (non-invasive), PCNL, URS
- Prostate disorders (BPH, prostate cancer)
- Bladder conditions, urinary incontinence
- Urinary tract infections (UTI)
- Robotic-assisted urological surgery

**Dedicated Centre**: Regency Renal Sciences Hospital, Kanpur
Dialysis bookings and transplant enquiries: **92 2805 2805**

---
CHUNK_ID: RH-DEPT-GYNAEC-001
INTENT: regency_info, department
KEYWORDS: gynaecology, obstetrics, IVF, fertility, pregnancy, delivery, fetal medicine, high risk pregnancy, IVF centre, SET IVF, AI IVF, female doctor, woman health, gynecologist, maternity, caesarean
TRIGGERS: "pregnancy", "delivery", "IVF", "fertility", "gynaecology", "gynecology", "maternity", "caesarean", "C-section", "fetal", "infertility", "woman health", "mahila doctor", "garbh", "prasav"
LANG_ALIASES: स्त्री रोग, प्रसूति, आईवीएफ, गर्भावस्था, प्रसव, बांझपन, महिला स्वास्थ्य, भ्रूण
---

## Department — Gynaecology & Obstetrics

**Obstetrics & Maternity**
- Normal delivery and caesarean section (C-section)
- High-risk pregnancy monitoring
- Fetal medicine and anomaly scans
- Postpartum care

**IVF & Fertility**
- Regency SET IVF Centre — UP's first AI-powered Single Embryo Transfer IVF (launched March 2026)
- IUI, IVF, ICSI, embryo cryopreservation
- Male and female infertility workup

**Gynaecological Surgery**
- Laparoscopic hysterectomy, myomectomy
- Ovarian cysts, endometriosis management
- Pediatric and adolescent gynaecology

Available at: Kanpur Tower 1, Lucknow centre
Appointment: **92 2805 2805**

---
CHUNK_ID: RH-DEPT-ORTHO-001
INTENT: regency_info, department
KEYWORDS: orthopaedics, orthopedics, bone, joint, knee, hip, replacement, fracture, sports injury, spine, back pain, arthritis, orthopaedic surgeon, physiotherapy
TRIGGERS: "bone", "joint", "knee", "hip replacement", "fracture", "ortho", "orthopaedic", "orthopedic", "sports injury", "back pain", "arthritis", "joint pain", "haddi", "joint ka dard"
LANG_ALIASES: हड्डी, जोड़, घुटना, कूल्हा, फ्रैक्चर, आर्थराइटिस, ऑर्थोपेडिक्स
---

## Department — Orthopaedics & Physiotherapy

**Orthopaedics**
- Total knee replacement (TKR) and total hip replacement (THR)
- Arthroscopic (keyhole) surgery for shoulder, knee, ankle
- Sports injury management: ligament tears (ACL/PCL), meniscus
- Fracture care: closed, open, complex pelvic and acetabular fractures
- Spinal surgery: disc herniation, deformity correction, scoliosis
- Paediatric orthopaedics

**Physiotherapy & Rehabilitation**
- Post-surgical rehabilitation (joint replacement, spine)
- Neuro-rehabilitation (stroke, Parkinson's)
- Sports rehabilitation
- Pain management (TENS, ultrasound therapy)

Available at: All Kanpur centres, Lucknow centre
Appointment: **92 2805 2805**

---
CHUNK_ID: RH-DEPT-PAEDS-001
INTENT: regency_info, department
KEYWORDS: pediatrics, paediatrics, child, children, baby, neonatal, NICU, newborn, vaccination, child health, children specialist, paediatrician, pediatrician
TRIGGERS: "child", "baby", "children", "pediatric", "paediatric", "newborn", "NICU", "vaccination", "child doctor", "baccha", "bachcha doctor", "neonatal"
LANG_ALIASES: बच्चा, शिशु, बाल रोग, बाल चिकित्सक, नवजात, टीकाकरण
---

## Department — Paediatrics & Neonatology

- Full paediatric OPD and IPD care for children (0–18 years)
- Neonatal ICU (NICU): advanced care for premature and critically ill newborns
- Well-baby clinics, growth monitoring, nutrition counselling
- Vaccination programmes (all national + optional vaccines)
- Paediatric surgery for congenital conditions
- Child respiratory care, paediatric cardiology referrals

Available at: Kanpur Tower 1, Lucknow centre
Appointment: **92 2805 2805**

---
CHUNK_ID: RH-DEPT-DIAGNOSTICS-001
INTENT: regency_info, department, lab_report
KEYWORDS: lab, pathology, blood test, MRI, CT scan, X-ray, ultrasound, PET CT, radiology, diagnostic, report, test, CBC, lipid profile, blood sugar, microbiology, culture
TRIGGERS: "blood test", "MRI", "CT scan", "X-ray", "ultrasound", "lab test", "diagnostic", "pathology", "report", "test result", "scan", "khoon ki jaanch", "MRI kahan"
LANG_ALIASES: खून की जांच, एमआरआई, सीटी स्कैन, एक्स-रे, अल्ट्रासाउंड, रिपोर्ट, डायग्नोस्टिक
---

## Diagnostics — Lab, Radiology & Pathology

**Pathology Laboratory**
- CBC, liver function (LFT), kidney function (KFT), thyroid (TSH/T3/T4)
- Lipid profile, blood sugar (fasting/PP/HbA1c)
- Urine routine/microscopy, stool examination
- Biopsy, cytology (FNAC), PAP smear

**Radiology / Imaging**
- MRI (1.5T and 3T), CT scan (multi-slice), X-ray (digital)
- Ultrasound and colour Doppler, mammography
- PET CT Scan (Tower 2, Kanpur) — cancer staging and neurological disorders
- Fluoroscopy, IVP

**Microbiology**
- Blood culture, urine culture, wound swab
- Sensitivity testing (antibiogram)
- TB diagnostics, COVID-19 and respiratory panels

**Online Reports**: labreport.regencyhealth.co.in
**Home Sample Collection**: Call 92 2805 2805

---
CHUNK_ID: RH-LAB-REPORT-001
INTENT: lab_report
KEYWORDS: lab report, online report, download report, report download, lab result, test result, blood report, check report, view report, patient portal report
TRIGGERS: "lab report", "check my report", "download report", "test result", "blood report", "where is my report", "report kahan milega", "report dekhna hai", "online report"
LANG_ALIASES: लैब रिपोर्ट, रिपोर्ट डाउनलोड, टेस्ट रिजल्ट, रिपोर्ट देखना
---

## Lab Reports — How to Access

**Online Portal (Fastest)**
- URL: **labreport.regencyhealth.co.in**
- Login with your registered mobile number and OTP
- Reports are typically available within 4–6 hours of sample collection
- Critical values are flagged automatically

**Patient Portal**
- Log in at regencyhealthcare.in → Patient Portal
- Navigate to: Lab Reports section
- Supports viewing, downloading, and sharing reports

**In-Person / Helpline**
- Visit the Pathology counter at any Regency centre
- Call 92 2805 2805 and request report dispatch by SMS/WhatsApp

**Home Sample Collection**
- Call 92 2805 2805 to schedule a home collection
- Reports delivered to portal and via SMS link

---
CHUNK_ID: RH-APPOINTMENT-001
INTENT: appointment
KEYWORDS: appointment, book appointment, consult, doctor appointment, OPD, schedule, when to visit, how to book, consultation, doctor visit, book a slot
TRIGGERS: "book appointment", "appointment", "consult a doctor", "see a doctor", "OPD", "book doctor", "appointment kaise lein", "appointment chahiye", "doctor se milna hai"
LANG_ALIASES: अपॉइंटमेंट, डॉक्टर से मिलना, बुकिंग, परामर्श, ओपीडी
---

## Appointment Booking

**3 Ways to Book**

1. **Call (Fastest)**: 92 2805 2805
   - Available: Monday–Saturday, 8 AM – 8 PM
   - Mention: department, preferred doctor (if known), preferred centre

2. **Online**: https://regencyhealthcare.in
   - Click "Book Appointment" → select city → department → doctor → date/time

3. **Walk-in**: Available at all 7 centres. Token system at reception.

**OPD Timings**: 9:00 AM – 6:00 PM, Monday to Saturday
**Emergency OPD**: 24×7

**What to Bring**
- Photo ID (Aadhar / PAN / Passport)
- Previous medical records, prescriptions, test reports
- Insurance card (if claiming cashless)

**Second Opinion**: Available — call 92 2805 2805

---
CHUNK_ID: RH-BILLING-001
INTENT: billing
KEYWORDS: billing, payment, insurance, cashless, cost, fees, doctor fees, consultation fee, UPI, cash, EMI, Ayushman Bharat, invoice, bill, payment modes
TRIGGERS: "billing", "payment", "fees", "how much", "cost", "insurance", "cashless", "EMI", "bill", "invoice", "Ayushman Bharat", "fees kitna", "payment kaise karein"
LANG_ALIASES: बिलिंग, भुगतान, फीस, बीमा, कैशलेस, लागत, ईएमआई
---

## Billing & Payments

**Payment Modes Accepted**
- Cash, credit/debit card, UPI (Google Pay, PhonePe, Paytm)
- Net banking, insurance (TPA cashless)
- EMI available for major procedures and surgeries

**Insurance & Cashless**
- Empanelled with major insurance companies (TPA cashless network)
- Ayushman Bharat PMJAY — call 92 2805 2805 to verify current status
- CGHS, ECHS also supported

**For Billing Queries**
- Billing helpline: 92 2805 2805 (Option for billing desk)
- Billing counters: available at each centre, 8 AM – 8 PM
- Itemised invoice available via Patient Portal: regencyhealthcare.in

**Financial Counsellor**: Available for large procedures — request at admission desk

---
CHUNK_ID: RH-HEALTH-PACKAGES-001
INTENT: regency_info, appointment
KEYWORDS: health package, health checkup, preventive checkup, full body checkup, executive checkup, wellness package, master health check, annual checkup, cardiac package, cancer screening, woman wellness
TRIGGERS: "health package", "health checkup", "full body checkup", "preventive", "executive package", "annual checkup", "cancer screening", "cardiac package", "woman wellness", "health jaanch"
LANG_ALIASES: हेल्थ पैकेज, स्वास्थ्य जांच, पूरे शरीर की जांच, वार्षिक जांच, कैंसर स्क्रीनिंग
---

## Health Packages — Preventive Checkups

| Package | Key Tests Included |
|---|---|
| **Basic Health Check** | CBC, lipid profile, blood sugar, ECG, urine routine |
| **Comprehensive Executive** | Full body + cardiac screening + ultrasound abdomen |
| **Woman Wellness** | Gynaecological exam + thyroid + breast screening + PAP smear |
| **Cardiac Package** | Echo, TMT (stress test), lipid + cardiac enzymes, ECG |
| **Cancer Screening** | Tumour markers (PSA, CA-125, CEA) + targeted imaging |
| **Diabetic Care Pack** | HbA1c, kidney/liver function, eye check, foot assessment |
| **Senior Citizen Pack** | Bone density, prostate/gynaecological screening + full labs |

Packages available at: All Kanpur centres, Lucknow centre
To book: Call **92 2805 2805** or visit regencyhealthcare.in

---
CHUNK_ID: RH-ADVANCED-SERVICES-001
INTENT: regency_info, department
KEYWORDS: robotic surgery, robotic, laparoscopic, minimally invasive, PET CT, IVF AI, SET IVF, ESWL, lithotripsy, PCNL, URS, kidney stone treatment, home sample, teleconsultation
TRIGGERS: "robotic surgery", "robotic", "minimally invasive", "PET CT", "AI IVF", "SET IVF", "ESWL", "kidney stone removal", "home sample", "teleconsultation", "advanced treatment"
LANG_ALIASES: रोबोटिक सर्जरी, न्यूनतम इनवेसिव, पीईटी सीटी, एआई आईवीएफ, पथरी का इलाज
---

## Advanced & Special Services

| Service | Details |
|---|---|
| **Robotic Surgery** | Urology, GI, gynaecology — smaller incisions, faster recovery |
| **PET CT Scan** | Cancer staging + neurological workup (Tower 2, Kanpur) |
| **AI-Powered SET IVF** | UP's first — Single Embryo Transfer with AI embryo selection (launched March 2026) |
| **ESWL (Lithotripsy)** | Non-invasive kidney stone fragmentation |
| **PCNL** | Percutaneous nephrolithotomy for complex kidney stones |
| **URS** | Ureteroscopic stone removal |
| **Home Sample Collection** | Lab samples collected at your home |
| **Teleconsultation** | Follow-up consultations via video call |
| **24×7 Pharmacy** | In-hospital pharmacy stocked for all inpatient needs |
| **Blood Bank** | 24×7, all blood components available |

For any of the above: Call **92 2805 2805**

---
CHUNK_ID: RH-PATIENT-PORTAL-001
INTENT: lab_report, billing, regency_info
KEYWORDS: patient portal, portal login, portal access, OTP login, portal features, view prescriptions, view reports, portal website, mobile OTP, portal kaise use karein
TRIGGERS: "patient portal", "portal login", "how to use portal", "portal access", "view prescriptions online", "view reports online", "portal kaise chalayein"
LANG_ALIASES: पेशेंट पोर्टल, पोर्टल लॉगिन, ऑनलाइन रिपोर्ट, ऑनलाइन पर्चा
---

## Patient Portal — How to Use

**URL**: regencyhealthcare.in → Patient Portal

**Login Method**
- Enter registered mobile number → receive OTP → login
- No password required — OTP-only for security

**Features Available in the Portal**
- 📋 View and download lab reports
- 📅 Track upcoming appointments
- 💊 View active prescriptions and refill status
- 🧾 Access billing invoices and payment history
- 🔔 Notifications for reports ready, appointment reminders
- 📂 Complete health history

**Separate Lab Report Portal**: labreport.regencyhealth.co.in

**Support**: Call 92 2805 2805 if unable to login

---
CHUNK_ID: RH-COMPLIANCE-001
INTENT: compliance, privacy, consent
KEYWORDS: privacy, data protection, DPDP, NABH, consent, personal data, health data, patient rights, data privacy, data delete, DPDP Act 2023, digital personal data
TRIGGERS: "privacy", "data protection", "consent", "DPDP", "personal data", "my data", "data delete", "NABH", "patient rights", "mera data", "privacy policy"
LANG_ALIASES: गोपनीयता, डेटा सुरक्षा, सहमति, व्यक्तिगत डेटा, मरीज अधिकार
---

## Data Privacy & Compliance

Regency Healthcare complies with:
- **DPDP Act 2023** (India's Digital Personal Data Protection Act)
- **NABH** patient privacy and confidentiality standards
- **IT Act 2000** data security provisions

**Patient Rights**
- Right to access your personal health data
- Right to correction of inaccurate records
- Right to erasure of data (subject to legal retention requirements)
- Right to know how your data is used

**How Aria Uses Your Data**
- Name and phone number are used ONLY for appointment booking and session purposes
- Aria does NOT store health conversations beyond the current session
- No data is shared with third parties without explicit patient consent
- Consent is required before Aria collects any personal details

**Contact for Data Requests**: 92 2805 2805 (ask for Data Privacy Officer)

---
CHUNK_ID: RH-OPD-TIMINGS-001
INTENT: regency_info, appointment
KEYWORDS: OPD timing, OPD hours, when to visit, clinic timing, opening hours, what time, hospital timing, working hours, consultation hours
TRIGGERS: "timing", "OPD timing", "what time", "when is OPD", "hospital open", "working hours", "clinic hours", "kab khulta hai", "OPD ka time"
LANG_ALIASES: समय, ओपीडी समय, अस्पताल खुलने का समय, काम का समय
---

## OPD Timings & Hospital Hours

| Service | Days | Hours |
|---|---|---|
| OPD (all departments) | Monday – Saturday | 9:00 AM – 6:00 PM |
| Emergency & Trauma | All 7 days | 24 hours |
| ICU / CCU | All 7 days | 24 hours |
| Pharmacy | All 7 days | 24 hours |
| Blood Bank | All 7 days | 24 hours |
| Dialysis | All 7 days | 24 hours |
| Pathology / Lab | All 7 days | 24 hours (urgent tests) |

**Sunday OPD**: Emergency OPD only on Sundays.
**Public Holidays**: Emergency services fully operational. OPD may vary — call 92 2805 2805 to confirm.

---
CHUNK_ID: RH-FAQ-GENERAL-001
INTENT: regency_info, greeting, general
KEYWORDS: FAQ, common questions, general queries, second opinion, parking, language, staff language, Hindi, English, doctor list, how many doctors
TRIGGERS: "FAQ", "questions", "second opinion", "parking", "language support", "how many doctors", "doctor list", "staff speak hindi", "help"
LANG_ALIASES: सामान्य प्रश्न, पार्किंग, दूसरी राय, डॉक्टरों की संख्या
---

## Frequently Asked Questions

**Q: How many doctors does Regency have?**
A: 240+ specialist doctors across 29 medical departments.

**Q: Can I get a second opinion?**
A: Yes. Second opinion consultations are available. Call 92 2805 2805.

**Q: Is parking available?**
A: Yes — dedicated parking at Tower 1 (Kanpur) and the Lucknow centre.

**Q: What languages do staff speak?**
A: Hindi and English at all centres. Regional support available at city-specific locations.

**Q: Is dialysis available 24×7?**
A: Yes, at Regency Renal Sciences Hospital, Kanpur.

**Q: Does Regency have a dedicated children's hospital?**
A: Regency has a dedicated Paediatrics and Neonatology department with NICU.

**Q: Is teleconsultation available?**
A: Yes, for follow-up consultations. Call 92 2805 2805 to schedule.

**Q: Does Regency accept Ayushman Bharat?**
A: Call 92 2805 2805 to confirm current insurance empanelment status.

**Q: How long does it take to get lab reports?**
A: Routine reports: 4–6 hours. Urgent (STAT): 1–2 hours. Culture reports: 48–72 hours.

**Q: Is COVID vaccination available?**
A: Yes. Call 92 2805 2805 for current slot availability.

**Q: What is the cost of consultation?**
A: Fees vary by department and specialist. Call 92 2805 2805 for current fee details.
