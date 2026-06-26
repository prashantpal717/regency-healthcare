/**
 * React Query hooks for the Aria-Voice Command Centre.
 *
 * Read-only data for the dashboard surfaces (overview, history, drill-down,
 * agent health). Live call updates do NOT use these — they stream over SSE
 * (see `LiveCallMonitor`). Poll intervals follow the `(admin)` convention
 * (ops dashboards ≈ 15–30s).
 *
 * Cache keys are namespaced under `["voice", ...]`. No caregiver context here —
 * these are staff/ops surfaces, not patient-scoped.
 *
 * @module
 */

"use client";

import { useQuery } from "@tanstack/react-query";

import { voiceApi, type VoiceCallFilters } from "@/lib/api";

/** Analytics overview (KPIs + chart series). Refetches every 20s. */
export function useVoiceOverview(windowDays: number) {
  return useQuery({
    queryKey: ["voice", "overview", windowDays],
    queryFn: () => voiceApi.overview(windowDays),
    refetchInterval: 20_000,
  });
}

/** Filtered, paginated call history. Keeps prior page visible while refetching. */
export function useVoiceCalls(filters: VoiceCallFilters) {
  return useQuery({
    queryKey: ["voice", "calls", filters],
    queryFn: () => voiceApi.calls(filters),
    refetchInterval: 20_000,
    placeholderData: (prev) => prev,
  });
}

/** Per-call drill-down. Disabled until an id is selected. */
export function useVoiceCall(id: string | null) {
  return useQuery({
    queryKey: ["voice", "call", id],
    queryFn: () => voiceApi.call(id as string),
    enabled: !!id,
  });
}

/** Snapshot of active calls — the Live Monitor's initial paint before SSE. */
export function useVoiceLiveSnapshot() {
  return useQuery({
    queryKey: ["voice", "live"],
    queryFn: voiceApi.liveSnapshot,
    refetchInterval: 15_000,
  });
}

/** Latest agent-health snapshot + alerts. Refetches every 15s. */
export function useVoiceHealth() {
  return useQuery({
    queryKey: ["voice", "health"],
    queryFn: voiceApi.health,
    refetchInterval: 15_000,
  });
}
