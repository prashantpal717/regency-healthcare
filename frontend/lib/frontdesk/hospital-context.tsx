"use client";

/**
 * Front Desk hospital context (M19.10).
 *
 * The whole portal operates against one hospital at a time (single-hospital
 * MVP; multi-location routing deferred). This provider loads the hospital
 * list once, defaults to the first, and exposes the selected id + setter so
 * every page's queries can include `hospital_id`. Scoped to the (frontdesk)
 * shell — no global store pollution.
 */

import { createContext, useContext, useEffect, useState, type ReactNode } from "react";
import { useQuery } from "@tanstack/react-query";

import { hospitalsApi, type HospitalSummary } from "@/lib/api";

interface FrontDeskHospitalCtx {
  hospitalId: string | null;
  setHospitalId: (id: string) => void;
  hospitals: HospitalSummary[];
  isLoading: boolean;
}

const Ctx = createContext<FrontDeskHospitalCtx | null>(null);

export function FrontDeskHospitalProvider({ children }: { children: ReactNode }) {
  const { data: hospitals = [], isLoading } = useQuery({
    queryKey: ["hospitals"],
    queryFn: hospitalsApi.list,
    staleTime: 5 * 60_000,
  });
  const [hospitalId, setHospitalId] = useState<string | null>(null);

  // Default to the first hospital once the list arrives.
  useEffect(() => {
    if (!hospitalId && hospitals.length > 0) setHospitalId(hospitals[0].id);
  }, [hospitals, hospitalId]);

  return (
    <Ctx.Provider value={{ hospitalId, setHospitalId, hospitals, isLoading }}>
      {children}
    </Ctx.Provider>
  );
}

export function useFrontDeskHospital(): FrontDeskHospitalCtx {
  const ctx = useContext(Ctx);
  if (!ctx) throw new Error("useFrontDeskHospital must be used within FrontDeskHospitalProvider");
  return ctx;
}
