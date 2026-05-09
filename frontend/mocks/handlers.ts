import { http, HttpResponse } from "msw";

// ── Seed-matching mock data ───────────────────────────────────────────────────
const HOSPITALS = [
  { id: "h1", name: "Regency Hospital Kanpur", city: "Kanpur", address: "Civil Lines, Kanpur — 208001", phone: "0512-1234567", nabh_accredited: true, image_url: null },
  { id: "h2", name: "Regency Hospital Lucknow", city: "Lucknow", address: "Hazratganj, Lucknow — 226001", phone: "0522-7654321", nabh_accredited: true, image_url: null },
  { id: "h3", name: "Regency Hospital Gorakhpur", city: "Gorakhpur", address: "Medical College Road, Gorakhpur — 273013", phone: "0551-9876543", nabh_accredited: false, image_url: null },
];

const SPECIALTIES = [
  { id: "s1", name: "Cardiology", name_hi: "हृदयरोग", icon: "❤️", doctor_count: 5 },
  { id: "s2", name: "Orthopedics", name_hi: "अस्थिरोग", icon: "🦴", doctor_count: 4 },
  { id: "s3", name: "Neurology", name_hi: "तंत्रिकारोग", icon: "🧠", doctor_count: 3 },
  { id: "s4", name: "Pediatrics", name_hi: "बालरोग", icon: "👶", doctor_count: 6 },
  { id: "s5", name: "General Medicine", name_hi: "सामान्य चिकित्सा", icon: "🩺", doctor_count: 8 },
  { id: "s6", name: "Gynecology", name_hi: "स्त्रीरोग", icon: "🌸", doctor_count: 4 },
  { id: "s7", name: "Dermatology", name_hi: "त्वचारोग", icon: "🪷", doctor_count: 3 },
  { id: "s8", name: "Ophthalmology", name_hi: "नेत्ररोग", icon: "👁️", doctor_count: 2 },
];

const DOCTORS = [
  {
    id: "d1", name: "Dr. Priya Sharma", specialty: "Cardiology", specialty_hi: "हृदयरोग",
    hospital: "Regency Hospital Kanpur", city: "Kanpur", experience_years: 15,
    rating: 4.9, review_count: 248, consultation_fee: 800,
    languages: ["Hindi", "English"], available_days: ["Mon", "Wed", "Fri"],
    image_url: null, qualifications: ["MBBS", "MD", "DM (Cardiology)"],
    bio: "Dr. Priya Sharma is a senior cardiologist with over 15 years of experience in interventional cardiology.",
    next_available: new Date(Date.now() + 86400000).toISOString(),
  },
  {
    id: "d2", name: "Dr. Amit Verma", specialty: "Orthopedics", specialty_hi: "अस्थिरोग",
    hospital: "Regency Hospital Lucknow", city: "Lucknow", experience_years: 12,
    rating: 4.7, review_count: 182, consultation_fee: 700,
    languages: ["Hindi", "English"], available_days: ["Tue", "Thu", "Sat"],
    image_url: null, qualifications: ["MBBS", "MS (Ortho)"],
    bio: "Specialist in joint replacement and sports injuries.",
    next_available: null,
  },
  {
    id: "d3", name: "Dr. Sunita Gupta", specialty: "Pediatrics", specialty_hi: "बालरोग",
    hospital: "Regency Hospital Gorakhpur", city: "Gorakhpur", experience_years: 10,
    rating: 4.8, review_count: 316, consultation_fee: 600,
    languages: ["Hindi"], available_days: ["Mon", "Tue", "Wed", "Thu", "Fri"],
    image_url: null, qualifications: ["MBBS", "DCH", "MD (Pediatrics)"],
    bio: "Dedicated pediatrician focused on child health and development.",
    next_available: new Date(Date.now() + 172800000).toISOString(),
  },
];

const SLOTS = Array.from({ length: 8 }, (_, i) => ({
  id: `slot-${i + 1}`,
  start_time: `${9 + i}:00`,
  end_time: `${9 + i}:30`,
  is_available: i !== 2 && i !== 5,
}));

const DASHBOARD = {
  patient: {
    id: "p1", name: "Demo Patient", mobile: "9876543210",
    dob: "1985-06-15", gender: "male", blood_group: "O+",
    health_score: 78,
    ai_summary: "Your health indicators are generally good. Blood pressure is within normal range. Consider increasing physical activity to improve your cardiovascular health score.",
  },
  latest_vitals: {
    id: "v1", recorded_at: new Date(Date.now() - 3600000).toISOString(),
    bp_systolic: 122, bp_diastolic: 80, heart_rate: 72,
    spo2: 98, weight_kg: 74, blood_sugar: 96,
  },
  upcoming_appointments: [
    {
      id: "a1", doctor_name: "Dr. Priya Sharma", specialty: "Cardiology",
      hospital: "Regency Hospital Kanpur",
      appointment_date: new Date(Date.now() + 5 * 86400000).toISOString().split("T")[0],
      start_time: "10:00", status: "confirmed", type: "opd", chief_complaint: "Chest discomfort",
    },
  ],
  active_medications: [
    { id: "m1", name: "Metformin", dosage: "500mg", frequency: "Twice daily", refill_due: new Date(Date.now() + 5 * 86400000).toISOString(), with_food: true },
    { id: "m2", name: "Atorvastatin", dosage: "10mg", frequency: "Once daily", refill_due: null, with_food: false },
  ],
  risk_scores: [
    { condition: "Diabetes", score: 45, level: "moderate" },
    { condition: "Cardiovascular", score: 22, level: "low" },
    { condition: "Hypertension", score: 30, level: "low" },
  ],
};

const OPERATIONS = {
  facility_id: "h1",
  metrics: [
    { key: "bed_occupancy", value_current: 142, value_total: 200, unit: "%", trend: "up", alert_level: "warn" },
    { key: "icu_occupancy", value_current: 18, value_total: 24, unit: "%", trend: "stable", alert_level: "warn" },
    { key: "opd_today", value_current: 87, value_total: null, unit: "patients", trend: "up", alert_level: "ok" },
    { key: "surgery_today", value_current: 6, value_total: null, unit: "cases", trend: "stable", alert_level: "ok" },
    { key: "avg_wait_time", value_current: 24, value_total: null, unit: "min", trend: "up", alert_level: "warn" },
    { key: "er_load", value_current: 78, value_total: 100, unit: "%", trend: "down", alert_level: "ok" },
  ],
  alerts: [
    { id: "al1", message: "ICU at 75% capacity — consider early discharge planning", severity: "warn", created_at: new Date(Date.now() - 1800000).toISOString() },
    { id: "al2", message: "OPD wait time exceeding 20 min target in Cardiology", severity: "warn", created_at: new Date(Date.now() - 3600000).toISOString() },
  ],
  department_loads: [
    { department_name: "Cardiology", load_percent: 85, current_patients: 17, average_wait_minutes: 28 },
    { department_name: "Orthopedics", load_percent: 60, current_patients: 12, average_wait_minutes: 15 },
    { department_name: "Pediatrics", load_percent: 45, current_patients: 9, average_wait_minutes: 10 },
    { department_name: "Emergency", load_percent: 78, current_patients: 23, average_wait_minutes: 8 },
    { department_name: "General Medicine", load_percent: 70, current_patients: 21, average_wait_minutes: 22 },
  ],
};

// ── Handlers ──────────────────────────────────────────────────────────────────
export const handlers = [
  // Auth
  http.post("/api/auth/otp/send", () =>
    HttpResponse.json({ message: "OTP sent successfully" })
  ),
  http.post("/api/auth/otp/verify", () =>
    HttpResponse.json({
      // JWT with sub=p1, role=patient, patient_id=p1 (base64-encoded mock)
      access_token: "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiJwMSIsInJvbGUiOiJwYXRpZW50IiwicGF0aWVudF9pZCI6InAxIn0.mock",
      token_type: "bearer",
    })
  ),

  // Hospitals
  http.get("/api/hospitals", () => HttpResponse.json(HOSPITALS)),
  http.get("/api/hospitals/:id", ({ params }) => {
    const h = HOSPITALS.find((x) => x.id === params.id) ?? HOSPITALS[0];
    return HttpResponse.json({ ...h, specialties: ["Cardiology", "Orthopedics", "Pediatrics"], bed_count: 200, icu_count: 24, emergency_phone: h.phone, lat: null, lng: null });
  }),

  // Specialties
  http.get("/api/specialties", () => HttpResponse.json(SPECIALTIES)),

  // Doctors
  http.get("/api/doctors", ({ request }) => {
    const url = new URL(request.url);
    const search = url.searchParams.get("search")?.toLowerCase() ?? "";
    const specialty = url.searchParams.get("specialty") ?? "";
    const city = url.searchParams.get("city") ?? "";
    let result = DOCTORS;
    if (search) result = result.filter((d) => d.name.toLowerCase().includes(search) || d.specialty.toLowerCase().includes(search));
    if (specialty) result = result.filter((d) => d.specialty === specialty);
    if (city) result = result.filter((d) => d.city === city);
    return HttpResponse.json(result);
  }),
  http.get("/api/doctors/:id", ({ params }) => {
    const d = DOCTORS.find((x) => x.id === params.id) ?? DOCTORS[0];
    return HttpResponse.json(d);
  }),
  http.get("/api/doctors/:id/slots", () =>
    HttpResponse.json([{ date: new Date().toISOString().split("T")[0], slots: SLOTS }])
  ),

  // Appointments
  http.post("/api/appointments", () =>
    HttpResponse.json({ id: "new-appt", ...DASHBOARD.upcoming_appointments[0], status: "confirmed" })
  ),
  http.get("/api/appointments/mine", () =>
    HttpResponse.json(DASHBOARD.upcoming_appointments)
  ),
  http.patch("/api/appointments/:id/cancel", ({ params }) =>
    HttpResponse.json({ ...DASHBOARD.upcoming_appointments[0], id: params.id as string, status: "cancelled" })
  ),

  // Portal
  http.get("/api/patients/me/dashboard", () => HttpResponse.json(DASHBOARD)),
  http.get("/api/patients/me/vitals", () =>
    HttpResponse.json([DASHBOARD.latest_vitals])
  ),
  http.get("/api/patients/me/records", () =>
    HttpResponse.json([
      { id: "r1", record_type: "lab_report", title: "CBC Report", file_url: null, recorded_at: new Date(Date.now() - 7 * 86400000).toISOString() },
      { id: "r2", record_type: "imaging", title: "Chest X-Ray", file_url: null, recorded_at: new Date(Date.now() - 14 * 86400000).toISOString() },
    ])
  ),
  http.get("/api/patients/me/medications", () =>
    HttpResponse.json(DASHBOARD.active_medications.map((m) => ({ ...m, start_date: new Date(Date.now() - 30 * 86400000).toISOString(), end_date: null })))
  ),

  // Operations
  http.get("/api/operations/metrics", () => HttpResponse.json(OPERATIONS)),

  // Grievance
  http.post("/api/grievance", () =>
    HttpResponse.json({ id: "g1", message: "Grievance submitted successfully" })
  ),
  http.get("/api/grievance", () =>
    HttpResponse.json([
      { id: "g1", name: "Ramesh Kumar", email: "ramesh@example.com", subject: "Long waiting time at OPD", description: "I had to wait for over 2 hours at the OPD despite having a confirmed appointment. The staff were unresponsive to queries.", status: "open", created_at: new Date(Date.now() - 2 * 86400000).toISOString(), updated_at: new Date(Date.now() - 2 * 86400000).toISOString() },
      { id: "g2", name: "Sunita Devi", email: "sunita@example.com", subject: "Billing discrepancy", description: "The bill I received does not match the treatment I received. There are extra charges listed.", status: "in_progress", created_at: new Date(Date.now() - 5 * 86400000).toISOString(), updated_at: new Date(Date.now() - 1 * 86400000).toISOString() },
    ])
  ),
  http.patch("/api/grievance/:id/status", ({ params }) =>
    HttpResponse.json({ id: params.id, status: "resolved" })
  ),

  // Aria SSE — streaming mock
  http.post("/api/aria/chat", () => {
    const encoder = new TextEncoder();
    const stream = new ReadableStream({
      async start(controller) {
        const tokens = ["Based on your symptoms, ", "I recommend consulting a ", "specialist. ", "Please monitor your condition closely."];
        for (const t of tokens) {
          controller.enqueue(encoder.encode(`data: ${JSON.stringify({ type: "token", content: t })}\n\n`));
          await new Promise((r) => setTimeout(r, 100));
        }
        controller.enqueue(encoder.encode(`data: ${JSON.stringify({ type: "triage", severity: "routine", specialty: "General Medicine", confidence: 0.82, suggested_doctors: [DOCTORS[2]] })}\n\n`));
        controller.enqueue(encoder.encode(`data: ${JSON.stringify({ type: "done" })}\n\n`));
        controller.close();
      },
    });
    return new HttpResponse(stream, { headers: { "Content-Type": "text/event-stream" } });
  }),

  // Co-pilot SSE — streaming mock
  http.post("/api/copilot/brief", () => {
    const encoder = new TextEncoder();
    const stream = new ReadableStream({
      async start(controller) {
        const tokens = ["Patient presents with ", "chief complaint. ", "Clinical assessment suggests ", "further investigation needed."];
        for (const t of tokens) {
          controller.enqueue(encoder.encode(`data: ${JSON.stringify({ type: "token", content: t })}\n\n`));
          await new Promise((r) => setTimeout(r, 80));
        }
        controller.enqueue(encoder.encode(`data: ${JSON.stringify({ type: "differential", condition: "Hypertension", probability: 0.75, reasoning: "Elevated BP readings consistent with this diagnosis", investigations: ["CBC", "LFT", "ECG"] })}\n\n`));
        controller.enqueue(encoder.encode(`data: ${JSON.stringify({ type: "differential", condition: "Anxiety Disorder", probability: 0.45, reasoning: "Symptoms may be stress-related", investigations: ["Thyroid Panel"] })}\n\n`));
        controller.enqueue(encoder.encode(`data: ${JSON.stringify({ type: "done" })}\n\n`));
        controller.close();
      },
    });
    return new HttpResponse(stream, { headers: { "Content-Type": "text/event-stream" } });
  }),

  http.post("/api/copilot/soap", () => {
    const encoder = new TextEncoder();
    const stream = new ReadableStream({
      async start(controller) {
        await new Promise((r) => setTimeout(r, 200));
        controller.enqueue(encoder.encode(`data: ${JSON.stringify({ type: "soap", subjective: "Patient reports chest discomfort and mild breathlessness for 2 days.", objective: "BP: 138/88 mmHg. HR: 82 bpm. SpO2: 97%. Mild tachycardia noted.", assessment: "Possible hypertensive episode with anxiety component. Rule out cardiac cause.", plan: "1. ECG and cardiac enzymes. 2. Start Amlodipine 5mg OD. 3. Follow up in 3 days. 4. Lifestyle modification counseling." })}\n\n`));
        controller.enqueue(encoder.encode(`data: ${JSON.stringify({ type: "done" })}\n\n`));
        controller.close();
      },
    });
    return new HttpResponse(stream, { headers: { "Content-Type": "text/event-stream" } });
  }),

  // Search
  http.get("/api/search", () => HttpResponse.json([])),
];
