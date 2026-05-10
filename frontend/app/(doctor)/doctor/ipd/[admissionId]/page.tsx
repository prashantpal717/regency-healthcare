"use client";

import { useParams } from "next/navigation";

import { IPDCanvas } from "@/components/doctor/ipd/IPDCanvas";

export default function IPDAdmissionPage() {
  const params = useParams<{ admissionId: string }>();
  const id = params?.admissionId;
  if (!id) return null;

  return (
    <div className="max-w-7xl">
      <IPDCanvas admissionId={id} />
    </div>
  );
}
