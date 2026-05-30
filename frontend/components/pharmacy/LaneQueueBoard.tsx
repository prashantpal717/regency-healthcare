"use client";

/**
 * LaneQueueBoard — the 3-lane live pharmacy queue (F1 of the pharmacy MVP).
 *
 * Renders three vertical columns (P1 / P2 / P3), each containing a stack
 * of OrderCards sorted by priority_score DESC. Polls
 * /api/pharmacy/queue/lanes every 5 s via React Query.
 *
 * Live behaviour
 * --------------
 * - Each card carries an elapsed-time chip that ticks every second from
 *   a local `Date.now()` baseline derived from `queued_at` — so the
 *   counter moves smoothly between server polls.
 * - The red `EMERGENCY` banner appears across the top whenever the
 *   server reports `has_emergency = true`; cannot be dismissed.
 * - Clicking "Pick Order" calls POST /pharmacy/orders/{id}/pick and
 *   routes to /pharmacy/dispense/{id}. The mutation invalidates the
 *   queue query so the picked card disappears on the next poll.
 *
 * Design rationale
 * ----------------
 * Standalone component so the existing pharmacy page can keep its
 * inventory + refill sections beneath without merging them with the
 * dense lane layout. The parent page just renders <LaneQueueBoard />.
 */

import { useEffect, useMemo, useRef, useState } from "react";
import { useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { AlertTriangle, Clock, Loader2, Pill, User, Zap } from "lucide-react";

import {
  pharmacyMvpApi,
  type PharmacyLaneBucket,
  type PharmacyLaneCode,
  type PharmacyOrderCard,
} from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { EmergencyOrderModal } from "@/components/pharmacy/EmergencyOrderModal";
import { useI18n } from "@/lib/hooks/useI18n";
import { cn } from "@/lib/utils";

const POLL_MS = 5_000;

// Tailwind colour token per lane. Hard-coded (not derived from the
// `color_hex` returned by the API) so JIT can pre-emit the classes —
// dynamic Tailwind classnames don't survive the build.
const LANE_THEME: Record<PharmacyLaneCode, {
  header: string;
  ring: string;
  badge: string;
  iconBg: string;
}> = {
  p1: {
    header: "bg-gradient-to-br from-rose-500 to-red-600 text-white",
    ring: "ring-rose-300/60",
    badge: "bg-rose-50 text-rose-700 border-rose-200",
    iconBg: "bg-rose-100 text-rose-700",
  },
  p2: {
    header: "bg-gradient-to-br from-orange-500 to-amber-600 text-white",
    ring: "ring-orange-300/60",
    badge: "bg-orange-50 text-orange-700 border-orange-200",
    iconBg: "bg-orange-100 text-orange-700",
  },
  p3: {
    header: "bg-gradient-to-br from-emerald-500 to-green-600 text-white",
    ring: "ring-emerald-300/60",
    badge: "bg-emerald-50 text-emerald-700 border-emerald-200",
    iconBg: "bg-emerald-100 text-emerald-700",
  },
};

/**
 * Play a short two-tone beep through WebAudio when a new emergency
 * order lands in the queue (spec F5). No bundled audio asset, no
 * autoplay-policy headache — uses an AudioContext fresh-created each
 * call. Browsers gate AudioContext to user-gesture pages; the pharmacy
 * dashboard always loads after a login click so this works in practice.
 * Failures swallow silently — text + visual banner already shouts.
 */
function playEmergencyBeep(): void {
  if (typeof window === "undefined") return;
  // Respect reduced-motion as a proxy for "user dislikes attention-grab".
  if (window.matchMedia?.("(prefers-reduced-motion: reduce)")?.matches) return;
  try {
    const AC = (window as unknown as { AudioContext?: typeof AudioContext })
      .AudioContext
      ?? (window as unknown as { webkitAudioContext?: typeof AudioContext })
        .webkitAudioContext;
    if (!AC) return;
    const ctx = new AC();
    const now = ctx.currentTime;
    const tones: Array<[number, number]> = [[880, now], [660, now + 0.18]];
    for (const [freq, when] of tones) {
      const osc = ctx.createOscillator();
      const gain = ctx.createGain();
      osc.type = "sine";
      osc.frequency.setValueAtTime(freq, when);
      gain.gain.setValueAtTime(0.0001, when);
      gain.gain.exponentialRampToValueAtTime(0.18, when + 0.02);
      gain.gain.exponentialRampToValueAtTime(0.0001, when + 0.16);
      osc.connect(gain).connect(ctx.destination);
      osc.start(when);
      osc.stop(when + 0.18);
    }
    // Release the context after the sound has finished to free resources.
    window.setTimeout(() => ctx.close().catch(() => {}), 800);
  } catch {
    /* silent fail — banner already conveys the alert */
  }
}

function formatElapsed(seconds: number): string {
  if (seconds < 60) return `${seconds}s`;
  const m = Math.floor(seconds / 60);
  if (m < 60) return `${m}m ${seconds % 60}s`;
  const h = Math.floor(m / 60);
  return `${h}h ${m % 60}m`;
}

/** Ticking elapsed-seconds counter that increments every second locally
 *  between server polls. Reseeded whenever `seedSeconds` changes (i.e.
 *  after a fresh poll). */
function useTickingElapsed(seedSeconds: number): number {
  const [value, setValue] = useState(seedSeconds);
  useEffect(() => {
    setValue(seedSeconds);
    const handle = window.setInterval(() => setValue((v) => v + 1), 1000);
    return () => window.clearInterval(handle);
  }, [seedSeconds]);
  return value;
}

function OrderCardItem({
  card,
  onPick,
  pickingId,
}: {
  card: PharmacyOrderCard;
  onPick: (fid: string) => void;
  pickingId: string | null;
}) {
  const { t } = useI18n();
  const m = t.pharmacyMvp;
  const elapsed = useTickingElapsed(card.elapsed_seconds);
  const theme = LANE_THEME[card.lane];
  const isPicking = pickingId === card.fulfillment_id;
  const isBreached = elapsed > card.sla_target_seconds;
  // SLA progress 0..1 — saturates at 1 (then we show the breached state).
  const slaPct = Math.min(1, elapsed / Math.max(1, card.sla_target_seconds));
  const flagBadges = card.patient_flags.slice(0, 3);
  const itemNoun = card.item_count === 1 ? m.item : m.items;

  return (
    <div
      className={cn(
        "rounded-xl border bg-card p-3 shadow-sm transition hover:shadow-md",
        "ring-1",
        theme.ring,
        card.is_emergency && "ring-2 ring-rose-500 animate-pulse",
        isBreached && !card.is_emergency && "ring-2 ring-rose-400",
      )}
    >
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-1.5 mb-0.5">
            <User className="h-3 w-3 text-muted-foreground shrink-0" aria-hidden />
            <p className="text-sm font-semibold truncate">{card.patient_name}</p>
          </div>
          <p className="text-[11px] text-muted-foreground truncate">
            {card.doctor_name ?? "—"} {card.hospital_name ? `· ${card.hospital_name}` : ""}
          </p>
        </div>
        {card.is_emergency && (
          <Badge variant="destructive" className="shrink-0 text-[9px] gap-0.5">
            <Zap className="h-2.5 w-2.5" aria-hidden /> SOS
          </Badge>
        )}
      </div>

      <div className="mt-2 flex items-center justify-between gap-2 text-[11px]">
        <span className="inline-flex items-center gap-1 text-muted-foreground">
          <Pill className="h-3 w-3" aria-hidden />
          {card.item_count} {itemNoun}
        </span>
        <span
          className={cn(
            "inline-flex items-center gap-1 tabular-nums font-medium",
            isBreached ? "text-rose-600" : "text-muted-foreground",
          )}
        >
          <Clock className="h-3 w-3" aria-hidden />
          {formatElapsed(elapsed)} {m.elapsed}
        </span>
      </div>

      {(flagBadges.length > 0 || card.validation_status !== "passed") && (
        <div className="mt-2 flex flex-wrap gap-1 items-center">
          {/* Validation status chip — drives the demo's "we caught the
              interaction" moment without needing to open the order. */}
          {card.validation_status !== "passed" && card.validation_status !== "pending" && (
            <span
              className={cn(
                "px-1.5 py-0.5 rounded-full text-[9px] font-semibold uppercase tracking-wider border",
                card.validation_status === "warned"
                  ? "bg-amber-50 text-amber-700 border-amber-200"
                  : card.validation_status === "flagged"
                    ? "bg-rose-50 text-rose-700 border-rose-200"
                    : "bg-rose-100 text-rose-800 border-rose-300",
              )}
            >
              {card.validation_status}
            </span>
          )}
          {flagBadges.map((flag) => (
            <span
              key={flag}
              className={cn("px-1.5 py-0.5 rounded-full text-[9px] font-medium", theme.badge)}
            >
              {flag.replace(/_/g, " ")}
            </span>
          ))}
        </div>
      )}

      {card.flagged_reason && (
        <div className="mt-2 flex items-start gap-1.5 rounded-md bg-amber-50 border border-amber-200 px-2 py-1.5 text-[10px] text-amber-800">
          <AlertTriangle className="h-3 w-3 shrink-0 mt-0.5" aria-hidden />
          <span className="line-clamp-2">{card.flagged_reason}</span>
        </div>
      )}

      {/* SLA progress bar */}
      <div className="mt-2 h-1 w-full rounded-full bg-muted overflow-hidden">
        <div
          className={cn(
            "h-full transition-all",
            isBreached ? "bg-rose-500" : slaPct > 0.7 ? "bg-amber-500" : "bg-emerald-500",
          )}
          style={{ width: `${slaPct * 100}%` }}
        />
      </div>
      {isBreached && (
        <p className="mt-1 text-[10px] text-rose-600 font-medium">{m.slaBreached}</p>
      )}

      <Button
        size="sm"
        onClick={() => onPick(card.fulfillment_id)}
        disabled={isPicking}
        className="mt-2 w-full h-7 text-[11px] font-semibold"
      >
        {isPicking ? (
          <Loader2 className="h-3 w-3 mr-1 animate-spin" aria-hidden />
        ) : null}
        {m.pickOrder}
      </Button>
    </div>
  );
}

function LaneColumn({
  bucket,
  onPick,
  pickingId,
  isHindi,
}: {
  bucket: PharmacyLaneBucket;
  onPick: (fid: string) => void;
  pickingId: string | null;
  isHindi: boolean;
}) {
  const { t } = useI18n();
  const m = t.pharmacyMvp;
  const theme = LANE_THEME[bucket.lane];

  return (
    <Card className="flex flex-col min-h-[420px]">
      <CardHeader
        className={cn(
          "rounded-t-lg pb-3 pt-3 px-4",
          theme.header,
        )}
      >
        <CardTitle className={cn("text-sm flex items-center justify-between", isHindi && "font-hindi")}>
          <span>{isHindi ? bucket.label_hi : bucket.label_en}</span>
          <Badge variant="secondary" className="bg-white/20 text-white border-white/30 text-[10px]">
            {bucket.orders.length}
          </Badge>
        </CardTitle>
        <p className="text-[10px] text-white/85 mt-0.5">
          {bucket.lane === "p1" && m.lanes.p1Help}
          {bucket.lane === "p2" && m.lanes.p2Help}
          {bucket.lane === "p3" && m.lanes.p3Help}
        </p>
      </CardHeader>
      <CardContent className="flex-1 space-y-2 p-3 overflow-y-auto max-h-[60vh]">
        {bucket.orders.length === 0 ? (
          <p className="text-xs text-muted-foreground text-center py-8">
            {m.noOrders}
          </p>
        ) : (
          bucket.orders.map((card) => (
            <OrderCardItem
              key={card.fulfillment_id}
              card={card}
              onPick={onPick}
              pickingId={pickingId}
            />
          ))
        )}
      </CardContent>
    </Card>
  );
}

export function LaneQueueBoard() {
  const { t, isHindi } = useI18n();
  const m = t.pharmacyMvp;
  const router = useRouter();
  const queryClient = useQueryClient();
  const [pickingId, setPickingId] = useState<string | null>(null);

  const { data, isLoading, isError } = useQuery({
    queryKey: ["pharmacy-mvp", "queue", "lanes"],
    queryFn: () => pharmacyMvpApi.laneQueue(),
    refetchInterval: POLL_MS,
    refetchOnWindowFocus: true,
  });

  const pickMutation = useMutation({
    mutationFn: (fid: string) => pharmacyMvpApi.pickOrder(fid),
    onMutate: (fid: string) => setPickingId(fid),
    onSuccess: (_data, fid: string) => {
      queryClient.invalidateQueries({ queryKey: ["pharmacy-mvp", "queue", "lanes"] });
      router.push(`/pharmacy/dispense/${fid}`);
    },
    onSettled: () => setPickingId(null),
  });

  const handlePick = (fid: string) => pickMutation.mutate(fid);
  const [emergencyModalOpen, setEmergencyModalOpen] = useState(false);

  const hasEmergency = data?.has_emergency ?? false;

  // Audio alert — beep once when a NEW emergency order id appears (or
  // when has_emergency flips false→true). Stores the previously-seen
  // emergency ids in a ref so we don't beep on every poll while the
  // same order sits in the queue. Uses WebAudio + a short sine sweep
  // so we don't ship an audio asset.
  const seenEmergencyIds = useRef<Set<string>>(new Set());
  useEffect(() => {
    if (!data) return;
    const current = new Set(
      data.p1.orders.filter((o) => o.is_emergency).map((o) => o.fulfillment_id),
    );
    let isNew = false;
    for (const id of current) {
      if (!seenEmergencyIds.current.has(id)) {
        isNew = true;
        break;
      }
    }
    if (isNew) {
      playEmergencyBeep();
    }
    seenEmergencyIds.current = current;
  }, [data]);

  // Skeleton lanes preserve layout while loading.
  const skeletonBucket = useMemo<PharmacyLaneBucket>(() => ({
    lane: "p3",
    label_en: "—",
    label_hi: "—",
    sla_target_seconds: 2700,
    color_hex: "#cccccc",
    orders: [],
  }), []);

  return (
    <section className="space-y-3">
      {/* ── Emergency banner ──────────────────────────────────────────── */}
      {hasEmergency && (
        <div
          role="alert"
          className="rounded-xl bg-gradient-to-r from-rose-600 to-red-600 text-white px-4 py-3 shadow-lg shadow-rose-500/40 animate-pulse"
        >
          <div className="flex items-center gap-2">
            <Zap className="h-5 w-5" aria-hidden />
            <p className={cn("text-sm font-bold", isHindi && "font-hindi")}>
              {m.emergencyBanner}
            </p>
          </div>
        </div>
      )}

      {/* ── Header strip ──────────────────────────────────────────────── */}
      <div className="flex items-end justify-between flex-wrap gap-2">
        <div>
          <p className={cn("text-[10px] font-semibold uppercase tracking-wider text-muted-foreground", isHindi && "font-hindi")}>
            {m.eyebrow}
          </p>
          <h2 className={cn("text-xl font-bold", isHindi && "font-hindi")}>{m.title}</h2>
          <p className={cn("text-xs text-muted-foreground", isHindi && "font-hindi")}>
            {m.subtitle}
          </p>
        </div>
        <div className="flex items-center gap-2">
          {isError && (
            <p className="text-xs text-rose-600 inline-flex items-center gap-1">
              <AlertTriangle className="h-3 w-3" aria-hidden />
              {m.pollingError}
            </p>
          )}
          {/* F5 entry point — fires the red banner when the order lands. */}
          <Button
            onClick={() => setEmergencyModalOpen(true)}
            className="bg-rose-600 hover:bg-rose-700 text-white font-semibold shadow-md shadow-rose-500/30"
          >
            <Zap className="h-4 w-4 mr-1" aria-hidden />
            {t.pharmacyMvp.emergency.newButton}
          </Button>
        </div>
      </div>

      <EmergencyOrderModal
        open={emergencyModalOpen}
        onClose={() => setEmergencyModalOpen(false)}
      />

      {/* ── 3-lane grid ───────────────────────────────────────────────── */}
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-3">
        <LaneColumn
          bucket={data?.p1 ?? { ...skeletonBucket, lane: "p1", label_en: m.lanes.p1Label, label_hi: m.lanes.p1Label }}
          onPick={handlePick}
          pickingId={pickingId}
          isHindi={isHindi}
        />
        <LaneColumn
          bucket={data?.p2 ?? { ...skeletonBucket, lane: "p2", label_en: m.lanes.p2Label, label_hi: m.lanes.p2Label }}
          onPick={handlePick}
          pickingId={pickingId}
          isHindi={isHindi}
        />
        <LaneColumn
          bucket={data?.p3 ?? { ...skeletonBucket, lane: "p3", label_en: m.lanes.p3Label, label_hi: m.lanes.p3Label }}
          onPick={handlePick}
          pickingId={pickingId}
          isHindi={isHindi}
        />
      </div>

      {isLoading && (
        <p className="text-center text-xs text-muted-foreground inline-flex items-center gap-1 w-full justify-center">
          <Loader2 className="h-3 w-3 animate-spin" aria-hidden />
          loading…
        </p>
      )}
    </section>
  );
}
