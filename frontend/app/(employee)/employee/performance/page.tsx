"use client";

/**
 * ESS — My Appraisals — /employee/performance (HR programme Phase 2).
 *
 * The signed-in employee's appraisals. When one is awaiting self-review, the
 * employee rates each goal, adds an overall self-rating + comments, and submits
 * — which advances it to the manager. Read-only once it moves on.
 */

import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { ClipboardCheck, Star, Loader2 } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { performanceApi, ApiError } from "@/lib/api";
import type { AppraisalInfo } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";

function StatusBadge({ status }: { status: string }) {
  const { t } = useI18n();
  const label = (t.performance.status as Record<string, string>)[status] ?? status;
  return <Badge variant={status === "completed" ? "default" : "secondary"}>{label}</Badge>;
}

export default function MyPerformancePage() {
  const { t } = useI18n();
  const c = t.performance;
  const mine = useQuery({ queryKey: ["employee", "appraisals"], queryFn: () => performanceApi.myAppraisals() });

  return (
    <div className="max-w-2xl">
      <p className="text-[11px] font-bold tracking-[0.2em] text-primary mb-2">{c.eyebrow}</p>
      <h1 className="text-2xl font-bold tracking-tight">{c.myTitle}</h1>
      <p className="text-sm text-muted-foreground mt-1 mb-5">{c.mySubtitle}</p>

      {mine.isLoading ? <Skeleton className="h-48 w-full rounded-xl" />
        : !mine.data?.length ? (
          <Card><CardContent className="flex flex-col items-center gap-2 py-12 text-muted-foreground">
            <ClipboardCheck className="h-8 w-8" aria-hidden /><p className="text-sm">{c.noMine}</p>
          </CardContent></Card>
        ) : (
          <div className="space-y-3">
            {mine.data.map((a) => <AppraisalCard key={a.id} ap={a} />)}
          </div>
        )}
    </div>
  );
}

function AppraisalCard({ ap }: { ap: AppraisalInfo }) {
  const { t } = useI18n();
  const c = t.performance;
  const qc = useQueryClient();
  const [ratings, setRatings] = useState<Record<string, number>>({});
  const [selfRating, setSelfRating] = useState("");
  const [comments, setComments] = useState("");
  const [error, setError] = useState<string | null>(null);

  const submit = useMutation({
    mutationFn: () => performanceApi.submitSelfReview(ap.id, {
      self_rating: selfRating ? Number(selfRating) : null,
      self_comments: comments || null,
      goals: Object.entries(ratings).map(([goal_id, rating]) => ({ goal_id, rating })),
    }),
    onError: (e) => setError(e instanceof ApiError ? e.message : String(e)),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["employee", "appraisals"] }),
  });

  const editable = ap.status === "self_review";

  return (
    <Card><CardContent className="p-4 space-y-3">
      <div className="flex items-center justify-between">
        <p className="font-medium text-sm">{c.selfReview}</p>
        <StatusBadge status={ap.status} />
      </div>

      <div className="space-y-2">
        {ap.goals.map((g) => (
          <div key={g.id} className="flex flex-wrap items-center justify-between gap-2 rounded-lg border px-3 py-2">
            <div className="min-w-0">
              <p className="text-sm font-medium">{g.title}</p>
              <p className="text-xs text-muted-foreground">
                {c.weight}: {g.weight}
                {g.self_rating != null && ` · ${c.selfLabel}: ${g.self_rating}`}
                {g.manager_rating != null && ` · ${c.mgrLabel}: ${g.manager_rating}`}
              </p>
            </div>
            {editable && (
              <Input type="number" min={1} max={5} step={0.5} className="w-20" aria-label={c.rate}
                onChange={(e) => setRatings((r) => ({ ...r, [g.id]: Number(e.target.value) }))} />
            )}
          </div>
        ))}
      </div>

      {editable ? (
        <div className="space-y-2 border-t pt-3">
          <label className="text-sm font-medium">{c.selfRating}</label>
          <Input type="number" min={1} max={5} step={0.5} className="w-24" value={selfRating}
            onChange={(e) => setSelfRating(e.target.value)} aria-label={c.selfRating} />
          <label className="text-sm font-medium">{c.selfComments}</label>
          <textarea rows={3} value={comments} onChange={(e) => setComments(e.target.value)}
            className="w-full rounded-md border bg-background px-3 py-2 text-sm" />
          {error && <p className="text-xs text-destructive">{error}</p>}
          <Button disabled={submit.isPending} onClick={() => submit.mutate()}>
            {submit.isPending ? <Loader2 className="h-4 w-4 mr-2 animate-spin" aria-hidden /> : <ClipboardCheck className="h-4 w-4 mr-2" aria-hidden />}
            {c.submitSelf}
          </Button>
        </div>
      ) : (
        <div className="border-t pt-3 text-sm text-muted-foreground inline-flex items-center gap-2">
          {ap.status === "completed" && ap.overall_rating != null ? (
            <span className="inline-flex items-center gap-1"><Star className="h-4 w-4 text-amber-500" aria-hidden /> {c.overall}: {ap.overall_rating} / 5</span>
          ) : (
            <span>{c.awaitingManager}</span>
          )}
        </div>
      )}
    </CardContent></Card>
  );
}
