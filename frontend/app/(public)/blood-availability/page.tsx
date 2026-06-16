"use client";

/**
 * Public blood-availability widget (Phase 3b).
 *
 * Unauthenticated live view of blood-stock availability per group at Regency
 * blood banks, plus a "become a donor" CTA + emergency contact. No PII — reads
 * `GET /api/blood-bank/public/availability`. Polls every 30 s.
 */

import { useQuery } from "@tanstack/react-query";
import { Droplet, Phone, HeartHandshake } from "lucide-react";

import { Card, CardContent } from "@/components/ui/card";
import { useI18n } from "@/lib/hooks/useI18n";
import { bloodBankApi } from "@/lib/api";

const STATUS_STYLES: Record<string, string> = {
  available: "border-emerald-500/30 bg-emerald-500/5 text-emerald-700",
  low: "border-amber-500/30 bg-amber-500/5 text-amber-700",
  out: "border-rose-500/30 bg-rose-500/5 text-rose-700",
};

export default function BloodAvailabilityPage() {
  const { t } = useI18n();
  const m = t.bloodBank.public;

  const availability = useQuery({
    queryKey: ["public", "blood-availability"],
    queryFn: () => bloodBankApi.publicAvailability(),
    refetchInterval: 30000,
  });

  const statusLabel = (s: string) => (s === "out" ? m.out : s === "low" ? m.low : m.ok);

  return (
    <main className="mx-auto max-w-5xl px-4 py-10 sm:px-6 sm:py-14">
      <header className="text-center">
        <div className="mx-auto mb-3 flex h-12 w-12 items-center justify-center rounded-full bg-red-500/10">
          <Droplet className="h-6 w-6 text-red-600" aria-hidden />
        </div>
        <h1 className="text-3xl font-bold text-foreground">{m.title}</h1>
        <p className="mt-2 text-sm text-muted-foreground">{m.subtitle}</p>
      </header>

      <section className="mt-8 grid grid-cols-2 gap-3 sm:grid-cols-4">
        {(availability.data ?? []).map((cell) => (
          <div
            key={cell.blood_group}
            className={`rounded-xl border p-4 text-center ${STATUS_STYLES[cell.status] ?? ""}`}
          >
            <p className="text-2xl font-bold">{cell.blood_group}</p>
            <p className="mt-1 text-3xl font-extrabold tabular-nums text-foreground">{cell.available}</p>
            <p className="text-[11px] uppercase tracking-wide">{statusLabel(cell.status)}</p>
          </div>
        ))}
      </section>
      <p className="mt-3 text-center text-[11px] text-muted-foreground">● {m.updated}</p>

      <div className="mt-10 grid gap-4 sm:grid-cols-2">
        <Card className="border-red-500/20">
          <CardContent className="flex items-start gap-3 py-5">
            <HeartHandshake className="h-6 w-6 shrink-0 text-red-600" aria-hidden />
            <div>
              <p className="font-semibold text-foreground">{m.donateTitle}</p>
              <p className="mt-1 text-sm text-muted-foreground">{m.donateBody}</p>
            </div>
          </CardContent>
        </Card>
        <Card>
          <CardContent className="flex items-center gap-3 py-5">
            <Phone className="h-6 w-6 shrink-0 text-red-600" aria-hidden />
            <div>
              <p className="text-sm text-muted-foreground">{m.emergency}</p>
              <a href="tel:9228052805" className="text-lg font-bold text-foreground hover:underline">
                9228 052 805
              </a>
            </div>
          </CardContent>
        </Card>
      </div>
    </main>
  );
}
