/**
 * React Query hooks for the WhatsApp Command Centre (Aria-on-WhatsApp Phase 7).
 *
 * Read-only. Cache keys are namespaced under `["whatsapp", ...]`. No caregiver
 * context — these are staff/ops surfaces, not patient-scoped, so the
 * `acting ?? "self"` key rule does not apply here (see
 * `.claude/rules/caregiver-context.md`).
 *
 * Polling, not SSE
 * ----------------
 * The voice Command Centre streams over SSE because a phone call is a
 * continuous event source. WhatsApp is bursty — messages arrive seconds or
 * minutes apart — so a 15s poll is perceptually identical to a push feed at a
 * fraction of the complexity, and it matches the 15–30s convention the other
 * ops dashboards already use. `/api/voice/live/stream` remains the template if
 * true push is ever wanted here.
 *
 * @module
 */

"use client";

import { useQuery } from "@tanstack/react-query";

import { whatsappAnalyticsApi, type WaConversationFilters } from "@/lib/api";

/** KPIs + chart series for the Overview tab. */
export function useWhatsAppOverview(windowDays: number) {
  return useQuery({
    queryKey: ["whatsapp", "overview", windowDays],
    queryFn: () => whatsappAnalyticsApi.overview(windowDays),
    refetchInterval: 20_000,
  });
}

/** Filtered, paginated conversation list. Keeps the prior page during refetch. */
export function useWhatsAppConversations(filters: WaConversationFilters) {
  return useQuery({
    queryKey: ["whatsapp", "conversations", filters],
    queryFn: () => whatsappAnalyticsApi.conversations(filters),
    refetchInterval: 15_000,
    placeholderData: (prev) => prev,
  });
}

/**
 * Per-conversation drill-down. Disabled until a row is selected.
 *
 * Deliberately NOT polled: every fetch writes a server-side audit row naming
 * the reader, so a background refetch would fabricate access events for a
 * dialog nobody is looking at any more.
 */
export function useWhatsAppConversation(id: string | null) {
  return useQuery({
    queryKey: ["whatsapp", "conversation", id],
    queryFn: () => whatsappAnalyticsApi.conversation(id as string),
    enabled: !!id,
    refetchOnWindowFocus: false,
  });
}

/** Daily sentiment mix, heatmap, and the flagged-negative queue. */
export function useWhatsAppSentimentTrends(windowDays: number) {
  return useQuery({
    queryKey: ["whatsapp", "sentiment", windowDays],
    queryFn: () => whatsappAnalyticsApi.sentimentTrends(windowDays),
    refetchInterval: 30_000,
  });
}

/** Top intents/topics plus the unanswered-question queue. */
export function useWhatsAppIntents(windowDays: number) {
  return useQuery({
    queryKey: ["whatsapp", "intents", windowDays],
    queryFn: () => whatsappAnalyticsApi.intents(windowDays),
    refetchInterval: 60_000,
  });
}

/** Booking funnel with per-step conversion and drop-off. */
export function useWhatsAppFunnels(windowDays: number) {
  return useQuery({
    queryKey: ["whatsapp", "funnels", windowDays],
    queryFn: () => whatsappAnalyticsApi.funnels(windowDays),
    refetchInterval: 60_000,
  });
}

/** Latency percentiles, spend, template delivery quality, derived alerts. */
export function useWhatsAppHealth(windowDays: number) {
  return useQuery({
    queryKey: ["whatsapp", "health", windowDays],
    queryFn: () => whatsappAnalyticsApi.health(windowDays),
    refetchInterval: 20_000,
  });
}
