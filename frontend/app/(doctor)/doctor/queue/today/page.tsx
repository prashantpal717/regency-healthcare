"use client";

/**
 * Live OPD Queue (M19.9 Phase 2C) — `/doctor/queue/today`.
 *
 * The doctor's real-time token board for today's OPD session. Replaces
 * the demo `_QUEUE` mock with the DB-backed orchestrator:
 *   - "Now serving" panel with Complete / Skip
 *   - waiting list sorted by token, each with its live ETA
 *   - Call Next to pull the next waiting token into consultation
 *   - a capacity stepper ("X issued / Y cap") so the doctor decides
 *     on the fly how many more they'll screen (the binding cap)
 *   - Walk-in token issue (the only over-capacity path)
 *
 * Every mutation returns the fresh queue snapshot, so we seed the query
 * cache from the response and also poll every 20 s to pick up new online
 * bookings. (Live SSE push lands in P2D.)
 */

import { useState } from "react";
import Link from "next/link";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  Timer, UserRound, Clock, PhoneCall, CheckCircle2, SkipForward,
  Plus, Minus, UserPlus, Loader2, FileSignature, CalendarX2,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { doctorQueueApi, ApiError, type QueueTodayResponse, type QueueTokenEntry } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Dialog, DialogContent, DialogHeader, DialogFooter, DialogTitle, DialogDescription,
} from "@/components/ui/dialog";
import { useToast } from "@/lib/hooks/useToast";
import { cn } from "@/lib/utils";

const QUEUE_KEY = ["doctor", "queue", "today"];

/** ISO datetime (UTC wall-clock) → "HH:MM", reading UTC parts so a
 *  09:00-intended slot doesn't drift by locale (matches the patient side). */
function hhmm(iso: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return `${String(d.getUTCHours()).padStart(2, "0")}:${String(d.getUTCMinutes()).padStart(2, "0")}`;
}

function tmpl(s: string, vars: Record<string, string | number>): string {
  return s.replace(/\{(\w+)\}/g, (_, k) => String(vars[k] ?? ""));
}

export default function LiveOpdQueuePage() {
  const { t, isHindi } = useI18n();
  const tq = t.doctor.queueToday;
  const qc = useQueryClient();
  const { toast } = useToast();
  const [walkInOpen, setWalkInOpen] = useState(false);

  const { data, isLoading } = useQuery({
    queryKey: QUEUE_KEY,
    queryFn: doctorQueueApi.today,
    refetchInterval: 20_000,
    refetchOnWindowFocus: true,
  });

  /** Seed the cache from a mutation's snapshot response + show a toast. */
  const onSnapshot = (snap: QueueTodayResponse) => qc.setQueryData(QUEUE_KEY, snap);
  const onError = (err: unknown) => {
    const status = (err as ApiError)?.status;
    const msg =
      status === 409 ? tq.errors.inConsult
      : status === 400 ? tq.errors.noneWaiting
      : tq.errors.generic;
    toast({ title: msg, variant: "destructive" });
  };

  const callNext = useMutation({
    mutationFn: doctorQueueApi.callNext,
    onSuccess: (snap) => {
      onSnapshot(snap);
      if (snap.now_serving)
        toast({ title: tmpl(tq.toast.called, { n: snap.now_serving.token_number }) });
    },
    onError,
  });

  const complete = useMutation({
    mutationFn: () => doctorQueueApi.complete(),
    onSuccess: (snap, _v, ctx) => {
      onSnapshot(snap);
      toast({ title: tmpl(tq.toast.completed, { n: (ctx as number) ?? "" }) });
    },
    onError,
    // capture the serving token before the mutation so the toast can name it
    onMutate: () => data?.now_serving?.token_number,
  });

  const skip = useMutation({
    mutationFn: doctorQueueApi.skip,
    onSuccess: (snap, _v, ctx) => {
      onSnapshot(snap);
      toast({ title: tmpl(tq.toast.skipped, { n: (ctx as number) ?? "" }) });
    },
    onError,
    onMutate: () => data?.now_serving?.token_number,
  });

  const setCapacity = useMutation({
    mutationFn: (cap: number) => doctorQueueApi.setCapacity(data!.session_id!, cap),
    onSuccess: (snap) => {
      onSnapshot(snap);
      toast({ title: tmpl(tq.toast.capacityUpdated, { n: snap.max_capacity }) });
    },
    onError: (err) => {
      const status = (err as ApiError)?.status;
      toast({
        title: status === 409 ? tq.errors.capacityTooLow : tq.errors.generic,
        variant: "destructive",
      });
    },
  });

  const Header = (
    <header>
      <p className="text-[11px] sm:text-xs font-bold tracking-[0.2em] text-emerald-600 mb-3">
        {tq.eyebrow}
      </p>
      <h1 className={cn("text-2xl sm:text-3xl lg:text-4xl font-bold tracking-tight", isHindi && "font-hindi")}>
        {tq.title}
      </h1>
      <p className={cn("text-sm sm:text-base text-muted-foreground mt-3 max-w-2xl", isHindi && "font-hindi")}>
        {tq.subtitle}
      </p>
    </header>
  );

  if (isLoading) {
    return (
      <div className="space-y-6 max-w-5xl">
        {Header}
        <Skeleton className="h-32 rounded-xl" />
        <Skeleton className="h-48 rounded-xl" />
      </div>
    );
  }

  // No OPD session today → empty state.
  if (!data || !data.session_id) {
    return (
      <div className="space-y-6 max-w-5xl">
        {Header}
        <Card>
          <CardContent className="p-10 text-center">
            <CalendarX2 className="h-10 w-10 mx-auto text-muted-foreground/60" aria-hidden />
            <p className="mt-3 font-medium">{tq.noSession}</p>
            <p className="text-sm text-muted-foreground mt-1">{tq.noSessionHint}</p>
            <Link
              href="/doctor/schedule"
              className="inline-block mt-4 text-sm font-medium text-emerald-700 hover:underline"
            >
              {t.doctor.nav.schedule} →
            </Link>
          </CardContent>
        </Card>
      </div>
    );
  }

  const cap = data.max_capacity;
  const issued = data.tokens_issued;
  const capacityFull = issued >= cap;
  const busy = callNext.isPending || complete.isPending || skip.isPending;

  return (
    <div className="space-y-6 max-w-5xl">
      {Header}

      {/* Session header + capacity stepper */}
      <Card>
        <CardContent className="p-4 sm:p-5">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <div className="h-10 w-10 rounded-full bg-emerald-500/10 flex items-center justify-center shrink-0">
                <Timer className="h-5 w-5 text-emerald-600" aria-hidden />
              </div>
              <div>
                <p className="font-semibold">
                  {tmpl(tq.sessionWindow, { start: data.start_time ?? "", end: data.end_time ?? "" })}
                </p>
                <div className="flex flex-wrap items-center gap-2 mt-1">
                  <Badge variant="secondary" className="text-xs tabular-nums">
                    {tmpl(tq.tokensBadge, { issued, cap })}
                  </Badge>
                  <Badge variant="outline" className="text-xs tabular-nums">
                    {tmpl(tq.completedBadge, { n: data.tokens_completed })}
                  </Badge>
                  {data.walk_ins_beyond_cap > 0 && (
                    <Badge variant="destructive" className="text-xs tabular-nums">
                      {tmpl(tq.walkInsBeyond, { n: data.walk_ins_beyond_cap })}
                    </Badge>
                  )}
                  <span className="text-xs text-muted-foreground">
                    {tmpl(tq.avgNote, { n: data.avg_consultation_minutes })}
                  </span>
                </div>
              </div>
            </div>

            {/* Capacity stepper */}
            <div className="flex items-center gap-2">
              <div className="text-right mr-1">
                <p className="text-xs font-medium">{tq.capacity}</p>
                <p className="text-[10px] text-muted-foreground">{tq.capacityHint}</p>
              </div>
              <Button
                variant="outline" size="icon" className="h-8 w-8"
                aria-label={tq.lowerCap}
                // Floor = max(issued, 1): capacity can never drop below the
                // tokens already taken for the day. Disabled at the floor +
                // a clamped click so a stale render can't send below it
                // (backend also 409s as the authority).
                disabled={setCapacity.isPending || cap <= Math.max(issued, 1)}
                onClick={() => {
                  const next = cap - 1;
                  if (next >= Math.max(issued, 1)) setCapacity.mutate(next);
                }}
              >
                <Minus className="h-4 w-4" aria-hidden />
              </Button>
              <span className="w-10 text-center text-lg font-bold tabular-nums">{cap}</span>
              <Button
                variant="outline" size="icon" className="h-8 w-8"
                aria-label={tq.raiseCap}
                disabled={setCapacity.isPending || cap >= 500}
                onClick={() => setCapacity.mutate(cap + 1)}
              >
                <Plus className="h-4 w-4" aria-hidden />
              </Button>
            </div>
          </div>
          {capacityFull && (
            <p className="text-xs text-amber-600 mt-3">{tq.capacityFull}</p>
          )}
        </CardContent>
      </Card>

      {/* Now serving */}
      <Card className={cn("border-2", data.now_serving ? "border-emerald-300" : "border-dashed")}>
        <CardContent className="p-4 sm:p-5">
          <p className="text-[11px] font-bold tracking-wider text-emerald-600 uppercase mb-3">
            {tq.nowServing}
          </p>
          {data.now_serving ? (
            <div className="flex flex-wrap items-center justify-between gap-4">
              <TokenIdentity entry={data.now_serving} tq={tq} big />
              <div className="flex items-center gap-2">
                <Button
                  onClick={() => complete.mutate()}
                  disabled={busy}
                  className="bg-emerald-600 hover:bg-emerald-700"
                >
                  {complete.isPending
                    ? <Loader2 className="h-4 w-4 mr-1.5 animate-spin" aria-hidden />
                    : <CheckCircle2 className="h-4 w-4 mr-1.5" aria-hidden />}
                  {complete.isPending ? tq.completing : tq.complete}
                </Button>
                <Link href={`/doctor/patients/${data.now_serving.patient_id}`}>
                  <Button variant="outline">
                    <FileSignature className="h-4 w-4 mr-1.5" aria-hidden />
                    {tq.writePrescription}
                  </Button>
                </Link>
                <Button variant="ghost" className="text-destructive hover:bg-destructive/10"
                  onClick={() => skip.mutate()} disabled={busy}>
                  <SkipForward className="h-4 w-4 mr-1.5" aria-hidden />
                  {tq.skip}
                </Button>
              </div>
            </div>
          ) : (
            <div className="flex flex-wrap items-center justify-between gap-4">
              <p className="text-sm text-muted-foreground">{tq.nowServingIdle}</p>
              <Button
                onClick={() => callNext.mutate()}
                disabled={busy || data.waiting.length === 0}
                className="bg-emerald-600 hover:bg-emerald-700"
              >
                {callNext.isPending
                  ? <Loader2 className="h-4 w-4 mr-1.5 animate-spin" aria-hidden />
                  : <PhoneCall className="h-4 w-4 mr-1.5" aria-hidden />}
                {tq.callNext}
              </Button>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Waiting list */}
      <div>
        <div className="flex items-center justify-between mb-3">
          <h2 className="text-sm font-bold tracking-wider text-muted-foreground uppercase">
            {tq.waitingTitle} ({data.waiting.length})
          </h2>
          <Button variant="outline" size="sm" onClick={() => setWalkInOpen(true)}>
            <UserPlus className="h-4 w-4 mr-1.5" aria-hidden />
            {tq.walkInButton}
          </Button>
        </div>
        {data.waiting.length === 0 ? (
          <Card><CardContent className="p-6 text-center text-sm text-muted-foreground">
            {tq.waitingEmpty}
          </CardContent></Card>
        ) : (
          <div className="space-y-2">
            {data.waiting.map((w) => (
              <Card key={w.appointment_id}>
                <CardContent className="p-3 flex items-center justify-between gap-3">
                  <TokenIdentity entry={w} tq={tq} />
                  <span className="flex items-center gap-1 text-xs text-muted-foreground tabular-nums">
                    <Clock className="h-3.5 w-3.5" aria-hidden />
                    {tmpl(tq.etaFmt, { time: hhmm(w.estimated_visit_time) })}
                  </span>
                </CardContent>
              </Card>
            ))}
          </div>
        )}
      </div>

      <WalkInDialog
        open={walkInOpen}
        onClose={() => setWalkInOpen(false)}
        sessionId={data.session_id}
      />
    </div>
  );
}

function TokenIdentity({ entry, tq, big }: {
  entry: QueueTokenEntry;
  tq: ReturnType<typeof useI18n>["t"]["doctor"]["queueToday"];
  big?: boolean;
}) {
  return (
    <div className="flex items-center gap-3 min-w-0">
      <div className={cn(
        "rounded-lg bg-blue-50 border border-blue-200/70 flex flex-col items-center justify-center shrink-0",
        big ? "h-14 w-14" : "h-11 w-11"
      )}>
        <span className="text-[8px] uppercase tracking-wider text-blue-600 font-semibold leading-none">
          {tq.tokenLabel}
        </span>
        <span className={cn("font-bold tabular-nums text-blue-700 leading-none mt-0.5", big ? "text-2xl" : "text-lg")}>
          {entry.token_number}
        </span>
      </div>
      <div className="min-w-0">
        <div className="flex items-center gap-2">
          <p className="font-semibold truncate">{entry.patient_name}</p>
          {entry.is_walk_in && (
            <Badge variant="outline" className="text-[10px] px-1.5 py-0">{tq.walkInTag}</Badge>
          )}
        </div>
        <p className="text-xs text-muted-foreground">
          <UserRound className="h-3 w-3 inline mr-0.5" aria-hidden />
          {tmpl(tq.ageGenderFmt, { age: entry.patient_age, gender: entry.patient_gender })}
          {entry.chief_complaint && entry.chief_complaint !== "—" && <> · {entry.chief_complaint}</>}
        </p>
      </div>
    </div>
  );
}

function WalkInDialog({ open, onClose, sessionId }: {
  open: boolean; onClose: () => void; sessionId: string;
}) {
  const { t } = useI18n();
  const tq = t.doctor.queueToday;
  const qc = useQueryClient();
  const { toast } = useToast();
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [complaint, setComplaint] = useState("");

  const walkIn = useMutation({
    mutationFn: () => doctorQueueApi.walkIn({
      patient_name: name.trim(),
      patient_phone: phone.trim() || undefined,
      chief_complaint: complaint.trim() || undefined,
    }),
    onSuccess: (res) => {
      qc.invalidateQueries({ queryKey: QUEUE_KEY });
      // Walk-ins bypass the booking guard, but warn on a genuine clash.
      if (res.overlap_warning) {
        toast({ title: tmpl(tq.toast.walkInOverlap, { n: res.token_number }), variant: "destructive" });
      } else {
        toast({ title: tmpl(tq.toast.walkInIssued, { n: res.token_number }) });
      }
      setName(""); setPhone(""); setComplaint("");
      onClose();
    },
    onError: () => toast({ title: tq.errors.generic, variant: "destructive" }),
  });

  return (
    <Dialog open={open} onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{tq.walkIn.title}</DialogTitle>
          <DialogDescription>{tq.walkIn.description}</DialogDescription>
        </DialogHeader>
        <div className="space-y-3">
          <div>
            <label className="text-sm font-medium">{tq.walkIn.nameLabel}</label>
            <Input value={name} onChange={(e) => setName(e.target.value)}
              placeholder={tq.walkIn.namePlaceholder} className="mt-1" />
          </div>
          <div>
            <label className="text-sm font-medium">{tq.walkIn.phoneLabel}</label>
            <Input value={phone} onChange={(e) => setPhone(e.target.value)}
              placeholder={tq.walkIn.phonePlaceholder} inputMode="numeric" className="mt-1" />
          </div>
          <div>
            <label className="text-sm font-medium">{tq.walkIn.complaintLabel}</label>
            <Textarea value={complaint} onChange={(e) => setComplaint(e.target.value)}
              placeholder={tq.walkIn.complaintPlaceholder} rows={2} className="mt-1" />
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={onClose}>{tq.walkIn.cancel}</Button>
          <Button
            onClick={() => walkIn.mutate()}
            disabled={walkIn.isPending || name.trim().length === 0}
            className="bg-emerald-600 hover:bg-emerald-700"
          >
            {walkIn.isPending
              ? <Loader2 className="h-4 w-4 mr-1.5 animate-spin" aria-hidden />
              : <UserPlus className="h-4 w-4 mr-1.5" aria-hidden />}
            {walkIn.isPending ? tq.walkIn.issuing : tq.walkIn.confirm}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
