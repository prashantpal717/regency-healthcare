"use client";

/**
 * Attrition Risk — /hr/attrition (HR programme Phase 2, AI + HITL).
 *
 * Gated to hr_manager / admin. Runs a heuristic flight-risk scan over active
 * staff, shows an advisory AI briefing, and lists ranked risk cards. For each
 * risk a manager can draft an AI retention action (staged pending) and then
 * acknowledge (which adopts the draft — the HITL accept) or dismiss it.
 */

import { useState } from "react";
import Link from "next/link";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Radar, Sparkles, Check, X, Loader2, TriangleAlert } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { attritionApi, ApiError } from "@/lib/api";
import type { AttritionRiskInfo } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { cn } from "@/lib/utils";

const BANDS = ["high", "medium", "low"] as const;

function BandBadge({ band }: { band: string }) {
  const { t } = useI18n();
  const label = (t.attrition.bands as Record<string, string>)[band] ?? band;
  const cls = band === "high" ? "bg-red-100 text-red-700 hover:bg-red-100"
    : band === "medium" ? "bg-amber-100 text-amber-700 hover:bg-amber-100"
    : "bg-muted text-muted-foreground";
  return <Badge className={cls}>{label}</Badge>;
}

function AttritionInner() {
  const { t } = useI18n();
  const c = t.attrition;
  const qc = useQueryClient();
  const [briefing, setBriefing] = useState<string>("");
  const [statusFilter, setStatusFilter] = useState<string>("open");
  const [error, setError] = useState<string | null>(null);
  const onErr = (e: unknown) => setError(e instanceof ApiError ? e.message : String(e));

  const risks = useQuery({
    queryKey: ["hr", "attrition", "risks", statusFilter],
    queryFn: () => attritionApi.listRisks(statusFilter === "all" ? {} : { status: statusFilter }),
  });

  const scan = useMutation({
    mutationFn: () => attritionApi.scan(),
    onError: onErr,
    onSuccess: (res) => { setBriefing(res.briefing); qc.invalidateQueries({ queryKey: ["hr", "attrition", "risks"] }); },
  });

  return (
    <div className="max-w-3xl">
      <Link href="/hr" className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-primary mb-4">
        <ArrowLeft className="h-4 w-4" aria-hidden /> {c.back}
      </Link>
      <div className="flex items-start justify-between gap-3 mb-5">
        <div>
          <p className="text-[11px] font-bold tracking-[0.2em] text-primary mb-2">{c.eyebrow}</p>
          <h1 className="text-2xl font-bold tracking-tight">{c.title}</h1>
          <p className="text-sm text-muted-foreground mt-1 max-w-2xl">{c.subtitle}</p>
        </div>
        <Button disabled={scan.isPending} onClick={() => scan.mutate()}>
          {scan.isPending ? <Loader2 className="h-4 w-4 mr-1 animate-spin" aria-hidden /> : <Radar className="h-4 w-4 mr-1" aria-hidden />}
          {scan.isPending ? c.scanning : c.scan}
        </Button>
      </div>

      {error && (
        <div className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-sm text-destructive mb-4">{error}</div>
      )}

      {scan.data && (
        <div className="rounded-lg border border-primary/30 bg-primary/5 p-3 mb-4">
          <div className="flex items-center gap-2 mb-1">
            <Sparkles className="h-4 w-4 text-primary" aria-hidden />
            <span className="text-sm font-semibold">{c.aiBriefing}</span>
            <Badge className="text-[10px] bg-primary/15 text-primary hover:bg-primary/15">{c.aiBadge}</Badge>
            <span className="ml-auto text-xs text-muted-foreground">{scan.data.scanned} {c.scanned} · {scan.data.flagged} {c.flagged}</span>
          </div>
          <p className="text-sm">{briefing}</p>
        </div>
      )}

      <div className="flex gap-1 mb-4">
        {(["open", "acknowledged", "dismissed", "all"] as const).map((s) => (
          <button key={s} onClick={() => setStatusFilter(s)}
            className={cn("px-3 py-1.5 text-sm rounded-md border transition-colors",
              statusFilter === s ? "border-primary bg-accent/50 text-primary" : "text-muted-foreground hover:bg-accent/40")}>
            {s === "all" ? c.filterAll : (c.status as Record<string, string>)[s]}
          </button>
        ))}
      </div>

      {risks.isLoading ? <Skeleton className="h-48 w-full rounded-xl" />
        : !risks.data?.length ? (
          <Card><CardContent className="flex flex-col items-center gap-2 py-12 text-muted-foreground">
            <TriangleAlert className="h-8 w-8" aria-hidden /><p className="text-sm text-center">{c.noRisks}</p>
          </CardContent></Card>
        ) : (
          <div className="space-y-3">
            {[...risks.data].sort((a, b) => b.score - a.score).map((risk) => (
              <RiskCard key={risk.id} risk={risk} onError={onErr}
                onChanged={() => qc.invalidateQueries({ queryKey: ["hr", "attrition", "risks"] })} />
            ))}
          </div>
        )}
    </div>
  );
}

function RiskCard({ risk, onChanged, onError }: { risk: AttritionRiskInfo; onChanged: () => void; onError: (e: unknown) => void }) {
  const { t } = useI18n();
  const c = t.attrition;
  const [note, setNote] = useState("");

  const draft = useMutation({ mutationFn: () => attritionApi.generateAction(risk.id), onError, onSuccess: onChanged });
  const decide = useMutation({
    mutationFn: (decision: "acknowledge" | "dismiss") => attritionApi.decide(risk.id, decision, note || null),
    onError, onSuccess: onChanged,
  });

  const reviewed = risk.status !== "open";

  return (
    <Card><CardContent className="p-4 space-y-3">
      <div className="flex items-start justify-between gap-2">
        <div>
          <p className="font-medium">{risk.employee_name}</p>
          <p className="text-xs text-muted-foreground">{c.score}: {Math.round(risk.score)}/100</p>
        </div>
        <div className="flex items-center gap-1.5">
          <BandBadge band={risk.band} />
          {reviewed && <Badge variant="secondary">{(c.status as Record<string, string>)[risk.status]}</Badge>}
        </div>
      </div>

      {risk.factors.length > 0 && (
        <div className="flex flex-wrap gap-1">
          {risk.factors.map((f, i) => (
            <span key={i} className="text-[11px] rounded-full bg-muted px-2 py-0.5 text-muted-foreground">{f}</span>
          ))}
        </div>
      )}

      {/* AI retention action (HITL) */}
      {risk.ai_action_status === "pending" && risk.recommended_action && (
        <div className="rounded-md border border-primary/30 bg-primary/5 p-2.5 space-y-2">
          <div className="flex items-center gap-1.5">
            <Sparkles className="h-3.5 w-3.5 text-primary" aria-hidden />
            <span className="text-xs font-semibold">{c.recommendedAction}</span>
            <Badge className="text-[10px] bg-primary/15 text-primary hover:bg-primary/15">{c.aiBadge}</Badge>
          </div>
          <p className="text-sm">{risk.recommended_action}</p>
          <p className="text-[11px] text-muted-foreground">{c.reviewNote}</p>
        </div>
      )}
      {risk.ai_action_status === "accepted" && risk.recommended_action && (
        <div className="rounded-md border bg-muted/40 p-2.5">
          <p className="text-[11px] font-semibold text-emerald-600 mb-1">{c.recommendedAction}</p>
          <p className="text-sm">{risk.recommended_action}</p>
        </div>
      )}

      {risk.review_note && reviewed && <p className="text-xs text-muted-foreground">{risk.review_note}</p>}

      {/* Actions */}
      {!reviewed && (
        <div className="flex flex-wrap items-center gap-2 border-t pt-3">
          {risk.ai_action_status !== "pending" && (
            <Button size="sm" variant="outline" disabled={draft.isPending} onClick={() => draft.mutate()}>
              {draft.isPending ? <Loader2 className="h-4 w-4 mr-1 animate-spin" aria-hidden /> : <Sparkles className="h-4 w-4 mr-1" aria-hidden />}
              {draft.isPending ? c.drafting : c.draftAction}
            </Button>
          )}
          <Input className="h-8 flex-1 min-w-32" placeholder={c.addNote} value={note} onChange={(e) => setNote(e.target.value)} />
          <Button size="sm" disabled={decide.isPending} onClick={() => decide.mutate("acknowledge")}>
            <Check className="h-4 w-4 mr-1" aria-hidden /> {c.acknowledge}
          </Button>
          <Button size="sm" variant="outline" disabled={decide.isPending} onClick={() => decide.mutate("dismiss")}>
            <X className="h-4 w-4 mr-1" aria-hidden /> {c.dismiss}
          </Button>
        </div>
      )}
    </CardContent></Card>
  );
}

export default function HRAttritionPage() {
  return (
    <AdminGuard allow={["hr_manager", "admin"]} portal="employee">
      <AttritionInner />
    </AdminGuard>
  );
}
