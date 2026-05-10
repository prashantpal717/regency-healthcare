"use client";

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Search, Users } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { doctorApi } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

/**
 * Phase 2 stub — Phase 5 will replace this with a Meilisearch-backed search.
 * For now it lists every patient currently in the doctor's queue as a quick
 * jumping-off point into the Clinical Canvas.
 */
export default function PatientsIndexPage() {
  const { t, isHindi } = useI18n();

  const { data, isLoading } = useQuery({
    queryKey: ["doctor", "queue"],
    queryFn: doctorApi.queue,
    staleTime: 60_000,
  });

  const patients = (data?.appointments ?? []).map((a) => ({
    id: a.patient_id,
    name: a.patient_name,
    age: a.patient_age,
    gender: a.patient_gender,
    chief_complaint: a.chief_complaint,
  }));

  return (
    <div className="space-y-6 max-w-5xl">
      <header>
        <p className="text-[11px] sm:text-xs font-bold tracking-[0.2em] text-emerald-600 mb-3">
          {t.doctor.eyebrow}
        </p>
        <h1 className={cn(
          "text-2xl sm:text-3xl lg:text-4xl font-bold tracking-tight",
          isHindi && "font-hindi"
        )}>
          {t.doctor.nav.patients}
        </h1>
        <p className="text-sm text-muted-foreground mt-3 max-w-2xl">
          Patients from your current queue — jump straight into the clinical canvas. Full search arrives in Phase 5.
        </p>
      </header>

      {/* Search stub */}
      <div className="relative max-w-md">
        <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" aria-hidden />
        <input
          type="search"
          disabled
          placeholder="Search by name, MRN, or phone (coming in Phase 5)"
          className="w-full h-10 pl-9 pr-3 rounded-md border bg-muted/40 text-sm text-muted-foreground"
        />
      </div>

      {isLoading ? (
        <div className="grid gap-3 sm:grid-cols-2">
          {Array.from({ length: 4 }).map((_, i) => (
            <Skeleton key={i} className="h-20 rounded-xl" />
          ))}
        </div>
      ) : patients.length === 0 ? (
        <div className="flex flex-col items-center justify-center gap-2 py-12 text-muted-foreground">
          <Users className="h-10 w-10 opacity-30" aria-hidden />
          <p className="text-sm">No patients in your queue today.</p>
        </div>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2">
          {patients.map((p) => (
            <Link key={p.id} href={`/doctor/patients/${p.id}`}>
              <Card className="hover:shadow-md hover:-translate-y-0.5 transition-all">
                <CardContent className="p-4 flex items-center gap-3">
                  <div className="h-10 w-10 rounded-xl bg-emerald-500/10 flex items-center justify-center shrink-0">
                    <Users className="h-4 w-4 text-emerald-700" aria-hidden />
                  </div>
                  <div className="flex-1 min-w-0">
                    <p className="font-semibold text-sm">{p.name}</p>
                    <p className="text-[11px] text-muted-foreground">
                      {p.age > 0 ? `${p.age}y` : "—"} · {p.gender} · {p.chief_complaint}
                    </p>
                  </div>
                  <ArrowRight className="h-4 w-4 text-muted-foreground" aria-hidden />
                </CardContent>
              </Card>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
