/**
 * Simulated analytics data layer — `doctor_detail` + `patient_detail`.
 *
 * The Leadership Analytics MVP needs two new domains (Doctor Details and
 * Patient Details) plus the demographic / staffing aggregations that drive
 * the dashboard widgets. The production system will source these from the
 * backend's synthetic analytics database, but for the offline demo path we
 * generate them here deterministically so:
 *
 *   • numbers are stable across reloads (no hydration mismatch, no flicker),
 *   • the dataset is self-contained (works with or without the API), and
 *   • the shapes mirror the eventual `doctor_detail` / `patient_detail`
 *     tables 1:1, so wiring a real endpoint later is a drop-in swap.
 *
 * Everything is computed from a fixed reference date and a seeded PRNG —
 * no `Date.now()` / `Math.random()` — to keep the demo reproducible.
 */

// ── Reference clock (fixed for determinism) ───────────────────────────────────
export const TODAY = new Date("2026-06-23T00:00:00Z");

// ── Seeded PRNG (mulberry32) ──────────────────────────────────────────────────
function mulberry32(seed: number): () => number {
  return function () {
    seed |= 0;
    seed = (seed + 0x6d2b79f5) | 0;
    let t = Math.imul(seed ^ (seed >>> 15), 1 | seed);
    t = (t + Math.imul(t ^ (t >>> 7), 61 | t)) ^ t;
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

const pick = <T>(rng: () => number, arr: readonly T[]): T => arr[Math.floor(rng() * arr.length)];
const between = (rng: () => number, lo: number, hi: number): number =>
  Math.floor(rng() * (hi - lo + 1)) + lo;

// ── Domain enums ──────────────────────────────────────────────────────────────
export const BRANCHES = ["Kanpur", "Lucknow", "Gorakhpur"] as const;
export type Branch = (typeof BRANCHES)[number];

export const SPECIALTIES = [
  "Cardiology",
  "Orthopedics",
  "Neurology",
  "Pediatrics",
  "General Medicine",
  "Gynecology",
  "Oncology",
  "Pulmonology",
  "Nephrology",
  "Dermatology",
] as const;
export type Specialty = (typeof SPECIALTIES)[number];

export type Availability = "Available" | "In Surgery" | "On Leave" | "Off Duty";
export type Gender = "Male" | "Female" | "Other";
export type AdmissionStatus = "Admitted" | "Observation" | "Discharged";

// ── Table row shapes (mirror the eventual SQL tables) ─────────────────────────
export interface DoctorDetail {
  id: string;
  name: string;
  specialty: Specialty;
  department: string;
  experienceYears: number;
  branch: Branch;
  availability: Availability;
  rating: number; // 0–5
  patientsToday: number;
}

export interface PatientDetail {
  id: string;
  name: string;
  age: number;
  gender: Gender;
  admissionDate: string; // ISO date (YYYY-MM-DD)
  primaryDiagnosis: string;
  department: string;
  branch: Branch;
  status: AdmissionStatus;
  attendingDoctorId: string;
}

// ── Name pools (synthetic — no real PII) ──────────────────────────────────────
const FIRST = [
  "Aarav", "Priya", "Rohan", "Ananya", "Vikram", "Neha", "Arjun", "Kavya",
  "Sanjay", "Meera", "Rahul", "Pooja", "Aditya", "Ishita", "Karan", "Divya",
  "Manish", "Sneha", "Nikhil", "Riya", "Suresh", "Anjali", "Deepak", "Sunita",
  "Amit", "Shreya", "Vivek", "Tanvi", "Rajesh", "Nisha",
];
const LAST = [
  "Sharma", "Verma", "Gupta", "Singh", "Yadav", "Mishra", "Tiwari", "Pandey",
  "Srivastava", "Agarwal", "Chauhan", "Dubey", "Saxena", "Kapoor", "Joshi",
];

const DEPT_BY_SPECIALTY: Record<Specialty, string> = {
  Cardiology: "Cardiac Sciences",
  Orthopedics: "Orthopaedics",
  Neurology: "Neuro Sciences",
  Pediatrics: "Child Care",
  "General Medicine": "Internal Medicine",
  Gynecology: "Women & Child",
  Oncology: "Cancer Care",
  Pulmonology: "Respiratory",
  Nephrology: "Renal Sciences",
  Dermatology: "Skin & Cosmetology",
};

const DIAGNOSIS_BY_SPECIALTY: Record<Specialty, readonly string[]> = {
  Cardiology: ["Acute MI", "Arrhythmia", "Heart Failure", "Hypertension"],
  Orthopedics: ["Fracture (Femur)", "Knee Replacement", "Spinal Stenosis", "Osteoarthritis"],
  Neurology: ["Ischemic Stroke", "Epilepsy", "Migraine", "Parkinson's"],
  Pediatrics: ["Bronchiolitis", "Dengue", "Neonatal Jaundice", "Gastroenteritis"],
  "General Medicine": ["Type 2 Diabetes", "Pneumonia", "Sepsis", "Anaemia"],
  Gynecology: ["Caesarean Delivery", "Fibroids", "PCOS", "Endometriosis"],
  Oncology: ["Breast Carcinoma", "Lymphoma", "Lung Carcinoma", "Leukaemia"],
  Pulmonology: ["COPD", "Asthma Exacerbation", "Tuberculosis", "Pulmonary Embolism"],
  Nephrology: ["Chronic Kidney Disease", "Acute Kidney Injury", "Nephrotic Syndrome", "Renal Calculi"],
  Dermatology: ["Psoriasis", "Cellulitis", "Eczema", "Melanoma Screen"],
};

const AVAILABILITY: readonly Availability[] = ["Available", "Available", "In Surgery", "On Leave", "Off Duty"];
const GENDERS: readonly Gender[] = ["Male", "Female", "Female", "Other"];
const STATUSES: readonly AdmissionStatus[] = ["Admitted", "Admitted", "Observation", "Discharged"];

// ── Generators ────────────────────────────────────────────────────────────────
function buildDoctors(): DoctorDetail[] {
  const rng = mulberry32(0xc0ffee);
  const out: DoctorDetail[] = [];
  // Weighted distribution — bigger specialties get more doctors.
  const weights: Partial<Record<Specialty, number>> = {
    "General Medicine": 8, Cardiology: 6, Pediatrics: 6, Orthopedics: 5,
    Gynecology: 5, Neurology: 4, Pulmonology: 4, Nephrology: 3,
    Oncology: 3, Dermatology: 2,
  };
  let n = 1;
  for (const specialty of SPECIALTIES) {
    const count = weights[specialty] ?? 3;
    for (let i = 0; i < count; i++) {
      const name = `Dr. ${pick(rng, FIRST)} ${pick(rng, LAST)}`;
      out.push({
        id: `DOC-${String(n).padStart(3, "0")}`,
        name,
        specialty,
        department: DEPT_BY_SPECIALTY[specialty],
        experienceYears: between(rng, 3, 28),
        branch: pick(rng, BRANCHES),
        availability: pick(rng, AVAILABILITY),
        rating: Math.round((3.8 + rng() * 1.2) * 10) / 10,
        patientsToday: between(rng, 4, 22),
      });
      n++;
    }
  }
  return out;
}

function buildPatients(doctors: DoctorDetail[]): PatientDetail[] {
  const rng = mulberry32(0x5eed42);
  const out: PatientDetail[] = [];
  const total = 220;
  for (let i = 1; i <= total; i++) {
    const doctor = pick(rng, doctors);
    const specialty = doctor.specialty;
    // Age skews by specialty so demographics look believable.
    let age: number;
    if (specialty === "Pediatrics") age = between(rng, 0, 16);
    else if (specialty === "Gynecology") age = between(rng, 19, 45);
    else if (specialty === "Oncology" || specialty === "Cardiology" || specialty === "Nephrology")
      age = between(rng, 40, 85);
    else age = between(rng, 18, 80);

    // Admission within the last ~240 days, clustered toward recent months.
    const daysAgo = Math.floor(Math.pow(rng(), 1.5) * 240);
    const d = new Date(TODAY.getTime() - daysAgo * 86400000);
    const admissionDate = d.toISOString().slice(0, 10);

    out.push({
      id: `PAT-${String(i).padStart(4, "0")}`,
      name: `${pick(rng, FIRST)} ${pick(rng, LAST)}`,
      age,
      gender: specialty === "Gynecology" ? "Female" : pick(rng, GENDERS),
      admissionDate,
      primaryDiagnosis: pick(rng, DIAGNOSIS_BY_SPECIALTY[specialty]),
      department: doctor.department,
      branch: doctor.branch,
      status: pick(rng, STATUSES),
      attendingDoctorId: doctor.id,
    });
  }
  return out;
}

export const DOCTOR_DETAILS: DoctorDetail[] = buildDoctors();
export const PATIENT_DETAILS: PatientDetail[] = buildPatients(DOCTOR_DETAILS);

// ── Aggregations / analytics helpers ──────────────────────────────────────────
export interface Filters {
  branch: Branch | "all";
  specialty: Specialty | "all";
  /** Lookback window in days (admissions on/after TODAY − days). 0 = all time. */
  days: number;
}

export const DEFAULT_FILTERS: Filters = { branch: "all", specialty: "all", days: 240 };

export function filterDoctors(rows: DoctorDetail[], f: Filters): DoctorDetail[] {
  return rows.filter(
    (d) =>
      (f.branch === "all" || d.branch === f.branch) &&
      (f.specialty === "all" || d.specialty === f.specialty),
  );
}

export function filterPatients(rows: PatientDetail[], f: Filters): PatientDetail[] {
  const cutoff = f.days > 0 ? TODAY.getTime() - f.days * 86400000 : 0;
  const specDept = f.specialty === "all" ? null : DEPT_BY_SPECIALTY[f.specialty];
  return rows.filter(
    (p) =>
      (f.branch === "all" || p.branch === f.branch) &&
      (specDept === null || p.department === specDept) &&
      (cutoff === 0 || new Date(p.admissionDate).getTime() >= cutoff),
  );
}

export interface Bucket {
  label: string;
  value: number;
}

/** Age distribution across clinical bands. */
export function ageDistribution(patients: PatientDetail[]): Bucket[] {
  const bands: { label: string; lo: number; hi: number }[] = [
    { label: "0–17", lo: 0, hi: 17 },
    { label: "18–34", lo: 18, hi: 34 },
    { label: "35–49", lo: 35, hi: 49 },
    { label: "50–64", lo: 50, hi: 64 },
    { label: "65+", lo: 65, hi: 200 },
  ];
  return bands.map((b) => ({
    label: b.label,
    value: patients.filter((p) => p.age >= b.lo && p.age <= b.hi).length,
  }));
}

export function genderSplit(patients: PatientDetail[]): Bucket[] {
  const order: Gender[] = ["Male", "Female", "Other"];
  return order.map((g) => ({ label: g, value: patients.filter((p) => p.gender === g).length }));
}

/** Monthly admissions trend over the last `months` calendar months. */
export function admissionsTrend(patients: PatientDetail[], months = 8): Bucket[] {
  const out: Bucket[] = [];
  const fmt = (d: Date) => d.toLocaleString("en-US", { month: "short" });
  for (let i = months - 1; i >= 0; i--) {
    const ref = new Date(TODAY.getFullYear(), TODAY.getMonth() - i, 1);
    const next = new Date(TODAY.getFullYear(), TODAY.getMonth() - i + 1, 1);
    const value = patients.filter((p) => {
      const t = new Date(p.admissionDate).getTime();
      return t >= ref.getTime() && t < next.getTime();
    }).length;
    out.push({ label: fmt(ref), value });
  }
  return out;
}

export function doctorsPerSpecialty(doctors: DoctorDetail[]): Bucket[] {
  return SPECIALTIES.map((s) => ({
    label: s,
    value: doctors.filter((d) => d.specialty === s).length,
  }))
    .filter((b) => b.value > 0)
    .sort((a, b) => b.value - a.value);
}

export interface DeptLoad {
  department: string;
  patients: number;
  doctors: number;
  ratio: number; // patients per doctor
}

/** Department load + patient-to-doctor ratio. */
export function departmentLoad(doctors: DoctorDetail[], patients: PatientDetail[]): DeptLoad[] {
  const depts = Array.from(new Set(doctors.map((d) => d.department)));
  return depts
    .map((department) => {
      const docCount = doctors.filter((d) => d.department === department).length;
      const patCount = patients.filter((p) => p.department === department).length;
      return {
        department,
        patients: patCount,
        doctors: docCount,
        ratio: docCount > 0 ? Math.round((patCount / docCount) * 10) / 10 : 0,
      };
    })
    .filter((d) => d.doctors > 0)
    .sort((a, b) => b.ratio - a.ratio);
}

export interface Kpis {
  totalPatients: number;
  admittedNow: number;
  totalDoctors: number;
  availableDoctors: number;
  avgAge: number;
  patientsPerDoctor: number;
  avgRating: number;
}

export function computeKpis(doctors: DoctorDetail[], patients: PatientDetail[]): Kpis {
  const admitted = patients.filter((p) => p.status !== "Discharged").length;
  const available = doctors.filter((d) => d.availability === "Available").length;
  const avgAge = patients.length
    ? Math.round(patients.reduce((s, p) => s + p.age, 0) / patients.length)
    : 0;
  const avgRating = doctors.length
    ? Math.round((doctors.reduce((s, d) => s + d.rating, 0) / doctors.length) * 10) / 10
    : 0;
  return {
    totalPatients: patients.length,
    admittedNow: admitted,
    totalDoctors: doctors.length,
    availableDoctors: available,
    avgAge,
    patientsPerDoctor: doctors.length
      ? Math.round((patients.length / doctors.length) * 10) / 10
      : 0,
    avgRating,
  };
}
