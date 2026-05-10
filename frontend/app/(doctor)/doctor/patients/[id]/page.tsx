"use client";

import { useParams } from "next/navigation";
import { ClinicalCanvas } from "@/components/doctor/canvas/ClinicalCanvas";

export default function PatientCanvasPage() {
  const params = useParams<{ id: string }>();
  const id = params?.id;
  if (!id) return null;

  return (
    <div className="max-w-7xl">
      <ClinicalCanvas patientId={id} />
    </div>
  );
}
