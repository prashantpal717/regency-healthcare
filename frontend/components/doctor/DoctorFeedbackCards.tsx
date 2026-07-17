"use client";

/**
 * Doctor dashboard feedback cards — feedback ecosystem Phase 4.
 *
 * - **Ops flag** — low-friction "flag a facility-support issue"
 *   affordance (category, severity, optional 1–5 rating + note). Routine
 *   flags land on the department scorecard as signals; urgent /
 *   patient-safety flags also open an immediate work item — the card
 *   says so, and reminds the doctor to keep patient identifiers out of
 *   the note.
 * - **My patient feedback** — the monthly digest: NPS vs specialty, per-
 *   domain averages, response count, and the mandatory case-mix caveat
 *   rendered prominently. Aggregates only; no verbatims here by design.
 */

import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { AlertTriangle, Flag, Info, MessageSquareHeart, Send } from "lucide-react";

import {
  feedbackDoctorApi,
  type DoctorDigestData,
  type OpsFlagCategory,
} from "@/lib/api";
import { useI18n } from "@/lib/hooks/useI18n";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { Textarea } from "@/components/ui/textarea";
import { useToast } from "@/lib/hooks/useToast";
import { cn } from "@/lib/utils";

const CATEGORIES: OpsFlagCategory[] = [
  "lab_tat", "pharmacy_availability", "ot_readiness", "nursing_support",
  "equipment", "it_systems", "patient_safety",
];

function OpsFlagCard() {
  const { t } = useI18n();
  const { toast } = useToast();
  const L = t.doctor.feedback;

  const [category, setCategory] = useState<OpsFlagCategory | "">("");
  const [severity, setSeverity] = useState<"routine" | "urgent">("routine");
  const [rating, setRating] = useState<number | null>(null);
  const [note, setNote] = useState("");

  const submitMutation = useMutation({
    mutationFn: () =>
      feedbackDoctorApi.createOpsFlag({
        category: category as OpsFlagCategory,
        severity,
        rating,
        note: note.trim() || null,
      }),
    onSuccess: (result) => {
      setCategory("");
      setSeverity("routine");
      setRating(null);
      setNote("");
      toast({ title: result.ticket_id ? L.flaggedUrgent : L.flagged });
    },
    onError: (error) =>
      toast({
        title: error instanceof Error && error.message ? error.message : t.errors.generic,
        variant: "destructive",
      }),
  });

  const urgent = severity === "urgent" || category === "patient_safety";

  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle className="text-base flex items-center gap-2">
          <Flag className="h-4 w-4 text-amber-600" aria-hidden />
          {L.opsTitle}
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        <div className="flex flex-wrap gap-2">
          <Select value={category} onValueChange={(v) => setCategory(v as OpsFlagCategory)}>
            <SelectTrigger className="h-9 w-52 text-xs">
              <SelectValue placeholder={L.category} />
            </SelectTrigger>
            <SelectContent>
              {CATEGORIES.map((c) => (
                <SelectItem key={c} value={c} className="text-xs">
                  {L.categories[c]}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Select value={severity} onValueChange={(v) => setSeverity(v as "routine" | "urgent")}>
            <SelectTrigger className="h-9 w-32 text-xs"><SelectValue /></SelectTrigger>
            <SelectContent>
              <SelectItem value="routine" className="text-xs">{L.routine}</SelectItem>
              <SelectItem value="urgent" className="text-xs">{L.urgent}</SelectItem>
            </SelectContent>
          </Select>
          {/* Optional 1–5 quick rating of the service being flagged. */}
          <div className="flex gap-1" role="radiogroup" aria-label={L.rating}>
            {[1, 2, 3, 4, 5].map((n) => (
              <button
                key={n}
                role="radio"
                aria-checked={rating === n}
                onClick={() => setRating(rating === n ? null : n)}
                className={cn(
                  "h-9 w-9 rounded-lg border text-sm font-semibold transition-colors",
                  rating === n
                    ? "bg-primary text-primary-foreground border-primary"
                    : "bg-muted/40 hover:bg-muted"
                )}
              >
                {n}
              </button>
            ))}
          </div>
        </div>
        <Textarea
          value={note}
          onChange={(e) => setNote(e.target.value)}
          placeholder={L.notePlaceholder}
          maxLength={500}
          rows={2}
          className="text-sm"
        />
        <div className="flex items-center justify-between gap-3 flex-wrap">
          <p className="text-[11px] text-muted-foreground flex items-center gap-1">
            {urgent ? (
              <>
                <AlertTriangle className="h-3 w-3 text-amber-600" aria-hidden />
                {L.urgentHint}
              </>
            ) : (
              <>
                <Info className="h-3 w-3" aria-hidden />
                {L.noPatientIds}
              </>
            )}
          </p>
          <Button
            size="sm"
            className="rounded-full"
            onClick={() => submitMutation.mutate()}
            disabled={!category || submitMutation.isPending}
          >
            <Send className="h-3.5 w-3.5 mr-1.5" aria-hidden />
            {L.flag}
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}

function npsTone(nps: number | null): string {
  if (nps === null) return "text-muted-foreground";
  if (nps >= 30) return "text-emerald-600";
  if (nps >= 0) return "text-amber-600";
  return "text-rose-600";
}

function DigestCard() {
  const { t } = useI18n();
  const L = t.doctor.feedback;

  const { data } = useQuery<DoctorDigestData>({
    queryKey: ["doctor", "feedback-digest"],
    queryFn: () => feedbackDoctorApi.digest(),
    staleTime: 300_000,
  });

  if (!data || data.response_count === 0) return null;

  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle className="text-base flex items-center gap-2">
          <MessageSquareHeart className="h-4 w-4 text-primary" aria-hidden />
          {L.digestTitle}
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        <div className="flex items-end gap-6 flex-wrap">
          <div>
            <p className="text-xs text-muted-foreground">{L.nps}</p>
            <p className={cn("text-3xl font-bold tabular-nums", npsTone(data.nps))}>
              {data.nps ?? "—"}
            </p>
          </div>
          <div>
            <p className="text-xs text-muted-foreground">{L.specialtyNps}</p>
            <p className="text-xl font-semibold tabular-nums text-muted-foreground">
              {data.specialty_nps ?? "—"}
            </p>
          </div>
          <div>
            <p className="text-xs text-muted-foreground">{L.responses}</p>
            <p className="text-xl font-semibold tabular-nums">{data.response_count}</p>
          </div>
        </div>

        {data.domains.length > 0 && (
          <div className="space-y-1.5">
            {data.domains.map((d) => (
              <div key={d.domain} className="flex items-center gap-3">
                <span className="text-xs w-32 truncate capitalize">{d.domain}</span>
                <div className="flex-1 h-2 rounded-full bg-muted overflow-hidden">
                  <div
                    className="h-full rounded-full bg-primary"
                    style={{ width: `${(d.avg_score / 5) * 100}%` }}
                  />
                </div>
                <span className="text-xs tabular-nums w-10 text-right">
                  {d.avg_score.toFixed(1)}
                </span>
              </div>
            ))}
          </div>
        )}

        {/* The mandatory case-mix caveat — always rendered, never hidden. */}
        <Badge variant="outline" className="text-[11px] font-normal whitespace-normal">
          {L.caseMixCaveat}
        </Badge>
      </CardContent>
    </Card>
  );
}

export function DoctorFeedbackCards() {
  return (
    <div className="grid gap-6 md:grid-cols-2 items-start">
      <OpsFlagCard />
      <DigestCard />
    </div>
  );
}
