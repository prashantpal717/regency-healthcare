/**
 * MSW handlers for the Aria LangGraph chatbot — used when
 * NEXT_PUBLIC_USE_MSW=true so the chat works without a running backend.
 *
 * Behaviour
 * ---------
 * Returns hand-rolled responses keyed off simple keyword matches so the
 * Aria UI exercises every render path: regular reply, emergency, consent
 * prompt, off-scope, and the in-chat booking flow.
 */

import { http, HttpResponse } from "msw";

import type {
  AriaChatRequest,
  AriaBookingRequest,
} from "@/lib/api";

const EMERGENCY = (
  "🚑 **Call 1800-123-1337 immediately** — Regency 24×7 toll-free emergency line.\n\n" +
  "• Ambulance dispatched on call (Kanpur · Lucknow · Gorakhpur)\n" +
  "• 24×7 trauma & ICU at Tower 1 Kanpur and Lucknow centre"
);

const CARDIO_REPLY = (
  "Regency offers full cardiac care — ECG, Echo, TMT, angioplasty, pacemaker, " +
  "and CABG surgery. Available at Tower 1 Kanpur and the Lucknow centre.\n\n" +
  "• Book cardiac OPD: 92 2805 2805\n" +
  "• Emergency line: 1800-123-1337"
);

const OFF_SCOPE = (
  "I'm Aria, specialized for Regency Healthcare queries. " +
  "How can I help with our services, appointments, or doctors?"
);

const CONSENT_PROMPT = (
  "🔒 Per India's DPDP Act 2023, I need consent to use your name and phone " +
  "for this session. Do you consent? (Yes / No)"
);

function pickReply(message: string): {
  response: string;
  intent: string;
  requires_handoff: boolean;
} {
  const m = message.toLowerCase();
  if (/(emergency|ambulance|heart attack|stroke|unconscious|bleeding)/.test(m)) {
    return { response: EMERGENCY, intent: "emergency", requires_handoff: true };
  }
  if (/(heart|cardio|cardiology|chest pain)/.test(m)) {
    return { response: CARDIO_REPLY, intent: "regency_info", requires_handoff: false };
  }
  if (/(book|appointment|opd|consult)/.test(m)) {
    return {
      response:
        "I can help you book an appointment. Tell me which specialty and city, " +
        "or tap the **📅 Book Appointment** chip below to start a guided booking.",
      intent: "appointment",
      requires_handoff: false,
    };
  }
  if (/(my name|phone|contact)/.test(m)) {
    return { response: CONSENT_PROMPT, intent: "appointment", requires_handoff: false };
  }
  if (/(hi|hello|hey|namaste|namaskar)/.test(m)) {
    return {
      response: "Hello! How can I help you with Regency Healthcare today?",
      intent: "greeting",
      requires_handoff: false,
    };
  }
  if (/(weather|movie|news|cricket)/.test(m)) {
    return { response: OFF_SCOPE, intent: "off_scope", requires_handoff: true };
  }
  return {
    response:
      "For this query please call 92 2805 2805. Our team can give you detailed help.",
    intent: "regency_info",
    requires_handoff: true,
  };
}

export const ariaHandlers = [
  http.post("/api/aria/chat", async ({ request }) => {
    const body = (await request.json()) as AriaChatRequest;
    const picked = pickReply(body.message);
    return HttpResponse.json({
      response: picked.response,
      intent: picked.intent,
      language: body.language || "en",
      requires_handoff: picked.requires_handoff,
      audio_base64: "",
      session_id: body.session_id,
    });
  }),

  http.post("/api/aria/transcribe", async () => {
    return HttpResponse.json({ text: "book an appointment" });
  }),

  http.get("/api/aria/health", async () => {
    return HttpResponse.json({
      status: "ok",
      model: "gpt-5-nano-mini",
      chunks_loaded: 18,
      openai_enabled: false,
    });
  }),

  http.post("/api/aria/booking/search", async ({ request }) => {
    const body = (await request.json()) as { specialty?: string; city?: string };
    const cityLabel = body.city || "Kanpur";
    return HttpResponse.json({
      doctors: [
        {
          id: "11111111-1111-1111-1111-111111111111",
          full_name: "Dr. A. Sharma",
          specialty: body.specialty || "Cardiology",
          hospital: "Regency Tower 1",
          city: cityLabel,
          consultation_fee: 800,
          rating: 4.7,
          languages: ["en", "hi"],
        },
        {
          id: "22222222-2222-2222-2222-222222222222",
          full_name: "Dr. R. Verma",
          specialty: body.specialty || "Cardiology",
          hospital: "Regency Lucknow",
          city: cityLabel,
          consultation_fee: 900,
          rating: 4.6,
          languages: ["en", "hi"],
        },
      ],
    });
  }),

  http.get("/api/aria/booking/slots", async ({ request }) => {
    const url = new URL(request.url);
    const date = url.searchParams.get("date") ?? new Date().toISOString().slice(0, 10);
    const doctorId = url.searchParams.get("doctor_id") ?? "";
    return HttpResponse.json({
      doctor_id: doctorId,
      date,
      slots: [
        { id: "slot-1", date, start_time: "10:00", end_time: "10:15" },
        { id: "slot-2", date, start_time: "10:15", end_time: "10:30" },
        { id: "slot-3", date, start_time: "11:00", end_time: "11:15" },
        { id: "slot-4", date, start_time: "11:30", end_time: "11:45" },
      ],
    });
  }),

  http.post("/api/aria/booking/confirm", async ({ request }) => {
    const body = (await request.json()) as AriaBookingRequest;
    if (!body.consent_given) {
      return HttpResponse.json({
        success: false,
        message: CONSENT_PROMPT,
      });
    }
    return HttpResponse.json({
      success: true,
      appointment_id: "aaaa1111-aaaa-1111-aaaa-111111111111",
      booking_reference: "ARIA-MSW001",
      message: "✅ Appointment confirmed! Booking reference: ARIA-MSW001.",
    });
  }),
];
