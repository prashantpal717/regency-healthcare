/**
 * MSW handlers for the doctor portal (`/api/doctor/*`).
 *
 * Provides a fully functional mock backend for the entire doctor portal
 * so the frontend can be developed without running the real backend.
 *
 * In-memory seed stores include:
 * - **Queue**: 12 patients with varied statuses and wait times.
 * - **Canvas**: 3 detailed patient records (vitals, meds, history).
 * - **Notes**: 3 seed clinical notes (draft, pending, finalised).
 * - **Prescriptions**: 1 signed prescription.
 * - **IPD**: 3 admissions (2 admitted, 1 discharged).
 * - **Schedule**: dynamically generated 7-day slot grid.
 *
 * AI endpoints (brief, SOAP, drug interaction, discharge summary)
 * simulate SSE streaming with `ReadableStream` and realistic delays.
 *
 * All response shapes match the TypeScript interfaces in `lib/api.ts`
 * exactly — if a shape drifts, the TS compiler catches it.
 */

import { http, HttpResponse } from "msw";

import type {
  DoctorQueue,
  QueueAppointment,
  QueueStatus,
  EmergencyInsertRequest,
  PatientCanvas,
  CanvasVital,
  CanvasMedication,
  CanvasVisit,
  ClinicalNote,
  CreateNoteRequest,
  UpdateNoteDraftRequest,
  AmendNoteRequest,
  AIBriefRequest,
  AISoapRequest,
  DrugInteractionRequest,
  DrugInteractionResult,
  Prescription,
  CreatePrescriptionRequest,
  IPDAdmission,
  IPDAdmissionDetail,
  DischargeSummary,
  ScheduleSlot,
  ScheduleSlotStatus,
  ScheduleDay,
  DoctorSchedule,
  ToggleSlotRequest,
  BlockRangeRequest,
  DoctorNotification,
  DoctorNotificationType,
  ClinicalTemplate,
  TemplateSpecialty,
} from "@/lib/api";

// ── In-memory queue (mutable across the session) ─────────────────────────────
const TODAY = new Date().toISOString().slice(0, 10);

function todayAt(hour: number, minute: number = 0): string {
  const d = new Date();
  d.setHours(hour, minute, 0, 0);
  return d.toISOString();
}

function minutesAgo(n: number): number {
  return Math.max(0, n);
}

const queue: QueueAppointment[] = [
  {
    id: "apt-1",  token: 1, patient_id: "p-101", patient_name: "Ramesh Kumar",
    patient_age: 52, patient_gender: "M",
    chief_complaint: "Chest pain on exertion, x3 days",
    status: "DONE", wait_minutes: 0,
    scheduled_at: todayAt(9, 0), is_emergency: false, emergency_reason: null,
  },
  {
    id: "apt-2", token: 2, patient_id: "p-102", patient_name: "Sunita Devi",
    patient_age: 47, patient_gender: "F",
    chief_complaint: "Bilateral knee pain, worse on stairs",
    status: "DONE", wait_minutes: 0,
    scheduled_at: todayAt(9, 15), is_emergency: false, emergency_reason: null,
  },
  {
    id: "apt-3", token: 3, patient_id: "p-103", patient_name: "Arun Sharma",
    patient_age: 34, patient_gender: "M",
    chief_complaint: "Fever 3 days, body ache, mild cough",
    status: "IN_CONSULT", wait_minutes: minutesAgo(8),
    scheduled_at: todayAt(9, 30), is_emergency: false, emergency_reason: null,
  },
  {
    id: "apt-4", token: 4, patient_id: "p-104", patient_name: "Meera Patel",
    patient_age: 61, patient_gender: "F",
    chief_complaint: "Follow-up: hypertension, refill needed",
    status: "ARRIVED", wait_minutes: minutesAgo(12),
    scheduled_at: todayAt(9, 45), is_emergency: false, emergency_reason: null,
  },
  {
    id: "apt-5", token: 5, patient_id: "p-105", patient_name: "Vikram Yadav",
    patient_age: 28, patient_gender: "M",
    chief_complaint: "Palpitations on exertion, occasional dizziness",
    status: "ARRIVED", wait_minutes: minutesAgo(20),
    scheduled_at: todayAt(10, 0), is_emergency: false, emergency_reason: null,
  },
  {
    id: "apt-6", token: 6, patient_id: "p-106", patient_name: "Lakshmi Iyer",
    patient_age: 45, patient_gender: "F",
    chief_complaint: "Acid reflux, epigastric discomfort post meals",
    status: "WAITING", wait_minutes: minutesAgo(5),
    scheduled_at: todayAt(10, 15), is_emergency: false, emergency_reason: null,
  },
  {
    id: "apt-7", token: 7, patient_id: "p-107", patient_name: "Rajesh Gupta",
    patient_age: 56, patient_gender: "M",
    chief_complaint: "Diabetes review, sugar logs in",
    status: "WAITING", wait_minutes: 0,
    scheduled_at: todayAt(10, 30), is_emergency: false, emergency_reason: null,
  },
  {
    id: "apt-8", token: 8, patient_id: "p-108", patient_name: "Pooja Singh",
    patient_age: 31, patient_gender: "F",
    chief_complaint: "Migraine, recurrent, photosensitive",
    status: "WAITING", wait_minutes: 0,
    scheduled_at: todayAt(10, 45), is_emergency: false, emergency_reason: null,
  },
  {
    id: "apt-9", token: 9, patient_id: "p-109", patient_name: "Anil Mehta",
    patient_age: 67, patient_gender: "M",
    chief_complaint: "Shortness of breath, ankle swelling",
    status: "WAITING", wait_minutes: 0,
    scheduled_at: todayAt(11, 0), is_emergency: false, emergency_reason: null,
  },
  {
    id: "apt-10", token: 10, patient_id: "p-110", patient_name: "Kavita Reddy",
    patient_age: 39, patient_gender: "F",
    chief_complaint: "Routine cardiac evaluation pre-surgery",
    status: "WAITING", wait_minutes: 0,
    scheduled_at: todayAt(11, 15), is_emergency: false, emergency_reason: null,
  },
  {
    id: "apt-11", token: 11, patient_id: "p-111", patient_name: "Suresh Nair",
    patient_age: 50, patient_gender: "M",
    chief_complaint: "Lipid panel review + lifestyle counselling",
    status: "WAITING", wait_minutes: 0,
    scheduled_at: todayAt(11, 30), is_emergency: false, emergency_reason: null,
  },
  {
    id: "apt-12", token: 12, patient_id: "p-112", patient_name: "Neha Bansal",
    patient_age: 24, patient_gender: "F",
    chief_complaint: "Persistent palpitations, anxiety component?",
    status: "NO_SHOW", wait_minutes: 0,
    scheduled_at: todayAt(8, 45), is_emergency: false, emergency_reason: null,
  },
];

let emergencyCounter = 0;

const VALID_STATUSES: QueueStatus[] = ["WAITING", "ARRIVED", "IN_CONSULT", "DONE", "NO_SHOW"];

// ── Patient canvas seed data ─────────────────────────────────────────────────
const DOCTOR_ID = "d-drsharma";
const DOCTOR_NAME = "Dr. Priya Sharma";

function daysAgo(n: number): string {
  return new Date(Date.now() - n * 86_400_000).toISOString();
}

const CANVAS_BY_PATIENT: Record<string, PatientCanvas> = {
  "p-101": {
    id: "p-101",
    name: "Ramesh Kumar",
    age: 52, gender: "M",
    dob: "1973-10-14",
    mrn: "RH-2024-00101",
    blood_group: "B+",
    phone: "+91 98765 43210",
    allergies: ["Penicillin", "Sulpha drugs"],
    active_medications: [
      { id: "m-1", name: "Amlodipine 5mg",  dose: "5 mg",  frequency: "Once daily",  start_date: daysAgo(120), with_food: false },
      { id: "m-2", name: "Metformin 500mg", dose: "500 mg", frequency: "Twice daily", start_date: daysAgo(365), with_food: true  },
      { id: "m-3", name: "Atorvastatin 10mg", dose: "10 mg", frequency: "Once at night", start_date: daysAgo(60),  with_food: false },
    ],
    recent_vitals: [
      { id: "v-1", recorded_at: daysAgo(0),  bp_systolic: 138, bp_diastolic: 88, heart_rate: 78, spo2: 98, weight_kg: 82, temp_c: 36.8, blood_sugar: 142 },
      { id: "v-2", recorded_at: daysAgo(7),  bp_systolic: 142, bp_diastolic: 90, heart_rate: 80, spo2: 97, weight_kg: 82, temp_c: null, blood_sugar: 156 },
      { id: "v-3", recorded_at: daysAgo(30), bp_systolic: 146, bp_diastolic: 92, heart_rate: 82, spo2: 97, weight_kg: 83, temp_c: null, blood_sugar: 168 },
      { id: "v-4", recorded_at: daysAgo(60), bp_systolic: 148, bp_diastolic: 95, heart_rate: 84, spo2: 96, weight_kg: 83, temp_c: null, blood_sugar: 174 },
      { id: "v-5", recorded_at: daysAgo(90), bp_systolic: 152, bp_diastolic: 96, heart_rate: 86, spo2: 96, weight_kg: 84, temp_c: null, blood_sugar: 182 },
    ],
    visit_history: [
      { id: "h-1", date: daysAgo(7),  encounter_type: "OPD",       doctor: DOCTOR_NAME,   chief_complaint: "BP review + refills",  diagnosis: "Hypertension, controlled",       notes_count: 1 },
      { id: "h-2", date: daysAgo(30), encounter_type: "OPD",       doctor: DOCTOR_NAME,   chief_complaint: "Elevated sugar logs",  diagnosis: "Type 2 DM, suboptimal control",  notes_count: 1 },
      { id: "h-3", date: daysAgo(95), encounter_type: "EMERGENCY", doctor: "Dr. R. Verma", chief_complaint: "Acute chest pain",      diagnosis: "Atypical chest pain, ruled out ACS", notes_count: 2 },
    ],
  },
  "p-102": {
    id: "p-102", name: "Sunita Devi", age: 47, gender: "F",
    dob: "1978-05-22", mrn: "RH-2024-00102", blood_group: "O+",
    phone: "+91 98123 45678",
    allergies: ["Aspirin"],
    active_medications: [
      { id: "m-4", name: "Calcium + Vitamin D3", dose: "500 + 250", frequency: "Once daily", start_date: daysAgo(90), with_food: true },
    ],
    recent_vitals: [
      { id: "v-6", recorded_at: daysAgo(0), bp_systolic: 124, bp_diastolic: 80, heart_rate: 72, spo2: 99, weight_kg: 68, temp_c: 36.7, blood_sugar: null },
    ],
    visit_history: [
      { id: "h-4", date: daysAgo(0),  encounter_type: "OPD", doctor: DOCTOR_NAME, chief_complaint: "Bilateral knee pain", diagnosis: "Osteoarthritis grade 2", notes_count: 1 },
      { id: "h-5", date: daysAgo(180), encounter_type: "OPD", doctor: DOCTOR_NAME, chief_complaint: "Annual check-up",     diagnosis: "Healthy",                 notes_count: 1 },
    ],
  },
  "p-103": {
    id: "p-103", name: "Arun Sharma", age: 34, gender: "M",
    dob: "1991-02-08", mrn: "RH-2024-00103", blood_group: "A+",
    phone: "+91 98000 11122",
    allergies: [],
    active_medications: [],
    recent_vitals: [
      { id: "v-7", recorded_at: daysAgo(0), bp_systolic: 118, bp_diastolic: 76, heart_rate: 92, spo2: 96, weight_kg: 74, temp_c: 38.6, blood_sugar: null },
    ],
    visit_history: [],
  },
};

/**
 * Approximate DOB from age — we synthesize "1 Jan of (currentYear - age)"
 * so the canvas's DOB string is consistent with the queue's age. Good
 * enough for the demo; the real backend would have the actual DOB.
 */
function approximateDob(age: number): string {
  const year = new Date().getFullYear() - age;
  return `${year}-01-01`;
}

/**
 * Build a canvas for any patient that isn't explicitly seeded in
 * `CANVAS_BY_PATIENT`. We try to recover the real identity from:
 *
 *   1. Today's OPD queue   — `queue[]`
 *   2. IPD admissions      — `IPD[]`
 *
 * If found, we synthesize a canvas using the patient's real name, age,
 * gender, and MRN (derived from `patient_id`). Vitals/meds/history are
 * empty — the canvas legitimately has no prior records, which matches
 * how a fresh OPD patient would actually look in production.
 *
 * Only when neither source has the patient (truly unknown id) do we
 * return an "Unknown Patient" stub.
 */
function fallbackCanvas(id: string): PatientCanvas {
  // 1) Try the OPD queue
  const apt = queue.find((a) => a.patient_id === id);
  if (apt) {
    return {
      id,
      name: apt.patient_name,
      age: apt.patient_age,
      gender: apt.patient_gender,
      dob: approximateDob(apt.patient_age),
      mrn: `RH-2024-${id.replace(/^p-/, "").padStart(5, "0")}`,
      blood_group: "—",
      phone: "+91 90000 00000",
      allergies: [],
      active_medications: [],
      recent_vitals: [],
      visit_history: [],
    };
  }

  // 2) Try the IPD admissions list
  const adm = IPD.find((a) => a.patient_id === id);
  if (adm) {
    return {
      id,
      name: adm.patient_name,
      age: adm.patient_age,
      gender: adm.patient_gender,
      dob: approximateDob(adm.patient_age),
      mrn: `RH-2024-${id.replace(/^p-/, "").padStart(5, "0")}`,
      blood_group: "—",
      phone: "+91 90000 00000",
      allergies: [],
      active_medications: [],
      recent_vitals: [],
      visit_history: [
        {
          id: `h-${id}-adm`,
          date: adm.admitted_at,
          encounter_type: "IPD",
          doctor: adm.doctor_name,
          chief_complaint: adm.admission_diagnosis,
          diagnosis: adm.admission_diagnosis,
          notes_count: adm.notes_count,
        },
      ],
    };
  }

  // 3) Truly unknown id — make it visible to the developer that this is
  //    a stub, instead of pretending to be a real patient.
  return {
    id,
    name: "Unknown Patient",
    age: 0,
    gender: "O",
    dob: "1900-01-01",
    mrn: `RH-2024-${id.replace(/^p-/, "").padStart(5, "0")}`,
    blood_group: "—",
    phone: "—",
    allergies: [],
    active_medications: [],
    recent_vitals: [],
    visit_history: [],
  };
}

function getCanvas(id: string): PatientCanvas {
  return CANVAS_BY_PATIENT[id] ?? fallbackCanvas(id);
}

// ── Clinical notes seed + in-memory store ────────────────────────────────────
const NOTES: ClinicalNote[] = [
  {
    id: "note-1", patient_id: "p-101",
    doctor_id: DOCTOR_ID, doctor_name: DOCTOR_NAME,
    note_type: "SOAP", status: "FINALIZED",
    subjective:
      "55-yo M known HTN/DM. Reports occasional morning headache. Adherent to meds. No chest pain, palpitations or syncope.",
    objective:
      "BP 142/90, HR 80, SpO₂ 97%. CVS: S1 S2 normal, no murmurs. Chest clear. No pedal oedema.",
    assessment:
      "Hypertension — sub-optimal control. Type 2 DM — sub-optimal (HbA1c due).",
    plan:
      "1. Up-titrate Amlodipine to 10 mg OD. 2. Continue Metformin 500 mg BD. 3. HbA1c, lipid panel, urine microalbumin. 4. Lifestyle counselling. 5. Review in 4 weeks.",
    ai_generated: false,
    parent_note_id: null, amendment_reason: null, version: 1,
    countersigned_by: null, countersigned_by_name: null, countersigned_at: null,
    signed_at: daysAgo(7), created_at: daysAgo(7),
  },
  {
    id: "note-2", patient_id: "p-101",
    doctor_id: DOCTOR_ID, doctor_name: DOCTOR_NAME,
    note_type: "SOAP", status: "FINALIZED",
    subjective: "Reports finger-stick sugars 160-190 mg/dL post meals.",
    objective: "BP 146/92, weight 83 kg.",
    assessment: "Type 2 DM — sub-optimal control.",
    plan: "Add Glimepiride 1 mg OD. Diet review. Recheck HbA1c in 8 weeks.",
    ai_generated: false,
    parent_note_id: null, amendment_reason: null, version: 1,
    countersigned_by: null, countersigned_by_name: null, countersigned_at: null,
    signed_at: daysAgo(30), created_at: daysAgo(30),
  },
  {
    id: "note-3", patient_id: "p-101",
    doctor_id: "d-resident-1", doctor_name: "Dr. K. Reddy (Resident)",
    note_type: "SOAP", status: "PENDING_COUNTERSIGNATURE",
    subjective: "Phone follow-up. Patient reports BP at home 130s/80s on new dose.",
    objective: "Self-reported home readings; no in-clinic vitals today.",
    assessment: "Improving BP control on Amlodipine 10 mg.",
    plan: "Continue current regimen. Schedule in-person review in 4 weeks.",
    ai_generated: false,
    parent_note_id: null, amendment_reason: null, version: 1,
    countersigned_by: null, countersigned_by_name: null, countersigned_at: null,
    signed_at: daysAgo(2), created_at: daysAgo(2),
  },
];

let noteCounter = NOTES.length;

function nowIso(): string {
  return new Date().toISOString();
}

function findNote(id: string): ClinicalNote | undefined {
  return NOTES.find((n) => n.id === id);
}

const DOCTOR_REG_NO = "UPMC-12345";

// ── Prescriptions seed + in-memory store ──────────────────────────────────────
const PRESCRIPTIONS: Prescription[] = [
  {
    id: "rx-1",
    patient_id: "p-101", patient_name: "Ramesh Kumar",
    patient_age: 52, patient_gender: "M",
    doctor_id: DOCTOR_ID, doctor_name: DOCTOR_NAME, doctor_reg_no: DOCTOR_REG_NO,
    drugs: [
      { name: "Amlodipine 10mg", dose: "10 mg", frequency: "Once daily",
        route: "ORAL", duration: "Continue", instructions: "Take in the morning" },
      { name: "Metformin 500mg", dose: "500 mg", frequency: "Twice daily",
        route: "ORAL", duration: "Continue", instructions: "Take with meals" },
    ],
    interaction_result: null,
    icd10_codes: ["I10", "E11.9"],
    diagnosis: "Hypertension; Type 2 Diabetes Mellitus",
    status: "SIGNED",
    signed_at: daysAgo(7),
    created_at: daysAgo(7),
  },
];

let rxCounter = PRESCRIPTIONS.length;

function findPrescription(id: string): Prescription | undefined {
  return PRESCRIPTIONS.find((p) => p.id === id);
}

// ── IPD seed + in-memory store ────────────────────────────────────────────────
const IPD: IPDAdmission[] = [
  {
    id: "adm-1",
    patient_id: "p-200", patient_name: "Hari Prasad",
    patient_age: 64, patient_gender: "M",
    primary_doctor_id: DOCTOR_ID, doctor_name: DOCTOR_NAME,
    ward: "Cardiology", bed_number: "C-204",
    admission_diagnosis: "Acute coronary syndrome — NSTEMI",
    status: "ADMITTED",
    admitted_at: daysAgo(2),
    discharged_at: null,
    notes_count: 2,
  },
  {
    id: "adm-2",
    patient_id: "p-201", patient_name: "Geeta Devi",
    patient_age: 58, patient_gender: "F",
    primary_doctor_id: DOCTOR_ID, doctor_name: DOCTOR_NAME,
    ward: "General", bed_number: "G-118",
    admission_diagnosis: "Community-acquired pneumonia",
    status: "ADMITTED",
    admitted_at: daysAgo(1),
    discharged_at: null,
    notes_count: 1,
  },
  {
    id: "adm-3",
    patient_id: "p-202", patient_name: "Ravi Tewari",
    patient_age: 71, patient_gender: "M",
    primary_doctor_id: DOCTOR_ID, doctor_name: DOCTOR_NAME,
    ward: "ICU", bed_number: "ICU-3",
    admission_diagnosis: "Septic shock, post-op",
    status: "ADMITTED",
    admitted_at: daysAgo(4),
    discharged_at: null,
    notes_count: 5,
  },
];

const IPD_PROGRESS_NOTES: Record<string, ClinicalNote[]> = {
  "adm-1": [
    {
      id: "ipd-note-1",
      patient_id: "p-200", doctor_id: DOCTOR_ID, doctor_name: DOCTOR_NAME,
      note_type: "PROGRESS", status: "FINALIZED",
      subjective: "Day 2 post-admission. Chest discomfort improving on dual antiplatelet + statin.",
      objective: "BP 124/76, HR 78, SpO₂ 98%. ECG: T-wave inversion resolving in V4-V6.",
      assessment: "NSTEMI — clinically stable. Troponin trend down.",
      plan: "Continue DAPT + statin. Cardiac MRI scheduled. Mobilise as tolerated.",
      ai_generated: false, parent_note_id: null, amendment_reason: null, version: 1,
      countersigned_by: null, countersigned_by_name: null, countersigned_at: null,
      signed_at: daysAgo(1), created_at: daysAgo(1),
    },
    {
      id: "ipd-note-2",
      patient_id: "p-200", doctor_id: DOCTOR_ID, doctor_name: DOCTOR_NAME,
      note_type: "PROGRESS", status: "FINALIZED",
      subjective: "Admission. 64M with retrosternal pain x 3 hrs.",
      objective: "BP 152/94, HR 92. Trop-T positive. ECG ischaemic changes V4-V6.",
      assessment: "NSTEMI.",
      plan: "Admit CCU. Aspirin + Ticagrelor + LMWH + Atorvastatin. Coronary angiography on next list.",
      ai_generated: false, parent_note_id: null, amendment_reason: null, version: 1,
      countersigned_by: null, countersigned_by_name: null, countersigned_at: null,
      signed_at: daysAgo(2), created_at: daysAgo(2),
    },
  ],
  "adm-2": [
    {
      id: "ipd-note-3",
      patient_id: "p-201", doctor_id: DOCTOR_ID, doctor_name: DOCTOR_NAME,
      note_type: "PROGRESS", status: "FINALIZED",
      subjective: "Productive cough, fever subsided.",
      objective: "Temp 37.2°C, SpO₂ 96% RA. Chest: crackles right base.",
      assessment: "CAP — improving on ceftriaxone.",
      plan: "Continue antibiotics. Repeat CXR in 48h.",
      ai_generated: false, parent_note_id: null, amendment_reason: null, version: 1,
      countersigned_by: null, countersigned_by_name: null, countersigned_at: null,
      signed_at: daysAgo(0), created_at: daysAgo(0),
    },
  ],
  "adm-3": [],
};

const IPD_PATIENT_INFO: Record<string, { age: number; gender: "M" | "F" | "O" }> = {
  "p-200": { age: 64, gender: "M" },
  "p-201": { age: 58, gender: "F" },
  "p-202": { age: 71, gender: "M" },
};

function findAdmission(id: string): IPDAdmission | undefined {
  return IPD.find((a) => a.id === id);
}

function buildAdmissionDetail(adm: IPDAdmission): IPDAdmissionDetail {
  const progress = IPD_PROGRESS_NOTES[adm.id] ?? [];
  // Reuse canvas data if we have it, otherwise small synthetic set.
  const canvas = CANVAS_BY_PATIENT[adm.patient_id];
  return {
    ...adm,
    progress_notes: progress,
    medications: canvas?.active_medications ?? [],
    vitals: canvas?.recent_vitals ?? [],
    discharge_summary: null,
  };
}

// ── Schedule seed + in-memory store ──────────────────────────────────────────
const WEEKDAY_SHORT = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

function isoDate(d: Date): string {
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, "0");
  const day = String(d.getDate()).padStart(2, "0");
  return `${y}-${m}-${day}`;
}

function startOfWeekMonday(date: Date): Date {
  const d = new Date(date);
  d.setHours(0, 0, 0, 0);
  const dow = d.getDay(); // 0 = Sun
  const diff = dow === 0 ? -6 : 1 - dow; // Monday = 1
  d.setDate(d.getDate() + diff);
  return d;
}

function pad(n: number): string {
  return String(n).padStart(2, "0");
}

// Slot template — 9:00 AM to 5:00 PM, 30-min blocks. 16 slots/day.
const SLOT_TEMPLATE: { start: string; end: string }[] = (() => {
  const out: { start: string; end: string }[] = [];
  for (let h = 9; h < 17; h++) {
    out.push({ start: `${pad(h)}:00`, end: `${pad(h)}:30` });
    out.push({ start: `${pad(h)}:30`, end: `${pad(h + 1)}:00` });
  }
  return out;
})();

interface ScheduleSlotInternal extends ScheduleSlot {
  // No extra fields for now — kept as alias for clarity.
}

// Persist all generated slots in a flat list keyed by id.
const SCHEDULE_SLOTS = new Map<string, ScheduleSlotInternal>();

function ensureWeekSeeded(startMonday: Date): void {
  // Generate 7 days starting from startMonday if not already present.
  for (let i = 0; i < 7; i++) {
    const d = new Date(startMonday);
    d.setDate(startMonday.getDate() + i);
    const iso = isoDate(d);

    SLOT_TEMPLATE.forEach((tpl, idx) => {
      const id = `slot-${iso}-${idx}`;
      if (SCHEDULE_SLOTS.has(id)) return;

      const isWeekend = d.getDay() === 0 || d.getDay() === 6;
      // Default: weekends fully blocked (no clinic), weekdays available.
      let status: ScheduleSlotStatus = isWeekend ? "BLOCKED" : "AVAILABLE";
      let block_reason: string | null = isWeekend ? "Off — weekend" : null;

      // Sprinkle a lunch block 13:00-14:00 on weekdays
      if (!isWeekend && (tpl.start === "13:00" || tpl.start === "13:30")) {
        status = "BLOCKED";
        block_reason = "Lunch break";
      }

      SCHEDULE_SLOTS.set(id, {
        id,
        date: iso,
        start_time: tpl.start,
        end_time: tpl.end,
        status,
        appointment_id: null,
        patient_id: null,
        patient_name: null,
        chief_complaint: null,
        is_emergency: false,
        block_reason,
      });
    });
  }
}

function bindBookingsToSlots(): void {
  // Reset any previously-bound bookings for today so the sample queue is the
  // single source of truth.
  const today = isoDate(new Date());
  for (const s of SCHEDULE_SLOTS.values()) {
    if (s.date === today && s.status === "BOOKED") {
      s.status = "AVAILABLE";
      s.appointment_id = null;
      s.patient_id = null;
      s.patient_name = null;
      s.chief_complaint = null;
      s.is_emergency = false;
    }
  }
  // Bind today's queue to the matching slot when possible.
  for (const apt of queue) {
    const date = apt.scheduled_at.slice(0, 10);
    if (date !== today) continue;
    const time = new Date(apt.scheduled_at).toTimeString().slice(0, 5);
    // Find a slot whose start_time matches, on this date.
    for (const s of SCHEDULE_SLOTS.values()) {
      if (s.date === date && s.start_time === time) {
        s.status = "BOOKED";
        s.appointment_id = apt.id;
        s.patient_id = apt.patient_id;
        s.patient_name = apt.patient_name;
        s.chief_complaint = apt.chief_complaint;
        s.is_emergency = apt.is_emergency;
        s.block_reason = null;
        break;
      }
    }
  }
}

function buildScheduleResponse(startStr: string | null): DoctorSchedule {
  const requested = startStr ? new Date(startStr) : new Date();
  const startMonday = startOfWeekMonday(requested);
  ensureWeekSeeded(startMonday);
  bindBookingsToSlots();

  const todayIso = isoDate(new Date());
  const days: ScheduleDay[] = [];
  let teleAvailable = 0, teleBooked = 0, teleBlocked = 0, opdCapacity = 0, opdBooked = 0;

  for (let i = 0; i < 7; i++) {
    const d = new Date(startMonday);
    d.setDate(startMonday.getDate() + i);
    const iso = isoDate(d);
    const isWeekend = d.getDay() === 0 || d.getDay() === 6;
    const slots = [...SCHEDULE_SLOTS.values()]
      .filter((s) => s.date === iso)
      .sort((a, b) => a.start_time.localeCompare(b.start_time));

    let av = 0, bk = 0, bl = 0;
    for (const s of slots) {
      if (s.status === "AVAILABLE") av += 1;
      else if (s.status === "BOOKED") bk += 1;
      else bl += 1;
    }
    teleAvailable += av; teleBooked += bk; teleBlocked += bl;

    // M19.9 fix — mode-separated shape. The mock has only Teleconsult-style
    // slots, so wrap them in one teleconsult window, plus a synthetic OPD
    // window on weekdays to exercise the OPD section.
    const teleconsult_windows = slots.length
      ? [{
          start_time: slots[0].start_time,
          end_time: slots[slots.length - 1].end_time,
          slot_minutes: 15,
          slots,
          available: av, booked: bk, blocked: bl,
        }]
      : [];

    const opd_windows = isWeekend
      ? []
      : [{
          session_id: `mock-opd-${iso}`,
          start_time: "09:00",
          end_time: "11:00",
          max_capacity: 30,
          tokens_issued: bk,            // reuse booked count as a stand-in
          tokens_completed: 0,
          status: iso === todayIso ? ("ACTIVE" as const) : ("SCHEDULED" as const),
        }];
    const dayOpdCap = opd_windows.reduce((n, w) => n + w.max_capacity, 0);
    const dayOpdBk = opd_windows.reduce((n, w) => n + w.tokens_issued, 0);
    opdCapacity += dayOpdCap; opdBooked += dayOpdBk;

    days.push({
      date: iso,
      weekday_short: WEEKDAY_SHORT[d.getDay()],
      is_today: iso === todayIso,
      is_weekend: isWeekend,
      opd_windows,
      teleconsult_windows,
      opd_capacity: dayOpdCap,
      opd_booked: dayOpdBk,
      tele_available: av,
      tele_booked: bk,
      tele_blocked: bl,
    });
  }

  const endIso = days[days.length - 1]?.date ?? days[0]?.date ?? "";
  return {
    doctor_id: DOCTOR_ID,
    doctor_name: DOCTOR_NAME,
    start_date: days[0]?.date ?? "",
    end_date: endIso,
    days,
    totals: {
      tele_available: teleAvailable,
      tele_booked: teleBooked,
      tele_blocked: teleBlocked,
      opd_capacity: opdCapacity,
      opd_booked: opdBooked,
    },
  };
}

// ── Notifications seed + in-memory store ─────────────────────────────────────

let notifCounter = 0;

function makeNotif(
  type: DoctorNotificationType,
  title: string,
  body: string,
  opts: {
    is_read?: boolean;
    patient_id?: string | null;
    patient_name?: string | null;
    admission_id?: string | null;
    action_url?: string | null;
    minsAgo?: number;
  } = {}
): DoctorNotification {
  notifCounter += 1;
  const created = new Date(Date.now() - (opts.minsAgo ?? 0) * 60_000).toISOString();
  return {
    id: `notif-${notifCounter}`,
    type,
    title,
    body,
    is_read: opts.is_read ?? false,
    created_at: created,
    patient_id:   opts.patient_id   ?? null,
    patient_name: opts.patient_name ?? null,
    admission_id: opts.admission_id ?? null,
    action_url:   opts.action_url   ?? null,
  };
}

const NOTIFICATIONS: DoctorNotification[] = [
  makeNotif(
    "COUNTERSIGN_NEEDED",
    "Countersignature required",
    "Dr. K. Reddy (Resident) has submitted a SOAP note for Ramesh Kumar that needs your countersignature.",
    { patient_id: "p-101", patient_name: "Ramesh Kumar", action_url: "/doctor/patients/p-101", minsAgo: 12 }
  ),
  makeNotif(
    "QUEUE_ARRIVAL",
    "Patient arrived: Meera Patel",
    "Token 4 — Meera Patel has checked in at the reception. Follow-up for hypertension.",
    { patient_id: "p-104", patient_name: "Meera Patel", action_url: "/doctor/queue", minsAgo: 20 }
  ),
  makeNotif(
    "QUEUE_ARRIVAL",
    "Patient arrived: Vikram Yadav",
    "Token 5 — Vikram Yadav has checked in. Palpitations on exertion.",
    { patient_id: "p-105", patient_name: "Vikram Yadav", action_url: "/doctor/queue", minsAgo: 25, is_read: true }
  ),
  makeNotif(
    "DISCHARGE_PENDING",
    "Discharge pending: Hari Prasad",
    "IPD admission adm-1 (NSTEMI, Bed C-204) has been marked ready for discharge. Please review and sign the discharge summary.",
    { patient_id: "p-200", patient_name: "Hari Prasad", admission_id: "adm-1", action_url: "/doctor/ipd/adm-1", minsAgo: 45, is_read: true }
  ),
  makeNotif(
    "DISCHARGE_PENDING",
    "Discharge pending: Geeta Devi",
    "IPD admission adm-2 (CAP, Bed G-118) requires a discharge summary before the patient can be released.",
    { patient_id: "p-201", patient_name: "Geeta Devi", admission_id: "adm-2", action_url: "/doctor/ipd/adm-2", minsAgo: 90 }
  ),
];

// ── Clinical templates seed ───────────────────────────────────────────────────

const TEMPLATES: ClinicalTemplate[] = [
  // ── CARDIOLOGY ─────────────────────────────────────────────────────────────
  {
    id: "tpl-card-1",
    name: "Hypertension Follow-up",
    specialty: "CARDIOLOGY" as TemplateSpecialty,
    description: "Routine hypertension review — BP targets, medication adherence, lifestyle.",
    subjective: "Patient presents for hypertension follow-up. Reports home BP readings. Enquire about headache, chest pain, dyspnoea, ankle swelling, and medication adherence.",
    objective: "BP (both arms), HR, weight. CVS: S1 S2, murmurs. Peripheral oedema. Recent labs (renal function, electrolytes, lipid profile).",
    assessment: "Hypertension — [controlled / suboptimal / uncontrolled]. Target organ damage assessment.",
    plan: "1. Adjust antihypertensives as indicated.\n2. Salt restriction (<5 g/day), regular aerobic exercise.\n3. Repeat BP check in [4/8] weeks.\n4. Annual renal function and electrolytes.",
  },
  {
    id: "tpl-card-2",
    name: "Chest Pain Assessment",
    specialty: "CARDIOLOGY" as TemplateSpecialty,
    description: "Acute and stable chest pain history framework with cardiac risk stratification.",
    subjective: "Onset, duration, character, radiation (arm, jaw, back), precipitating/relieving factors, associated symptoms (diaphoresis, nausea, dyspnoea). Prior cardiac history, risk factors (HTN, DM, smoking, family history).",
    objective: "BP, HR, SpO₂, temp. CVS: JVP, apex, S1/S2/S3/S4, murmurs, rubs. Chest auscultation. ECG findings. Troponin, CK-MB, D-dimer if indicated.",
    assessment: "ACS (STEMI / NSTEMI / UA) vs. non-cardiac cause. TIMI/GRACE score if ACS suspected.",
    plan: "1. If ACS: aspirin 300 mg + P2Y12 + anticoagulation per protocol. Activate cath lab if STEMI.\n2. Serial ECG and troponin at 0/3/6 h.\n3. Cardiology consult.\n4. Risk stratification and stress testing if stable.",
  },
  {
    id: "tpl-card-3",
    name: "Heart Failure Review",
    specialty: "CARDIOLOGY" as TemplateSpecialty,
    description: "HFrEF / HFpEF clinic visit with NYHA class assessment and guideline-directed therapy check.",
    subjective: "Dyspnoea at rest / on exertion (NYHA class), orthopnoea, PND, ankle swelling, weight gain, palpitations. Medication adherence and fluid restriction compliance.",
    objective: "BP, HR, weight (vs. dry weight). JVP elevation, crackles, S3, pitting oedema. BNP/NT-proBNP, renal function, electrolytes. Last echocardiogram EF.",
    assessment: "Heart failure — [HFrEF EF __% / HFpEF] — NYHA class [I/II/III/IV]. Compensation status: [stable / decompensating].",
    plan: "1. Optimise GDMT: ACEi/ARBi/ARNI, beta-blocker, MRA, SGLT2i per guidelines.\n2. Fluid restriction (≤1.5 L/day) and daily weights.\n3. Furosemide dose adjustment if fluid overloaded.\n4. Repeat BNP, echo in 3 months.",
  },
  // ── GENERAL MEDICINE ────────────────────────────────────────────────────────
  {
    id: "tpl-gm-1",
    name: "Diabetes Type 2 Review",
    specialty: "GENERAL_MEDICINE" as TemplateSpecialty,
    description: "Quarterly diabetes review covering glycaemic control, complications screening, and medication.",
    subjective: "Symptoms of hypo/hyperglycaemia, polyuria, polydipsia. Home glucose log or CGM data. Medication adherence, diet, exercise. Foot symptoms, visual changes, chest pain.",
    objective: "Weight, BMI, BP. HbA1c, fasting glucose. Feet inspection (sensation, pulses, wounds). Fundoscopy or recent eye exam result. Urine ACR, eGFR.",
    assessment: "Type 2 DM — HbA1c [value] — [target met / above target]. Complications: [None / peripheral neuropathy / nephropathy / retinopathy].",
    plan: "1. Metformin + [SGLT2i / GLP-1 RA / DPP4i / insulin] per individual target.\n2. HbA1c target <7% (or individualised).\n3. Annual dilated eye exam, urine ACR, lipid profile.\n4. Foot care education.\n5. Review in [3] months.",
  },
  {
    id: "tpl-gm-2",
    name: "Fever — Acute Febrile Illness",
    specialty: "GENERAL_MEDICINE" as TemplateSpecialty,
    description: "History and examination framework for acute fever in adult patients.",
    subjective: "Fever duration, pattern, rigors. Associated: headache, myalgia, joint pain, rash, cough, diarrhoea, dysuria, travel history, contact history.",
    objective: "Temp, BP, HR, RR, SpO₂. General: pallor, icterus, lymphadenopathy. Throat, ENT. Chest: air entry, crackles. Abdomen: tenderness, organomegaly.",
    assessment: "Fever — likely [viral / bacterial / malarial / dengue / typhoid / UTI / other]. Severity: [mild / moderate / severe — meets SIRS criteria: Y/N].",
    plan: "1. CBC, CRP, blood culture ×2 if indicated.\n2. Malaria antigen / dengue NS1 + IgM if endemic area.\n3. Urine R/E if UTI suspected.\n4. Paracetamol 500 mg–1 g 8-hourly PRN.\n5. Adequate oral hydration.\n6. Antibiotics only if bacterial focus confirmed.\n7. Review in 48 h or earlier if deteriorating.",
  },
  {
    id: "tpl-gm-3",
    name: "Hypothyroidism Follow-up",
    specialty: "GENERAL_MEDICINE" as TemplateSpecialty,
    description: "Levothyroxine dose review and symptom assessment.",
    subjective: "Fatigue, weight gain, cold intolerance, constipation, mood changes, hair loss. Current levothyroxine dose, timing relative to food.",
    objective: "Weight, HR, BP. Signs: goitre, reflexes (delayed relaxation), skin, hair texture. TSH (and Free T4 if TSH abnormal).",
    assessment: "Hypothyroidism — TSH [value] — [optimal / under-replaced / over-replaced].",
    plan: "1. Adjust levothyroxine dose by 12.5–25 mcg increments.\n2. Take on empty stomach, 30–60 min before food.\n3. Recheck TSH in 6–8 weeks after dose change.\n4. Annual TSH once stable.",
  },
  // ── ORTHOPAEDICS ────────────────────────────────────────────────────────────
  {
    id: "tpl-ortho-1",
    name: "Low Back Pain Assessment",
    specialty: "ORTHOPAEDICS" as TemplateSpecialty,
    description: "Structured assessment for acute and chronic low back pain with red-flag screening.",
    subjective: "Onset, duration, radiation, severity (VAS 0–10), aggravating/relieving factors, neurological symptoms (numbness, weakness, bladder/bowel changes). Red flags: weight loss, night pain, fever, trauma.",
    objective: "Posture, gait, lumbar ROM (flexion/extension/lateral). Tenderness (midline, paraspinal). SLR test. Neurological: lower limb power, sensation, reflexes.",
    assessment: "Low back pain — [mechanical / radiculopathy L_–S_ / red flag suspected]. Neurological deficit: [Y/N].",
    plan: "1. Reassure about natural history of mechanical LBP.\n2. NSAIDs (if no contraindication) ± muscle relaxant short-course.\n3. Physiotherapy and core-strengthening exercise.\n4. Imaging (MRI) only if red flags or neuro deficit.\n5. Neurosurgery referral if progressive deficit.",
  },
  {
    id: "tpl-ortho-2",
    name: "Knee Osteoarthritis",
    specialty: "ORTHOPAEDICS" as TemplateSpecialty,
    description: "OA knee management plan — graded pain, functional assessment, and conservative to surgical pathway.",
    subjective: "Pain (VAS), stiffness, swelling, locking, instability. Effect on daily activities. Prior treatments (physio, injections, arthroscopy).",
    objective: "BMI, gait. Effusion, crepitus, range of motion. Ligament stability. Radiograph Kellgren-Lawrence grade [I–IV].",
    assessment: "Knee OA — KL grade [I/II/III/IV] — [mild / moderate / severe].",
    plan: "1. Weight loss if BMI >27.\n2. Physiotherapy: quadriceps strengthening.\n3. Oral: paracetamol ± topical NSAID; oral NSAID with PPI.\n4. Intra-articular corticosteroid injection if moderate–severe.\n5. Total knee replacement if KL grade III–IV with functional impairment.",
  },
  // ── PAEDIATRICS ─────────────────────────────────────────────────────────────
  {
    id: "tpl-paed-1",
    name: "Paediatric Fever — Under 5",
    specialty: "PAEDIATRICS" as TemplateSpecialty,
    description: "Acute febrile illness assessment for children under 5 years.",
    subjective: "Age, fever duration, temperature recorded at home. Feeding, activity, cry quality. Associated: rash, cough, rhinorrhoea, vomiting, diarrhoea, ear pulling. Immunisation history. Recent sick contacts.",
    objective: "Temp, HR, RR, SpO₂, CRT. Activity/alertness. Throat, tympanic membranes. Chest auscultation. Fontanelle (if <18 months). Skin: rash description.",
    assessment: "Febrile illness — [viral URTI / AOM / lower respiratory / UTI / other]. Severity: [traffic light — green / amber / red].",
    plan: "1. Paracetamol 15 mg/kg/dose or ibuprofen 10 mg/kg/dose 6-8 hourly PRN.\n2. Encourage oral fluids.\n3. Return if high fever >5 days, rash, drowsy, poor feeding.\n4. Antibiotics only if bacterial focus confirmed.\n5. Review in 48 h.",
  },
  {
    id: "tpl-paed-2",
    name: "Child Asthma Review",
    specialty: "PAEDIATRICS" as TemplateSpecialty,
    description: "Paediatric asthma control assessment and step-up/step-down decision.",
    subjective: "Daytime symptoms, night waking, activity limitation, reliever use per week. Recent exacerbations, school absences. Trigger identification. Inhaler technique.",
    objective: "RR, SpO₂, chest shape, wheeze, Harrison's sulcus. Peak flow (if >5 yrs) vs. predicted. ACT score.",
    assessment: "Asthma — [well-controlled / partially controlled / uncontrolled] — GINA step [1–5].",
    plan: "1. Step [up/down] treatment per GINA guidelines.\n2. Inhaler technique check + spacer for pMDI.\n3. Written asthma action plan.\n4. Identify and reduce triggers (allergens, URTI).\n5. Review in 3 months.",
  },
  // ── PULMONOLOGY ─────────────────────────────────────────────────────────────
  {
    id: "tpl-pulm-1",
    name: "COPD Exacerbation",
    specialty: "PULMONOLOGY" as TemplateSpecialty,
    description: "Acute COPD exacerbation assessment and management.",
    subjective: "Change from baseline dyspnoea, cough, sputum (volume, colour, purulence). Recent antibiotic or steroid use. Hospitalisation in past 12 months. Home O2 use.",
    objective: "RR, SpO₂ (target 88–92%), use of accessory muscles. Chest: hyperinflation, wheeze, crackles. ABG if SpO₂ <92%. CXR, FBC, CRP, sputum C&S.",
    assessment: "COPD exacerbation — severity: [mild / moderate / severe]. Precipitant: [infection / environmental / other].",
    plan: "1. Controlled O2 therapy — target SpO₂ 88–92%.\n2. SABA + SAMA via nebuliser q4–6h.\n3. Prednisolone 30–40 mg for 5 days.\n4. Antibiotic if purulent sputum (amoxicillin / doxycycline / co-amoxiclav).\n5. Consider NIV if pH <7.35 and RR >23.\n6. Review spirometry at 6 weeks.",
  },
  {
    id: "tpl-pulm-2",
    name: "Community-Acquired Pneumonia",
    specialty: "PULMONOLOGY" as TemplateSpecialty,
    description: "CAP severity scoring (CURB-65) and antibiotic selection framework.",
    subjective: "Cough (productive?), fever, pleuritic chest pain, dyspnoea. Duration. Immunosuppression, diabetes, smoking, nursing-home residence.",
    objective: "Temp, BP, HR, RR, SpO₂. Chest: dullness, ↓ air entry, bronchial breathing. CXR consolidation. CURB-65: [Confusion / Urea >7 / RR ≥30 / BP <90/60 / Age ≥65] = score [0–5].",
    assessment: "Community-acquired pneumonia — CURB-65 score [0–5] — [low / moderate / high] severity.",
    plan: "1. CURB-65 0–1: oral amoxicillin 500 mg TDS × 5 days; outpatient.\n2. CURB-65 2: oral or IV antibiotics; consider admission.\n3. CURB-65 ≥3: IV co-amoxiclav + azithromycin; ICU review if ≥4.\n4. O2 to maintain SpO₂ ≥94%.\n5. IV fluids if dehydrated.\n6. Review CXR at 6 weeks to exclude malignancy.",
  },
  // ── GASTROENTEROLOGY ────────────────────────────────────────────────────────
  {
    id: "tpl-gastro-1",
    name: "Dyspepsia / GERD",
    specialty: "GASTROENTEROLOGY" as TemplateSpecialty,
    description: "Upper GI symptoms assessment — alarm features screening and empiric PPI trial.",
    subjective: "Heartburn, regurgitation, epigastric pain (relation to meals, position). Alarm features: dysphagia, weight loss, anaemia, haematemesis, age >55, family history of GI cancer.",
    objective: "BMI, epigastric tenderness, organomegaly. Haemoglobin if anaemia suspected. H. pylori breath test or stool antigen.",
    assessment: "Dyspepsia / GERD — [alarm features: Y/N]. H. pylori status: [positive / negative / unknown].",
    plan: "1. No alarm features: PPI (omeprazole 20 mg OD) for 4–8 weeks.\n2. H. pylori positive: triple therapy (amoxicillin + clarithromycin + PPI) × 14 days.\n3. Lifestyle: head elevation, avoid late meals, reduce coffee/alcohol/NSAID/spicy food.\n4. Urgent OGD if alarm features or failure to respond to PPI in 4 weeks.",
  },
  {
    id: "tpl-gastro-2",
    name: "Irritable Bowel Syndrome",
    specialty: "GASTROENTEROLOGY" as TemplateSpecialty,
    description: "Rome IV IBS diagnosis and management planning.",
    subjective: "Abdominal pain (frequency, relation to bowel habit), bloating, stool consistency (Bristol scale). Subtypes: IBS-C / IBS-D / IBS-M. Anxiety, stress triggers. Red flags: weight loss, rectal bleeding, family history CRC.",
    objective: "Abdomen: mild diffuse or LIF tenderness — no masses. Exclude organic: FBC, CRP, coeliac screen (tTG-IgA), stool calprotectin.",
    assessment: "IBS — [Rome IV criteria met: Y/N] — subtype: [IBS-C / IBS-D / IBS-M]. Organic cause excluded.",
    plan: "1. Reassurance and explanation of functional nature.\n2. Low-FODMAP diet trial (refer to dietitian).\n3. IBS-C: soluble fibre, lactulose/PEG.\n4. IBS-D: loperamide PRN, antispasmodics (mebeverine).\n5. Psychosocial support / CBT if anxiety-driven.\n6. Review in 6–8 weeks.",
  },
  // ── NEUROLOGY ───────────────────────────────────────────────────────────────
  {
    id: "tpl-neuro-1",
    name: "Migraine Review",
    specialty: "NEUROLOGY" as TemplateSpecialty,
    description: "Migraine frequency, trigger identification, acute and preventive therapy.",
    subjective: "Headache days per month, duration, severity (VAS), aura. Triggers (food, hormones, sleep, stress). Acute medication use frequency (risk MOH if >10–15 days/month). Disability (MIDAS score).",
    objective: "Neurological examination (normal in migraine). BP. Fundoscopy if atypical. Red flags: thunderclap, progressive, focal deficit, papilloedema.",
    assessment: "Migraine — [episodic / chronic (≥15 days/month)]. MOH: [Y/N]. Disability: [mild / moderate / severe].",
    plan: "1. Acute: triptans (sumatriptan 50 mg) ± NSAID ± antiemetic.\n2. Prevention if ≥4 attacks/month: propranolol / topiramate / amitriptyline.\n3. Headache diary.\n4. Trigger avoidance.\n5. Refer to neurology if chronic or refractory.",
  },
  // ── ENDOCRINOLOGY ────────────────────────────────────────────────────────────
  {
    id: "tpl-endo-1",
    name: "Thyroid Nodule Assessment",
    specialty: "ENDOCRINOLOGY" as TemplateSpecialty,
    description: "Initial evaluation of thyroid nodule — TI-RADS categorisation and FNA decision.",
    subjective: "Duration of swelling, change in size, voice change, dysphagia, pain, radiation history, family history thyroid cancer.",
    objective: "Thyroid size, nodule (location, size, consistency, mobility, LN). TSH (and Free T4 if TSH abnormal). Ultrasound TI-RADS category [1–5].",
    assessment: "Thyroid nodule — TI-RADS [1–5] — [benign / indeterminate / suspicious / highly suspicious]. Function: [euthyroid / hypo / hyper].",
    plan: "1. TI-RADS 1–2: observation, repeat USS in 12–24 months.\n2. TI-RADS 3 (≥2.5 cm) / TI-RADS 4–5: USS-guided FNAC.\n3. Hyperthyroid nodule: radionuclide scan.\n4. Endocrinology referral if FNAC Bethesda III–VI or hyperfunctioning.",
  },
  // ── OBSTETRICS ──────────────────────────────────────────────────────────────
  {
    id: "tpl-obs-1",
    name: "Antenatal Visit",
    specialty: "OBSTETRICS" as TemplateSpecialty,
    description: "Routine antenatal assessment — trimester-specific screening and counselling.",
    subjective: "Gestational age (LMP/USS), parity, planned/unplanned. Current complaints: nausea, vomiting, bleeding, discharge, reduced fetal movement (>28 wks), contractions. Prior obstetric history. Current medications.",
    objective: "Weight, BMI, BP. Fundal height vs. dates. Fetal heart rate (from 12 wks Doppler). Oedema. Urine dipstick (protein/glucose).",
    assessment: "Pregnancy — [EGA] weeks [days] — [singleton / multiple]. Risk: [low / high].",
    plan: "1st trimester: Dating USS, combined screening (NT + PAPP-A + βhCG), FBC, blood group, VDRL, HIV, rubella.\n2nd trimester: Anomaly scan 18–20 wks, OGTT 24–28 wks, GBS screen.\n3rd trimester: Fetal wellbeing, presentation, birth plan discussion.\nAll trimesters: Folic acid (until 12 wks), iron, calcium. Avoid alcohol, smoking.",
  },
  // ── NEPHROLOGY ──────────────────────────────────────────────────────────────
  {
    id: "tpl-neph-1",
    name: "CKD Follow-up",
    specialty: "NEPHROLOGY" as TemplateSpecialty,
    description: "CKD staging review, complication management and progression prevention.",
    subjective: "Oedema, fatigue, nocturia, reduced urine output. Dietary compliance (low K, low Na, low phosphate). Medication adherence. BP at home.",
    objective: "BP, weight. eGFR (CKD stage), urine ACR. Electrolytes (K, HCO3, phosphate), Hb. Parathyroid hormone if stage G3b+.",
    assessment: "CKD stage [G1–G5] A[1–3] — [stable / progressing]. Complications: [anaemia / hyperK / metabolic acidosis / hyperphosphataemia / secondary HPT].",
    plan: "1. BP target <130/80 — preferentially ACEi/ARB (hold if K >5.5).\n2. Manage anaemia: ESA + IV iron if Hb <10.\n3. Sodium bicarbonate if HCO3 <22.\n4. Phosphate binder + active vitamin D if elevated PTH.\n5. Dietary referral.\n6. Nephrology referral: eGFR <30 or rapid decline.",
  },
  // ── PSYCHIATRY ──────────────────────────────────────────────────────────────
  {
    id: "tpl-psych-1",
    name: "Depression Screening",
    specialty: "PSYCHIATRY" as TemplateSpecialty,
    description: "PHQ-9 guided depression assessment and initial management plan.",
    subjective: "PHQ-9 score. Core symptoms: depressed mood, anhedonia (2-week duration). Neurovegetative: sleep, appetite, energy, concentration, psychomotor, worthlessness, suicidal ideation. Precipitants, social support, substance use.",
    objective: "Appearance, affect, behaviour. Cognitive screen if indicated. Exclude organic: TFT, FBC, B12, folate.",
    assessment: "Depression — PHQ-9 [score] — [minimal/mild/moderate/moderately severe/severe]. Suicidality: [Y/N — low/moderate/high risk].",
    plan: "1. Mild (PHQ-9 5–9): watchful waiting, behavioural activation, psychoeducation.\n2. Moderate–severe: SSRI (escitalopram 10 mg OD, titrate after 4 wks).\n3. Psychiatric referral if severe, psychotic features, suicidality.\n4. Safety plan if suicidal ideation.\n5. Review in 2–4 weeks.",
  },
  // ── EMERGENCY ───────────────────────────────────────────────────────────────
  {
    id: "tpl-emg-1",
    name: "Acute Emergency Assessment",
    specialty: "EMERGENCY" as TemplateSpecialty,
    description: "ABCDE primary survey framework for any acute emergency presentation.",
    subjective: "Presenting complaint and onset. Mechanism of injury if trauma. Allergies, medications, past history, last meal, events (AMPLE).",
    objective: "A — Airway: patent/compromised. B — Breathing: RR, SpO₂, chest auscultation. C — Circulation: HR, BP, CRT, haemorrhage. D — Disability: GCS, pupils, glucose. E — Exposure: temperature, rash, injuries.",
    assessment: "Primary survey findings. Immediate life threats identified: [Airway compromise / Tension pneumothorax / Massive haemorrhage / Shock / Neurological compromise].",
    plan: "1. Address ABCDE threats in order.\n2. 2 large-bore IV access + bloods (FBC, U&E, group & save, lactate).\n3. ECG and 12-lead interpretation.\n4. Resuscitation per protocol (ATLS / ALS).\n5. Secondary survey once stabilised.\n6. Senior clinician notification and specialty consult.",
  },
  // ── GENERAL ─────────────────────────────────────────────────────────────────
  {
    id: "tpl-gen-1",
    name: "Annual Health Review",
    specialty: "GENERAL" as TemplateSpecialty,
    description: "Comprehensive annual health check covering all systems with screening targets.",
    subjective: "General wellbeing, sleep, diet, exercise, alcohol, smoking, sexual health, mental health screen (PHQ-2). Change in medications. Family history of note.",
    objective: "Weight, BMI, waist circumference, BP, HR. Focused examination per age and risk. BP, Hb, lipid profile, fasting glucose, HbA1c (if DM risk), urine ACR.",
    assessment: "Annual review — [BMI / BP / glycaemic / lipid / mental health] targets: [met / not met]. Screening up to date: [cervical / breast / colorectal: Y/N].",
    plan: "1. Address out-of-target parameters.\n2. Update vaccinations (influenza, COVID-19, pneumococcal if ≥65).\n3. Screening referrals as indicated.\n4. Lifestyle counselling.\n5. Next annual review in 12 months.",
  },
];

export const doctorHandlers = [
  // GET /api/doctor/queue
  http.get("/api/doctor/queue", () => {
    const sorted = [...queue].sort((a, b) => {
      // Emergency first, then by token
      if (a.is_emergency !== b.is_emergency) return a.is_emergency ? -1 : 1;
      return a.token - b.token;
    });
    const payload: DoctorQueue = {
      doctor_id: "d-drsharma",
      doctor_name: "Dr. Priya Sharma",
      date: TODAY,
      appointments: sorted,
    };
    return HttpResponse.json(payload);
  }),

  // PATCH /api/doctor/queue/:id/status
  http.patch("/api/doctor/queue/:id/status", async ({ params, request }) => {
    const id = params.id as string;
    const body = (await request.json().catch(() => ({}))) as { status?: QueueStatus };
    const status = body.status;

    if (!status || !VALID_STATUSES.includes(status)) {
      return HttpResponse.json(
        { detail: `Invalid status: ${status}` },
        { status: 400 }
      );
    }

    const apt = queue.find((a) => a.id === id);
    if (!apt) {
      return HttpResponse.json({ detail: "Appointment not found" }, { status: 404 });
    }

    apt.status = status;
    if (status === "IN_CONSULT" && apt.wait_minutes === 0) {
      apt.wait_minutes = 1;
    }
    return HttpResponse.json({ id: apt.id, status: apt.status });
  }),

  // POST /api/doctor/queue/emergency
  http.post("/api/doctor/queue/emergency", async ({ request }) => {
    const body = (await request.json().catch(() => ({}))) as Partial<EmergencyInsertRequest>;
    if (!body.patient_name || !body.chief_complaint || !body.reason) {
      return HttpResponse.json(
        { detail: "patient_name, chief_complaint and reason are required" },
        { status: 400 }
      );
    }

    emergencyCounter += 1;
    const id = `apt-emg-${emergencyCounter}`;
    const newApt: QueueAppointment = {
      id,
      token: 0,                      // 0 = emergency, displayed as "EMG"
      patient_id: `p-emg-${emergencyCounter}`,
      patient_name: body.patient_name,
      patient_age: 0,
      patient_gender: "O",
      chief_complaint: body.chief_complaint,
      status: "ARRIVED",
      wait_minutes: 0,
      scheduled_at: new Date().toISOString(),
      is_emergency: true,
      emergency_reason: body.reason,
    };
    queue.unshift(newApt);
    return HttpResponse.json(newApt);
  }),

  // ── Patient canvas ─────────────────────────────────────────────────────────
  http.get("/api/doctor/patients/:id", ({ params }) =>
    HttpResponse.json(getCanvas(params.id as string))
  ),
  http.get("/api/doctor/patients/:id/vitals", ({ params }) => {
    const c = getCanvas(params.id as string);
    return HttpResponse.json<CanvasVital[]>(c.recent_vitals);
  }),
  http.get("/api/doctor/patients/:id/medications", ({ params }) => {
    const c = getCanvas(params.id as string);
    return HttpResponse.json<CanvasMedication[]>(c.active_medications);
  }),
  http.get("/api/doctor/patients/:id/history", ({ params }) => {
    const c = getCanvas(params.id as string);
    return HttpResponse.json<CanvasVisit[]>(c.visit_history);
  }),

  // ── Clinical notes ─────────────────────────────────────────────────────────
  http.get("/api/doctor/notes/:patient_id", ({ params }) => {
    const patientId = params.patient_id as string;
    const sorted = NOTES
      .filter((n) => n.patient_id === patientId)
      .sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime());
    return HttpResponse.json(sorted);
  }),

  http.get("/api/doctor/notes/note/:id", ({ params }) => {
    const note = findNote(params.id as string);
    if (!note) return HttpResponse.json({ detail: "Not found" }, { status: 404 });
    return HttpResponse.json(note);
  }),

  http.post("/api/doctor/notes", async ({ request }) => {
    const body = (await request.json().catch(() => ({}))) as Partial<CreateNoteRequest>;
    if (!body.patient_id) {
      return HttpResponse.json({ detail: "patient_id is required" }, { status: 400 });
    }
    noteCounter += 1;
    const note: ClinicalNote = {
      id: `note-${noteCounter}`,
      patient_id: body.patient_id,
      doctor_id: DOCTOR_ID,
      doctor_name: DOCTOR_NAME,
      note_type: body.note_type ?? "SOAP",
      status: "DRAFT",
      subjective: body.subjective ?? "",
      objective:  body.objective  ?? "",
      assessment: body.assessment ?? "",
      plan:       body.plan       ?? "",
      ai_generated: body.ai_generated ?? false,
      parent_note_id: null,
      amendment_reason: null,
      version: 1,
      countersigned_by: null,
      countersigned_by_name: null,
      countersigned_at: null,
      signed_at: null,
      created_at: nowIso(),
    };
    NOTES.push(note);
    return HttpResponse.json(note, { status: 201 });
  }),

  http.patch("/api/doctor/notes/note/:id/draft", async ({ params, request }) => {
    const note = findNote(params.id as string);
    if (!note) return HttpResponse.json({ detail: "Not found" }, { status: 404 });
    if (note.status !== "DRAFT") {
      return HttpResponse.json(
        { detail: "Only DRAFT notes can be edited. Amend a finalised note instead." },
        { status: 409 }
      );
    }
    const body = (await request.json().catch(() => ({}))) as Partial<UpdateNoteDraftRequest>;
    if (body.subjective !== undefined) note.subjective = body.subjective;
    if (body.objective  !== undefined) note.objective  = body.objective;
    if (body.assessment !== undefined) note.assessment = body.assessment;
    if (body.plan       !== undefined) note.plan       = body.plan;
    return HttpResponse.json(note);
  }),

  http.patch("/api/doctor/notes/note/:id/sign", ({ params }) => {
    const note = findNote(params.id as string);
    if (!note) return HttpResponse.json({ detail: "Not found" }, { status: 404 });
    if (note.status !== "DRAFT") {
      return HttpResponse.json(
        { detail: `Cannot sign a note with status ${note.status}.` },
        { status: 409 }
      );
    }
    note.status = "FINALIZED";
    note.signed_at = nowIso();
    return HttpResponse.json(note);
  }),

  http.post("/api/doctor/notes/note/:id/amend", async ({ params, request }) => {
    const original = findNote(params.id as string);
    if (!original) return HttpResponse.json({ detail: "Not found" }, { status: 404 });
    if (original.status !== "FINALIZED") {
      return HttpResponse.json(
        { detail: "Only FINALIZED notes can be amended." },
        { status: 409 }
      );
    }
    const body = (await request.json().catch(() => ({}))) as Partial<AmendNoteRequest>;
    if (!body.reason || !body.reason.trim()) {
      return HttpResponse.json(
        { detail: "Amendment reason is required." },
        { status: 400 }
      );
    }
    noteCounter += 1;
    const amended: ClinicalNote = {
      id: `note-${noteCounter}`,
      patient_id: original.patient_id,
      doctor_id: DOCTOR_ID,
      doctor_name: DOCTOR_NAME,
      note_type: original.note_type,
      status: "FINALIZED",
      subjective: body.subjective ?? original.subjective,
      objective:  body.objective  ?? original.objective,
      assessment: body.assessment ?? original.assessment,
      plan:       body.plan       ?? original.plan,
      ai_generated: original.ai_generated,
      parent_note_id: original.id,
      amendment_reason: body.reason.trim(),
      version: original.version + 1,
      countersigned_by: null,
      countersigned_by_name: null,
      countersigned_at: null,
      signed_at: nowIso(),
      created_at: nowIso(),
    };
    NOTES.push(amended);
    return HttpResponse.json(amended, { status: 201 });
  }),

  http.post("/api/doctor/notes/note/:id/countersign", ({ params }) => {
    const note = findNote(params.id as string);
    if (!note) return HttpResponse.json({ detail: "Not found" }, { status: 404 });
    if (note.status !== "PENDING_COUNTERSIGNATURE") {
      return HttpResponse.json(
        { detail: "Note is not pending countersignature." },
        { status: 409 }
      );
    }
    note.status = "FINALIZED";
    note.countersigned_by = DOCTOR_ID;
    note.countersigned_by_name = DOCTOR_NAME;
    note.countersigned_at = nowIso();
    return HttpResponse.json(note);
  }),

  // ── AI: streaming patient brief (SSE) ──────────────────────────────────────
  http.post("/api/doctor/ai/patient-brief", async ({ request }) => {
    const body = (await request.json().catch(() => ({}))) as Partial<AIBriefRequest>;
    const canvas = getCanvas(body.patient_id ?? "p-101");

    const meds = canvas.active_medications.length
      ? canvas.active_medications.map((m) => `${m.name} ${m.frequency}`).join(", ")
      : "none";
    const allergies = canvas.allergies.length ? canvas.allergies.join(", ") : "none known";
    const lastVisit = canvas.visit_history[0];
    const lastVisitLine = lastVisit
      ? `Last seen ${new Date(lastVisit.date).toLocaleDateString()} for "${lastVisit.chief_complaint}" — ${lastVisit.diagnosis}.`
      : "No prior encounters on record.";
    const ccLine = body.chief_complaint
      ? ` Today presents with: ${body.chief_complaint}.`
      : "";

    const lines = [
      `**${canvas.name}**, ${canvas.age}y ${canvas.gender}, MRN ${canvas.mrn}.`,
      `- **Allergies**: ${allergies}`,
      `- **Active medications**: ${meds}`,
      `- **Recent encounter**: ${lastVisitLine}`,
      `- **Today**: ${body.chief_complaint || "OPD review."}${ccLine}`,
      `- **Items to address**: confirm adherence, review recent vitals, consider goals of care.`,
    ];
    const fullText = lines.join("\n");

    const encoder = new TextEncoder();
    const stream = new ReadableStream({
      async start(controller) {
        // Stream in word-ish chunks for a natural typing feel.
        const tokens = fullText.match(/\S+\s*|\s+/g) ?? [fullText];
        for (const tok of tokens) {
          controller.enqueue(
            encoder.encode(`data: ${JSON.stringify({ type: "token", content: tok })}\n\n`)
          );
          await new Promise((r) => setTimeout(r, 40));
        }
        controller.enqueue(encoder.encode(`data: ${JSON.stringify({ type: "done" })}\n\n`));
        controller.close();
      },
    });
    return new HttpResponse(stream, {
      headers: { "Content-Type": "text/event-stream" },
    });
  }),

  // ── AI: streaming SOAP generation (SSE) ────────────────────────────────────
  http.post("/api/doctor/ai/soap-generate", async ({ request }) => {
    const body = (await request.json().catch(() => ({}))) as Partial<AISoapRequest>;
    const transcript = body.transcript ?? "";

    const soap = {
      subjective:
        transcript.slice(0, 200) ||
        "Patient reports symptoms as documented during today's encounter.",
      objective:
        "Vitals reviewed. General examination unremarkable. Cardiovascular and respiratory exams within normal limits.",
      assessment:
        "Working diagnosis based on history and examination, pending investigation results. Differentials considered.",
      plan:
        "1. Investigations as indicated.\n2. Symptomatic management.\n3. Lifestyle counselling.\n4. Follow-up in 1–2 weeks or earlier if symptoms worsen.",
    };

    const fullText =
      `S:\n${soap.subjective}\n\n` +
      `O:\n${soap.objective}\n\n` +
      `A:\n${soap.assessment}\n\n` +
      `P:\n${soap.plan}\n`;

    const encoder = new TextEncoder();
    const stream = new ReadableStream({
      async start(controller) {
        const tokens = fullText.match(/\S+\s*|\s+/g) ?? [fullText];
        for (const tok of tokens) {
          controller.enqueue(
            encoder.encode(`data: ${JSON.stringify({ type: "token", content: tok })}\n\n`)
          );
          await new Promise((r) => setTimeout(r, 25));
        }
        controller.enqueue(
          encoder.encode(`data: ${JSON.stringify({ type: "soap", ...soap })}\n\n`)
        );
        controller.enqueue(encoder.encode(`data: ${JSON.stringify({ type: "done" })}\n\n`));
        controller.close();
      },
    });
    return new HttpResponse(stream, {
      headers: { "Content-Type": "text/event-stream" },
    });
  }),

  // ── Prescriptions ──────────────────────────────────────────────────────────
  http.get("/api/doctor/prescriptions", () => {
    const sorted = [...PRESCRIPTIONS].sort(
      (a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime()
    );
    return HttpResponse.json(sorted);
  }),

  http.get("/api/doctor/prescriptions/patient/:pid", ({ params }) => {
    const list = PRESCRIPTIONS
      .filter((p) => p.patient_id === params.pid)
      .sort((a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime());
    return HttpResponse.json(list);
  }),

  http.get("/api/doctor/prescriptions/:id", ({ params }) => {
    const rx = findPrescription(params.id as string);
    if (!rx) return HttpResponse.json({ detail: "Not found" }, { status: 404 });
    return HttpResponse.json(rx);
  }),

  http.post("/api/doctor/prescriptions", async ({ request }) => {
    const body = (await request.json().catch(() => ({}))) as Partial<CreatePrescriptionRequest>;
    if (!body.patient_id || !body.drugs || body.drugs.length === 0) {
      return HttpResponse.json(
        { detail: "patient_id and at least one drug are required" },
        { status: 400 }
      );
    }
    const canvas = getCanvas(body.patient_id);
    rxCounter += 1;
    const rx: Prescription = {
      id: `rx-${rxCounter}`,
      patient_id: body.patient_id,
      patient_name: canvas.name,
      patient_age: canvas.age,
      patient_gender: canvas.gender,
      doctor_id: DOCTOR_ID,
      doctor_name: DOCTOR_NAME,
      doctor_reg_no: DOCTOR_REG_NO,
      drugs: body.drugs,
      interaction_result: body.interaction_result ?? null,
      icd10_codes: body.icd10_codes ?? [],
      diagnosis: body.diagnosis ?? "",
      status: "DRAFT",
      signed_at: null,
      created_at: nowIso(),
    };
    PRESCRIPTIONS.push(rx);
    return HttpResponse.json(rx, { status: 201 });
  }),

  http.patch("/api/doctor/prescriptions/:id/sign", ({ params }) => {
    const rx = findPrescription(params.id as string);
    if (!rx) return HttpResponse.json({ detail: "Not found" }, { status: 404 });
    if (rx.status !== "DRAFT") {
      return HttpResponse.json(
        { detail: `Cannot sign prescription with status ${rx.status}` },
        { status: 409 }
      );
    }
    rx.status = "SIGNED";
    rx.signed_at = nowIso();
    return HttpResponse.json(rx);
  }),

  // ── IPD ────────────────────────────────────────────────────────────────────
  http.get("/api/doctor/ipd", () => {
    const sorted = [...IPD].sort(
      (a, b) => new Date(b.admitted_at).getTime() - new Date(a.admitted_at).getTime()
    );
    return HttpResponse.json(sorted);
  }),

  http.get("/api/doctor/ipd/:id", ({ params }) => {
    const adm = findAdmission(params.id as string);
    if (!adm) return HttpResponse.json({ detail: "Not found" }, { status: 404 });
    return HttpResponse.json(buildAdmissionDetail(adm));
  }),

  http.post("/api/doctor/ipd/:id/discharge", async ({ params, request }) => {
    const adm = findAdmission(params.id as string);
    if (!adm) return HttpResponse.json({ detail: "Not found" }, { status: 404 });
    if (adm.status === "DISCHARGED") {
      return HttpResponse.json({ detail: "Already discharged" }, { status: 409 });
    }
    const body = (await request.json().catch(() => ({}))) as { summary?: DischargeSummary };
    const summary = body.summary ?? {
      admission_reason: "", hospital_course: "", procedures: "",
      medications_on_discharge: "", follow_up_plan: "",
    };
    adm.status = "DISCHARGED";
    adm.discharged_at = nowIso();
    // Persist as a final note for audit
    const list = IPD_PROGRESS_NOTES[adm.id] ?? [];
    noteCounter += 1;
    list.push({
      id: `note-${noteCounter}`,
      patient_id: adm.patient_id,
      doctor_id: DOCTOR_ID, doctor_name: DOCTOR_NAME,
      note_type: "DISCHARGE", status: "FINALIZED",
      subjective: summary.admission_reason,
      objective:  summary.hospital_course,
      assessment: summary.procedures,
      plan: `Medications: ${summary.medications_on_discharge}\n\nFollow-up: ${summary.follow_up_plan}`,
      ai_generated: true,
      parent_note_id: null, amendment_reason: null, version: 1,
      countersigned_by: null, countersigned_by_name: null, countersigned_at: null,
      signed_at: nowIso(), created_at: nowIso(),
    });
    IPD_PROGRESS_NOTES[adm.id] = list;
    adm.notes_count = list.length;
    const detail = buildAdmissionDetail(adm);
    detail.discharge_summary = summary;
    return HttpResponse.json(detail);
  }),

  // ── AI: streaming discharge summary (SSE) ─────────────────────────────────
  http.post("/api/doctor/ai/discharge-summary", async ({ request }) => {
    const body = (await request.json().catch(() => ({}))) as { admission_id?: string };
    const adm = body.admission_id ? findAdmission(body.admission_id) : undefined;
    const patientLine = adm
      ? `${adm.patient_name}, ${adm.patient_age}y ${adm.patient_gender} — admitted to ${adm.ward} (${adm.bed_number})`
      : "Patient";
    const dx = adm?.admission_diagnosis ?? "Acute illness";

    const summary: DischargeSummary = {
      admission_reason: `${patientLine} for management of ${dx.toLowerCase()}.`,
      hospital_course:
        "Stable haemodynamically throughout admission. Treated with appropriate medical therapy. Symptoms resolved progressively. No acute complications.",
      procedures: "No invasive procedures performed during this admission.",
      medications_on_discharge:
        "1. Continue prior chronic medications as before admission.\n2. Add per discharge plan as discussed.\n3. Avoid NSAIDs unless otherwise indicated.",
      follow_up_plan:
        "Out-patient review in 7-10 days with primary specialist. Earlier review if symptoms recur. Lifestyle and adherence counselling provided to patient and family.",
    };

    const fullText =
      `ADMISSION REASON\n${summary.admission_reason}\n\n` +
      `HOSPITAL COURSE\n${summary.hospital_course}\n\n` +
      `PROCEDURES\n${summary.procedures}\n\n` +
      `MEDICATIONS ON DISCHARGE\n${summary.medications_on_discharge}\n\n` +
      `FOLLOW-UP PLAN\n${summary.follow_up_plan}\n`;

    const encoder = new TextEncoder();
    const stream = new ReadableStream({
      async start(controller) {
        const tokens = fullText.match(/\S+\s*|\s+/g) ?? [fullText];
        for (const tok of tokens) {
          controller.enqueue(
            encoder.encode(`data: ${JSON.stringify({ type: "token", content: tok })}\n\n`)
          );
          await new Promise((r) => setTimeout(r, 20));
        }
        controller.enqueue(
          encoder.encode(`data: ${JSON.stringify({ type: "discharge", ...summary })}\n\n`)
        );
        controller.enqueue(encoder.encode(`data: ${JSON.stringify({ type: "done" })}\n\n`));
        controller.close();
      },
    });
    return new HttpResponse(stream, { headers: { "Content-Type": "text/event-stream" } });
  }),

  // ── Schedule ───────────────────────────────────────────────────────────────
  http.get("/api/doctor/schedule", ({ request }) => {
    const url = new URL(request.url);
    const start = url.searchParams.get("start");
    const payload = buildScheduleResponse(start);
    return HttpResponse.json(payload);
  }),

  http.patch("/api/doctor/schedule/slots/:id", async ({ params, request }) => {
    const id = params.id as string;
    const body = (await request.json().catch(() => ({}))) as Partial<ToggleSlotRequest>;
    const slot = SCHEDULE_SLOTS.get(id);
    if (!slot) {
      return HttpResponse.json({ detail: "Slot not found" }, { status: 404 });
    }
    if (slot.status === "BOOKED") {
      return HttpResponse.json(
        { detail: "Cannot edit a booked slot. Cancel the appointment first." },
        { status: 409 }
      );
    }
    if (body.status === "BLOCKED") {
      slot.status = "BLOCKED";
      slot.block_reason = body.block_reason?.trim() || "Blocked";
    } else {
      slot.status = "AVAILABLE";
      slot.block_reason = null;
    }
    return HttpResponse.json(slot);
  }),

  http.post("/api/doctor/schedule/block", async ({ request }) => {
    const body = (await request.json().catch(() => ({}))) as Partial<BlockRangeRequest>;
    if (!body.date || !body.start_time || !body.end_time) {
      return HttpResponse.json(
        { detail: "date, start_time, end_time required" },
        { status: 400 }
      );
    }
    if (body.end_time <= body.start_time) {
      return HttpResponse.json(
        { detail: "end_time must be after start_time" },
        { status: 400 }
      );
    }
    const reason = (body.reason ?? "").trim() || "Blocked";
    const blocked: string[] = [];
    for (const slot of SCHEDULE_SLOTS.values()) {
      if (
        slot.date === body.date &&
        slot.status !== "BOOKED" &&
        slot.start_time >= body.start_time &&
        slot.start_time < body.end_time
      ) {
        slot.status = "BLOCKED";
        slot.block_reason = reason;
        blocked.push(slot.id);
      }
    }
    return HttpResponse.json({ blocked_slot_ids: blocked });
  }),

  // ── AI: drug-interaction check (JSON) ──────────────────────────────────────
  http.post("/api/doctor/ai/drug-interaction", async ({ request }) => {
    const body = (await request.json().catch(() => ({}))) as Partial<DrugInteractionRequest>;
    const canvas = getCanvas(body.patient_id ?? "p-101");
    const newDrugs = (body.new_drugs ?? []).map((d) => d.trim()).filter(Boolean);
    const current = body.current_medications ?? canvas.active_medications.map((m) => m.name);
    const allergies = body.allergies ?? canvas.allergies;

    const interactions: DrugInteractionResult["interactions"] = [];
    const allergy_conflicts: DrugInteractionResult["allergy_conflicts"] = [];

    // Tiny static rule set so the demo "feels" smart.
    const lc = (s: string) => s.toLowerCase();
    const has = (drug: string, list: string[]) =>
      list.some((c) => lc(c).includes(lc(drug)) || lc(drug).includes(lc(c)));

    for (const nd of newDrugs) {
      // Allergy conflict — Penicillin family
      for (const a of allergies) {
        if (lc(nd).includes("amoxicillin") && lc(a).includes("penicillin")) {
          allergy_conflicts.push({ drug: nd, allergy: a, severity: "MAJOR" });
        }
        if (lc(nd).includes("ibuprofen") && lc(a).includes("aspirin")) {
          allergy_conflicts.push({ drug: nd, allergy: a, severity: "MODERATE" });
        }
      }
      // Common interaction examples
      if (lc(nd).includes("clarithromycin") && has("amlodipine", current)) {
        interactions.push({
          drugs: [nd, "Amlodipine"],
          severity: "MODERATE",
          description:
            "Clarithromycin inhibits CYP3A4 metabolism of Amlodipine; may increase calcium-channel-blocker exposure and cause hypotension.",
        });
      }
      if (lc(nd).includes("warfarin") && has("aspirin", current)) {
        interactions.push({
          drugs: [nd, "Aspirin"],
          severity: "MAJOR",
          description: "Combined antiplatelet + anticoagulant therapy markedly increases bleeding risk.",
        });
      }
      if (lc(nd).includes("metformin") && lc(nd).includes("contrast")) {
        interactions.push({
          drugs: [nd],
          severity: "MAJOR",
          description: "Hold metformin around iodinated contrast administration to reduce lactic-acidosis risk.",
        });
      }
    }

    const overallRisk: DrugInteractionResult["overall_risk"] =
      allergy_conflicts.some((c) => c.severity === "MAJOR") ||
      interactions.some((i) => i.severity === "MAJOR")
        ? "HIGH"
        : interactions.some((i) => i.severity === "MODERATE") ||
          allergy_conflicts.some((c) => c.severity === "MODERATE")
        ? "MEDIUM"
        : interactions.length || allergy_conflicts.length
        ? "LOW"
        : "NONE";

    const recommendation =
      overallRisk === "HIGH"
        ? "Reconsider this combination — high-risk interaction or allergy conflict detected."
        : overallRisk === "MEDIUM"
        ? "Proceed with monitoring; verify dosing and watch for adverse effects."
        : overallRisk === "LOW"
        ? "Minor risk only; counsel patient and document plan."
        : "No clinically significant interactions or allergy conflicts detected.";

    const result: DrugInteractionResult = {
      interactions,
      allergy_conflicts,
      overall_risk: overallRisk,
      recommendation,
    };
    return HttpResponse.json(result);
  }),

  // ── Notifications ──────────────────────────────────────────────────────────

  // GET /api/doctor/notifications  — list (most-recent first, last 20)
  http.get("/api/doctor/notifications", () => {
    const sorted = [...NOTIFICATIONS].sort(
      (a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime()
    );
    return HttpResponse.json<DoctorNotification[]>(sorted.slice(0, 20));
  }),

  // PATCH /api/doctor/notifications/:id/read  — mark single read
  http.patch("/api/doctor/notifications/:id/read", ({ params }) => {
    const notif = NOTIFICATIONS.find((n) => n.id === params.id);
    if (!notif) return HttpResponse.json({ detail: "Not found" }, { status: 404 });
    notif.is_read = true;
    return HttpResponse.json<DoctorNotification>(notif);
  }),

  // POST /api/doctor/notifications/read-all  — mark all read
  http.post("/api/doctor/notifications/read-all", () => {
    let updated = 0;
    for (const n of NOTIFICATIONS) {
      if (!n.is_read) { n.is_read = true; updated += 1; }
    }
    return HttpResponse.json<{ updated: number }>({ updated });
  }),

  // ── Clinical templates ─────────────────────────────────────────────────────

  // GET /api/doctor/templates  — list all (optional ?specialty= filter)
  http.get("/api/doctor/templates", ({ request }) => {
    const url = new URL(request.url);
    const specialty = url.searchParams.get("specialty");
    const filtered = specialty
      ? TEMPLATES.filter((t) => t.specialty === specialty)
      : TEMPLATES;
    return HttpResponse.json<ClinicalTemplate[]>(filtered);
  }),

  // GET /api/doctor/templates/:id  — single template
  http.get("/api/doctor/templates/:id", ({ params }) => {
    const tpl = TEMPLATES.find((t) => t.id === params.id);
    if (!tpl) return HttpResponse.json({ detail: "Not found" }, { status: 404 });
    return HttpResponse.json<ClinicalTemplate>(tpl);
  }),
];
