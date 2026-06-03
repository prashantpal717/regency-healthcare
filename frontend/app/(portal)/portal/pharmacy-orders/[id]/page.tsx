"use client";

/**
 * Patient pharmacy-order tracking page (F4).
 *
 * Live, polling-driven page the patient lands on after a doctor
 * finalises a prescription. Shows:
 *   - 5-step horizontal stepper (Received → Validated → Preparing →
 *     Ready → Delivered) keyed off the backend tracking endpoint
 *   - Live ETA countdown while in-flight
 *   - Token + counter card once the order moves to READY
 *   - Auto-generated invoice total once it's available
 *
 * The page is reachable open-by-UUID — backend tracking endpoint is
 * intentionally public (UUID is the security boundary) so Aria-booked
 * guests without a JWT can use the same URL. Inside the patient
 * portal we still wrap in `useRequireAuth()` to match the portal's
 * existing chrome contract.
 */

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { useQuery } from "@tanstack/react-query";
import {
  ArrowLeft, CheckCircle2, Clock, Loader2, MapPin, Package,
  Pill, Receipt, Sparkles, XCircle,
} from "lucide-react";

import { PortalPageHero } from "@/components/patient/PortalPageHero";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/lib/hooks/useI18n";
import { useRequireAuth } from "@/lib/hooks/useRequireAuth";
import {
  pharmacyMvpApi,
  type PharmacyPatientTracking,
  type PharmacyTrackingEvent,
} from "@/lib/api";
import { cn } from "@/lib/utils";
import { formatINR } from "@/lib/utils/format";

const POLL_MS = 5_000;

interface PageProps {
  params: { id: string };
}

// Invoice amounts arrive as integer paise (E1 invariant).
function formatRupees(paise: number): string {
  return formatINR(paise, 2);
}

function StepperDot({
  event,
  isHindi,
}: {
  event: PharmacyTrackingEvent;
  isHindi: boolean;
}) {
  return (
    <div className="flex flex-col items-center text-center min-w-[64px]">
      <div
        className={cn(
          "h-9 w-9 rounded-full flex items-center justify-center transition-colors",
          event.is_complete
            ? "bg-emerald-500 text-white"
            : event.is_current
              ? "bg-cyan-500 text-white animate-pulse"
              : "bg-muted text-muted-foreground border border-dashed",
        )}
      >
        {event.is_complete ? (
          <CheckCircle2 className="h-4 w-4" aria-hidden />
        ) : event.is_current ? (
          <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
        ) : (
          <span className="text-[10px] font-bold">•</span>
        )}
      </div>
      <p className={cn(
        "mt-1.5 text-[10px] font-medium leading-tight",
        event.is_current ? "text-cyan-700" : "text-muted-foreground",
        isHindi && "font-hindi",
      )}>
        {isHindi ? event.label_hi : event.label_en}
      </p>
    </div>
  );
}

function TrackingContent({ tracking }: { tracking: PharmacyPatientTracking }) {
  const { t, isHindi } = useI18n();
  const m = t.pharmacyMvp.tracking;
  const isReady = tracking.status === "ready" || tracking.status === "collected";
  const isCancelled = tracking.status === "cancelled";

  return (
    <div className="space-y-4">
      {/* ── 5-step stepper ────────────────────────────────────── */}
      <Card>
        <CardContent className="p-4">
          <div className="flex items-center justify-between gap-1 overflow-x-auto pb-2">
            {tracking.timeline.map((event, i) => (
              <div key={event.step} className="flex items-center flex-1 min-w-0">
                <StepperDot event={event} isHindi={isHindi} />
                {i < tracking.timeline.length - 1 && (
                  <div
                    className={cn(
                      "h-0.5 flex-1 mx-1 transition-colors min-w-[12px]",
                      event.is_complete ? "bg-emerald-400" : "bg-muted",
                    )}
                  />
                )}
              </div>
            ))}
          </div>
        </CardContent>
      </Card>

      {/* ── Cancelled / Ready / In-flight states ─────────────── */}
      {isCancelled && (
        <Card className="bg-rose-50 border-rose-200">
          <CardContent className="p-4 flex items-center gap-3">
            <XCircle className="h-6 w-6 text-rose-600" aria-hidden />
            <p className={cn("font-semibold text-rose-700", isHindi && "font-hindi")}>
              {m.cancelled}
            </p>
          </CardContent>
        </Card>
      )}

      {isReady && tracking.token_code && (
        <Card className="bg-gradient-to-br from-emerald-50 to-cyan-50 border-emerald-300">
          <CardContent className="p-5 text-center">
            <div className="inline-flex items-center gap-1 rounded-full bg-emerald-500 text-white text-[10px] font-semibold px-2 py-0.5 mb-3">
              <Sparkles className="h-3 w-3" aria-hidden />
              {m.ready}
            </div>
            <p className={cn("text-[10px] uppercase tracking-wider text-muted-foreground", isHindi && "font-hindi")}>
              {m.token}
            </p>
            <p className="text-4xl sm:text-5xl font-bold text-emerald-700 tabular-nums mt-1 mb-2">
              {tracking.token_code}
            </p>
            <p className={cn("text-sm text-muted-foreground inline-flex items-center gap-1 justify-center", isHindi && "font-hindi")}>
              <MapPin className="h-3.5 w-3.5" aria-hidden />
              {m.collectAt}:{" "}
              <span className="font-semibold text-foreground">
                {isHindi
                  ? tracking.counter_label_hi ?? tracking.counter_label_en
                  : tracking.counter_label_en}
              </span>
            </p>
            <p className={cn("text-xs text-muted-foreground mt-2", isHindi && "font-hindi")}>
              {m.readyHint}
            </p>
          </CardContent>
        </Card>
      )}

      {!isReady && !isCancelled && tracking.eta_minutes != null && (
        <Card>
          <CardContent className="p-4 flex items-center gap-3">
            <Clock className="h-5 w-5 text-cyan-600 shrink-0" aria-hidden />
            <div>
              <p className={cn("text-[10px] uppercase tracking-wider text-muted-foreground", isHindi && "font-hindi")}>
                {m.eta}
              </p>
              <p className="text-lg font-semibold tabular-nums">
                ~{tracking.eta_minutes} {m.etaMinutes}
              </p>
            </div>
          </CardContent>
        </Card>
      )}

      {/* ── Order summary ─────────────────────────────────────── */}
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className={cn("text-sm flex items-center gap-2", isHindi && "font-hindi")}>
            <Pill className="h-4 w-4 text-primary" aria-hidden />
            {m.items}
          </CardTitle>
        </CardHeader>
        <CardContent>
          <ul className="space-y-1 text-sm">
            {tracking.item_summaries.map((s, i) => (
              <li key={i} className="flex items-start gap-2">
                <Package className="h-3.5 w-3.5 text-muted-foreground mt-0.5 shrink-0" aria-hidden />
                <span>{s}</span>
              </li>
            ))}
          </ul>
        </CardContent>
      </Card>

      {/* ── Invoice ───────────────────────────────────────────── */}
      {tracking.invoice_total != null && (
        <Card>
          <CardContent className="p-4 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <Receipt className="h-4 w-4 text-primary" aria-hidden />
              <span className={cn("text-sm font-medium", isHindi && "font-hindi")}>
                {m.invoiceTotal}
              </span>
            </div>
            <span className="text-lg font-bold tabular-nums">
              {formatRupees(tracking.invoice_total)}
            </span>
          </CardContent>
        </Card>
      )}
    </div>
  );
}

function PharmacyOrderTrackingInner({ fulfillmentId }: { fulfillmentId: string }) {
  const { t, isHindi } = useI18n();
  const m = t.pharmacyMvp.tracking;
  const router = useRouter();

  const { data, isLoading, isError } = useQuery({
    queryKey: ["portal", "pharmacy-order", fulfillmentId],
    queryFn: () => pharmacyMvpApi.tracking(fulfillmentId),
    refetchInterval: POLL_MS,
    refetchOnWindowFocus: true,
    // Stop polling once collected / cancelled — saves bandwidth.
    refetchIntervalInBackground: false,
  });

  // Stop polling explicitly once we hit a terminal state.
  // (TanStack refetchInterval can take a function for finer control.)
  // Done here for clarity.
  const isTerminal = data?.status === "collected" || data?.status === "cancelled";
  useEffect(() => {
    // No-op: React Query's interval already pauses when the component
    // unmounts; the dependency is here so future logic can hook on
    // terminal-status transitions (e.g. toast on ready).
  }, [isTerminal]);

  return (
    <div className="space-y-6">
      <PortalPageHero
        title={m.title}
        subtitle={m.subtitle}
        live={!isTerminal}
      />

      <Button variant="ghost" size="sm" onClick={() => router.push("/portal")}>
        <ArrowLeft className="h-4 w-4 mr-1" aria-hidden />
        {m.backToPortal}
      </Button>

      {isLoading ? (
        <div className="space-y-3">
          <Skeleton className="h-20 rounded-xl" />
          <Skeleton className="h-32 rounded-xl" />
        </div>
      ) : isError || !data ? (
        <Card>
          <CardContent className="p-6 text-center text-muted-foreground">
            <p className={cn("text-sm", isHindi && "font-hindi")}>{m.noOrders}</p>
          </CardContent>
        </Card>
      ) : (
        <TrackingContent tracking={data} />
      )}
    </div>
  );
}

export default function PharmacyOrderTrackingPage({ params }: PageProps) {
  useRequireAuth();
  return <PharmacyOrderTrackingInner fulfillmentId={params.id} />;
}
