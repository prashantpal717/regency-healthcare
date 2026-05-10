"use client";

import { useI18n } from "@/lib/hooks/useI18n";
import { IPDPatientList } from "@/components/doctor/ipd/IPDPatientList";
import { cn } from "@/lib/utils";

export default function IPDListPage() {
  const { t, isHindi } = useI18n();
  return (
    <div className="space-y-6 sm:space-y-8 max-w-7xl">
      <header>
        <p className="text-[11px] sm:text-xs font-bold tracking-[0.2em] text-emerald-600 mb-3">
          {t.doctor.eyebrow}
        </p>
        <h1
          className={cn(
            "text-2xl sm:text-3xl lg:text-4xl font-bold tracking-tight",
            isHindi && "font-hindi"
          )}
        >
          {t.doctor.ipd.title}
        </h1>
        <p
          className={cn(
            "text-sm sm:text-base text-muted-foreground mt-3 max-w-2xl",
            isHindi && "font-hindi"
          )}
        >
          {t.doctor.ipd.subtitle}
        </p>
      </header>

      <IPDPatientList />
    </div>
  );
}
