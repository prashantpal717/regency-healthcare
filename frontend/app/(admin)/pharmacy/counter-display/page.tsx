"use client";

/**
 * Pharmacy — Counter Display (F9 Token/Counter public TV screen)
 *
 * This page is intentionally public — no authentication required. It is
 * designed to run full-screen on a waiting-area TV or large monitor.
 *
 * Design:
 *   - Dark background with gradient (calm + readable from distance)
 *   - Each counter rendered as a large card showing:
 *       • Lane badge (P1 rose / P2 amber / P3 emerald)
 *       • Counter number + label
 *       • "NOW CALLING" token in extra-large bold text
 *       • Queue depth chip (N waiting)
 *       • Recently-served tokens (smaller, faded row)
 *   - Polls /pharmacy/counter-display every 3 seconds
 *   - New "now_calling" flashes the card for 800 ms
 *   - No header / sidebar — just the display grid + footer clock
 */

import { useEffect, useRef, useState } from "react";
import { useQuery } from "@tanstack/react-query";
import { pharmacyMvpDisplayApi, type PharmacyCounterDisplayCounter } from "@/lib/api";
import { useI18n } from "@/lib/hooks/useI18n";
import { cn } from "@/lib/utils";

const POLL_MS = 3_000;

// Lane colour palettes
const LANE_THEME: Record<string, { badge: string; ring: string; calling: string }> = {
  p1: {
    badge:   "bg-rose-600 text-white",
    ring:    "ring-rose-500/60",
    calling: "text-rose-300",
  },
  p2: {
    badge:   "bg-amber-500 text-black",
    ring:    "ring-amber-400/60",
    calling: "text-amber-300",
  },
  p3: {
    badge:   "bg-emerald-600 text-white",
    ring:    "ring-emerald-400/60",
    calling: "text-emerald-300",
  },
};

function laneTheme(lane: string) {
  return LANE_THEME[lane.toLowerCase()] ?? LANE_THEME["p3"];
}

/** Flashes (highlights) a card when its now_calling token changes. */
function CounterCard({ counter }: { counter: PharmacyCounterDisplayCounter }) {
  const { t, isHindi } = useI18n();
  const cd = t.pharmacyMvp.counterDisplay;
  const theme = laneTheme(counter.lane);

  const prevCallingRef = useRef<string | null | undefined>(undefined);
  const [flash, setFlash] = useState(false);

  useEffect(() => {
    if (
      prevCallingRef.current !== undefined &&
      counter.now_calling !== prevCallingRef.current &&
      counter.now_calling != null
    ) {
      setFlash(true);
      const t = window.setTimeout(() => setFlash(false), 800);
      return () => window.clearTimeout(t);
    }
    prevCallingRef.current = counter.now_calling;
  }, [counter.now_calling]);

  return (
    <div
      className={cn(
        "rounded-2xl border bg-white/5 backdrop-blur-sm p-6 sm:p-8 transition-all duration-300",
        "ring-2",
        theme.ring,
        flash && "bg-white/15 scale-[1.02]",
      )}
    >
      {/* Lane + counter header */}
      <div className="flex items-center justify-between mb-5">
        <span className={cn("text-xs font-bold px-2.5 py-1 rounded-md uppercase tracking-widest", theme.badge)}>
          {counter.lane.toUpperCase()}
        </span>
        <span className="text-white/60 text-sm font-medium">
          Counter {counter.counter_number}
        </span>
      </div>

      {/* Label */}
      <p className={cn(
        "text-white/80 text-sm font-medium mb-2 truncate",
        isHindi && "font-hindi",
      )}>
        {isHindi && counter.label_hi ? counter.label_hi : counter.label_en}
      </p>

      {/* NOW CALLING */}
      <div className="text-center my-4">
        <p className="text-[10px] uppercase tracking-[0.25em] text-white/40 mb-1">
          {cd.nowCalling}
        </p>
        {counter.now_calling ? (
          <p className={cn(
            "text-5xl sm:text-6xl lg:text-7xl font-black tabular-nums tracking-tight",
            theme.calling,
            flash && "motion-safe:animate-pulse",
          )}>
            {counter.now_calling}
          </p>
        ) : (
          <p className="text-3xl font-bold text-white/20">—</p>
        )}
      </div>

      {/* Queue depth */}
      {counter.waiting.length > 0 && (
        <p className="text-center text-xs text-white/50 mt-2">
          {counter.waiting.length} {cd.waiting}
        </p>
      )}

      {/* Recently served row */}
      {counter.recently_served.length > 0 && (
        <div className="mt-4 pt-3 border-t border-white/10">
          <p className="text-[10px] uppercase tracking-widest text-white/30 mb-2">
            {cd.recentlyServed}
          </p>
          <div className="flex flex-wrap gap-1.5">
            {counter.recently_served.map((tok) => (
              <span
                key={tok}
                className="text-xs font-mono text-white/40 bg-white/5 rounded px-2 py-0.5"
              >
                {tok}
              </span>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}

function LiveClock() {
  const [now, setNow] = useState(() => new Date());
  useEffect(() => {
    const id = window.setInterval(() => setNow(new Date()), 1000);
    return () => window.clearInterval(id);
  }, []);
  return (
    <span className="tabular-nums text-white/40 text-sm">
      {now.toLocaleTimeString("en-IN", { hour: "2-digit", minute: "2-digit", second: "2-digit" })}
    </span>
  );
}

export default function CounterDisplayPage() {
  const { t, isHindi } = useI18n();
  const cd = t.pharmacyMvp.counterDisplay;

  const { data, isLoading } = useQuery({
    queryKey: ["pharmacy-mvp", "counter-display"],
    queryFn: () => pharmacyMvpDisplayApi.counters(),
    refetchInterval: POLL_MS,
    refetchIntervalInBackground: true,
  });

  const counters = data?.counters ?? [];
  const activeCounters = counters.filter((c) => c.now_calling != null || c.waiting.length > 0);
  const displayCounters = activeCounters.length > 0 ? activeCounters : counters;

  return (
    <div className="min-h-screen bg-gradient-to-br from-slate-950 via-slate-900 to-slate-950 p-4 sm:p-8 flex flex-col">
      {/* Header */}
      <header className="flex items-center justify-between mb-8 sm:mb-10">
        <div>
          <p className="text-[10px] uppercase tracking-[0.3em] text-white/30 mb-1">
            REGENCY HEALTHCARE
          </p>
          <h1 className={cn(
            "text-2xl sm:text-3xl font-bold text-white",
            isHindi && "font-hindi",
          )}>
            {cd.title}
          </h1>
          <p className={cn(
            "text-sm text-white/50 mt-1",
            isHindi && "font-hindi",
          )}>
            {cd.subtitle}
          </p>
        </div>
        <LiveClock />
      </header>

      {/* Counter grid */}
      <main className="flex-1">
        {isLoading ? (
          <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
            {[1, 2, 3].map((i) => (
              <div key={i} className="rounded-2xl bg-white/5 h-56 animate-pulse" />
            ))}
          </div>
        ) : displayCounters.length === 0 ? (
          <div className="flex flex-col items-center justify-center h-64">
            <p className="text-white/30 text-xl">{cd.noActive}</p>
          </div>
        ) : (
          <div className={cn(
            "grid gap-4",
            displayCounters.length === 1
              ? "grid-cols-1 max-w-sm mx-auto"
              : displayCounters.length === 2
                ? "sm:grid-cols-2"
                : displayCounters.length <= 4
                  ? "sm:grid-cols-2 lg:grid-cols-2"
                  : "sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4",
          )}>
            {displayCounters.map((c: PharmacyCounterDisplayCounter) => (
              <CounterCard key={c.counter_id} counter={c} />
            ))}
          </div>
        )}
      </main>

      {/* Footer */}
      <footer className="mt-8 text-center text-[10px] text-white/20 tracking-widest uppercase">
        Regency Healthcare · Pharmacy System · Polling every 3s
      </footer>
    </div>
  );
}
