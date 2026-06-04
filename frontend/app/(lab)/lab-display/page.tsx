"use client";

/**
 * Public lab status board (L2-D) — an unattended waiting-area TV.
 *
 * Lives outside the `(lab)/lab` shell, so it has no AdminGuard and no
 * chrome — a clean full-screen board. Polls every 3 s (TV-display
 * convention). Shows only accession numbers + panel names, never patient
 * names, so it is safe in a public space.
 */

import { useQuery } from "@tanstack/react-query";
import { FlaskConical, CheckCircle2 } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { labApi } from "@/lib/api";

export default function LabDisplayBoardPage() {
  const { t } = useI18n();
  const d = t.lab.display;

  const board = useQuery({
    queryKey: ["lab", "display"],
    queryFn: () => labApi.display(),
    refetchInterval: 3000,
  });

  const data = board.data;

  return (
    <div className="min-h-screen bg-slate-950 text-white p-6 sm:p-10">
      <header className="flex items-center gap-3 border-b border-white/10 pb-5">
        <FlaskConical className="h-8 w-8 text-teal-400" aria-hidden />
        <h1 className="text-2xl sm:text-3xl font-bold tracking-tight">{d.title}</h1>
      </header>

      {/* Live counts */}
      <div className="grid grid-cols-3 gap-4 mt-8">
        {([
          [d.inLab, data?.in_lab ?? 0, "text-sky-300"],
          [d.awaitingSignout, data?.awaiting_signout ?? 0, "text-amber-300"],
          [d.releasedToday, data?.released_today ?? 0, "text-teal-300"],
        ] as const).map(([label, value, color], i) => (
          <div key={i} className="rounded-2xl bg-white/5 p-6 text-center">
            <p className={`text-5xl sm:text-6xl font-extrabold tabular-nums ${color}`}>{value}</p>
            <p className="text-sm sm:text-base text-white/60 mt-2">{label}</p>
          </div>
        ))}
      </div>

      {/* Ready reports */}
      <section className="mt-10">
        <h2 className="flex items-center gap-2 text-lg font-semibold text-teal-300">
          <CheckCircle2 className="h-5 w-5" aria-hidden />
          {d.ready}
        </h2>
        {!data || data.ready.length === 0 ? (
          <p className="text-white/40 mt-4 text-lg">{d.none}</p>
        ) : (
          <div className="grid grid-cols-2 lg:grid-cols-3 gap-3 mt-4">
            {data.ready.map((r) => (
              <div
                key={r.accession_number}
                className="rounded-xl bg-teal-500/10 border border-teal-400/20 px-5 py-4"
              >
                <p className="text-2xl font-bold font-mono text-teal-200">{r.accession_number}</p>
                <p className="text-sm text-white/60 mt-1 truncate">{r.panel_name}</p>
              </div>
            ))}
          </div>
        )}
      </section>
    </div>
  );
}
