/**
 * Clinical canvas — main two-column workspace for a single patient.
 *
 * Renders the full clinical context for the patient at `/doctor/patients/[id]`:
 *
 *   ┌──────────────────────────────────────────────────────────┐
 *   │ PatientBanner — name, MRN, allergies, identifiers        │
 *   ├──────────────────────────────────────────────────────┬───┤
 *   │ CanvasTabs                                            │ A │
 *   │   Summary / Notes / Prescriptions / Vitals / Meds /   │ I │
 *   │   History                                              │   │
 *   │                                                        │ S │
 *   │                                                        │ i │
 *   │                                                        │ d │
 *   │                                                        │ e │
 *   │                                                        │ b │
 *   │                                                        │ a │
 *   │                                                        │ r │
 *   └──────────────────────────────────────────────────────┴───┘
 *
 * The AI Co-Pilot sidebar is `position: sticky` on lg+ screens so it stays
 * visible while the doctor scrolls through tabs. On smaller screens the
 * grid collapses to one column and the sidebar stacks below the tabs.
 *
 * Today's queue is fetched alongside the patient record so the patient's
 * scheduled chief complaint can be injected into the AI brief prompt for
 * better context.
 */

"use client";

import { useQuery } from "@tanstack/react-query";

import { doctorApi } from "@/lib/api";
import { Skeleton } from "@/components/ui/skeleton";
import { AICopilotSidebar } from "@/components/doctor/ai/AICopilotSidebar";
import { PatientBanner } from "./PatientBanner";
import { CanvasTabs } from "./CanvasTabs";

interface ClinicalCanvasProps {
  patientId: string;
}

export function ClinicalCanvas({ patientId }: ClinicalCanvasProps) {
  const { data: patient, isLoading: patientLoading } = useQuery({
    queryKey: ["doctor", "patient", patientId],
    queryFn: () => doctorApi.patient(patientId),
    staleTime: 30_000,
  });

  // Pull today's queue so we can pass the patient's chief complaint into the
  // brief generator as context.
  const { data: queue } = useQuery({
    queryKey: ["doctor", "queue"],
    queryFn: doctorApi.queue,
    staleTime: 30_000,
  });
  const chiefComplaint = queue?.appointments.find(
    (a) => a.patient_id === patientId
  )?.chief_complaint;

  if (patientLoading || !patient) {
    return (
      <div className="space-y-4">
        <Skeleton className="h-32 rounded-xl" />
        <Skeleton className="h-10 w-72 rounded-full" />
        <div className="grid gap-4 lg:grid-cols-[1fr_360px]">
          <Skeleton className="h-72 rounded-xl" />
          <Skeleton className="h-72 rounded-xl hidden lg:block" />
        </div>
      </div>
    );
  }

  return (
    <div className="space-y-5">
      <PatientBanner patient={patient} />
      <div className="grid gap-4 lg:gap-6 lg:grid-cols-[1fr_360px]">
        <CanvasTabs patient={patient} />
        <div className="lg:sticky lg:top-16 self-start">
          <AICopilotSidebar
            patientId={patientId}
            chiefComplaint={chiefComplaint}
          />
        </div>
      </div>
    </div>
  );
}
