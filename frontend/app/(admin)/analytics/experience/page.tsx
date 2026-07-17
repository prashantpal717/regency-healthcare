"use client";

/**
 * Experience (XM) command centre — feedback ecosystem Phase 5.
 *
 * Route: /analytics/experience (analytics portal; leadership_analytics +
 * admin). The leadership read over the unified signal store:
 *
 * - Layer 1: KPI stat tiles (patient NPS · eNPS · ops score · response
 *   rate · recovery queue health). Deliberately tiles, not charts — each
 *   is a single headline number.
 * - Layer 2: the department matrix (staff pulse × service scorecard ×
 *   doctor ops flags × patient) with k-anonymity suppression rendered
 *   honestly ("k-anon" badge, no value).
 * - Top negative themes as a single-hue count-bar list (one series → no
 *   legend; counts printed as text, color never carries alone).
 * - Layer 3: the closed-loop recovery queue with age + SLA status
 *   (reserved status colors, always with a text label).
 *
 * Numbers are always printed in text tokens; background tints only echo
 * magnitude that is already legible as text.
 */

import { useQuery } from "@tanstack/react-query";
import {
  Activity, AlertTriangle, CheckCircle2, Gauge, HeartPulse, Inbox, ShieldCheck,
} from "lucide-react";

import { feedbackXmApi, type XmMatrixRow } from "@/lib/api";
import { useI18n } from "@/lib/hooks/useI18n";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

/** Background tint for a 1–5 score cell — magnitude echo only; the
 *  number itself is always printed beside it. */
function scoreTint(score: number | null): string {
  if (score === null) return "";
  if (score >= 4) return "bg-emerald-50";
  if (score >= 3) return "bg-amber-50";
  return "bg-rose-50";
}

function StatTile({
  label, value, sub, icon: Icon, tone,
}: {
  label: string;
  value: string;
  sub?: string;
  icon: typeof Gauge;
  tone?: "good" | "bad" | "neutral";
}) {
  return (
    <Card>
      <CardContent className="p-4">
        <div className="flex items-center gap-2 text-xs text-muted-foreground">
          <Icon className="h-3.5 w-3.5" aria-hidden />
          {label}
        </div>
        <p
          className={cn(
            "text-3xl font-bold tabular-nums mt-1.5",
            tone === "good" && "text-emerald-600",
            tone === "bad" && "text-rose-600"
          )}
        >
          {value}
        </p>
        {sub && <p className="text-[11px] text-muted-foreground mt-0.5">{sub}</p>}
      </CardContent>
    </Card>
  );
}

function MatrixCell({
  score, suppressed, suppressedLabel,
}: {
  score: number | null;
  suppressed?: boolean;
  suppressedLabel: string;
}) {
  if (suppressed) {
    return (
      <td className="py-2 px-3 text-center">
        <Badge variant="outline" className="text-[10px]">{suppressedLabel}</Badge>
      </td>
    );
  }
  return (
    <td className={cn("py-2 px-3 text-center tabular-nums rounded-sm", scoreTint(score))}>
      {score ?? "—"}
    </td>
  );
}

function ExperienceInner() {
  const { t } = useI18n();
  const X = t.xm;

  const { data: overview, isLoading: loadingOverview } = useQuery({
    queryKey: ["xm", "overview"],
    queryFn: () => feedbackXmApi.overview(),
    refetchInterval: 60_000,
  });
  const { data: matrix = [], isLoading: loadingMatrix } = useQuery({
    queryKey: ["xm", "matrix"],
    queryFn: () => feedbackXmApi.matrix(),
    refetchInterval: 120_000,
  });
  const { data: themes = [] } = useQuery({
    queryKey: ["xm", "themes"],
    queryFn: () => feedbackXmApi.themes(),
    refetchInterval: 120_000,
  });
  const { data: queue = [] } = useQuery({
    queryKey: ["xm", "recovery-queue"],
    queryFn: feedbackXmApi.recoveryQueue,
    refetchInterval: 60_000,
  });

  const maxTheme = Math.max(1, ...themes.map((th) => th.count));

  return (
    <div className="space-y-6">
      <div>
        <p className="text-[11px] sm:text-xs font-bold tracking-[0.2em] text-primary mb-3">
          {X.kicker}
        </p>
        <h1 className="text-2xl sm:text-3xl lg:text-4xl font-bold tracking-tight flex items-center gap-2">
          <HeartPulse className="h-7 w-7 text-primary" aria-hidden />
          {X.title}
        </h1>
        <p className="text-sm sm:text-base text-muted-foreground mt-3">{X.subtitle}</p>
      </div>

      {/* ── Layer 1 — KPI tiles ── */}
      {loadingOverview || !overview ? (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
          {Array.from({ length: 5 }).map((_, i) => (
            <Skeleton key={i} className="h-24 rounded-xl" />
          ))}
        </div>
      ) : (
        <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-5">
          <StatTile
            label={X.tiles.patientNps}
            value={overview.patient_nps === null ? "—" : String(overview.patient_nps)}
            sub={X.tiles.window30}
            icon={HeartPulse}
            tone={
              overview.patient_nps === null
                ? "neutral"
                : overview.patient_nps >= 0
                  ? "good"
                  : "bad"
            }
          />
          <StatTile
            label={X.tiles.enps}
            value={overview.enps === null ? "—" : String(overview.enps)}
            sub={X.tiles.window30}
            icon={Activity}
            tone={overview.enps === null ? "neutral" : overview.enps >= 0 ? "good" : "bad"}
          />
          <StatTile
            label={X.tiles.opsScore}
            value={overview.ops_score === null ? "—" : `${overview.ops_score}/5`}
            sub={X.tiles.window30}
            icon={Gauge}
          />
          <StatTile
            label={X.tiles.responseRate}
            value={overview.response_rate === null ? "—" : `${overview.response_rate}%`}
            sub={`${overview.responses} ${X.tiles.responses} · ${overview.invitations_sent} ${X.tiles.invitations}`}
            icon={Inbox}
          />
          <StatTile
            label={X.tiles.recoveryOpen}
            value={String(overview.recovery_open)}
            sub={`${overview.recovery_breached} ${X.tiles.breached}`}
            icon={overview.recovery_breached > 0 ? AlertTriangle : ShieldCheck}
            tone={overview.recovery_breached > 0 ? "bad" : "good"}
          />
        </div>
      )}

      {/* ── Layer 2 — department matrix ── */}
      <Card>
        <CardContent className="p-4">
          <p className="font-semibold text-sm mb-1">{X.matrix.title}</p>
          <p className="text-[11px] text-muted-foreground mb-3">{X.privacyNote}</p>
          {loadingMatrix ? (
            <Skeleton className="h-40 rounded-xl" />
          ) : matrix.length === 0 ? (
            <p className="text-sm text-muted-foreground py-6 text-center">{X.matrix.empty}</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-xs text-muted-foreground border-b">
                    <th className="py-2 pr-3">{X.matrix.department}</th>
                    <th className="py-2 px-3 text-center">{X.matrix.pulse}</th>
                    <th className="py-2 px-3 text-center">{X.matrix.enps}</th>
                    <th className="py-2 px-3 text-center">{X.matrix.scorecard}</th>
                    <th className="py-2 px-3 text-center">{X.matrix.opsFlags}</th>
                    <th className="py-2 px-3 text-center">{X.matrix.patient}</th>
                  </tr>
                </thead>
                <tbody>
                  {matrix.map((row: XmMatrixRow) => (
                    <tr key={row.department_id} className="border-b last:border-0">
                      <td className="py-2 pr-3 font-medium">{row.department_name}</td>
                      <MatrixCell
                        score={row.pulse_avg}
                        suppressed={row.pulse_suppressed}
                        suppressedLabel={X.matrix.suppressed}
                      />
                      <td className="py-2 px-3 text-center tabular-nums">
                        {row.pulse_suppressed ? "—" : row.enps ?? "—"}
                      </td>
                      <MatrixCell
                        score={row.scorecard_avg}
                        suppressed={row.scorecard_suppressed}
                        suppressedLabel={X.matrix.suppressed}
                      />
                      <td className={cn("py-2 px-3 text-center tabular-nums", scoreTint(row.ops_flag_avg))}>
                        {row.ops_flag_avg ?? "—"}
                        {row.ops_flag_count > 0 && (
                          <span className="text-[10px] text-muted-foreground ml-1">
                            ({row.ops_flag_count} {X.matrix.flags})
                          </span>
                        )}
                      </td>
                      <MatrixCell score={row.patient_avg} suppressedLabel={X.matrix.suppressed} />
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      <div className="grid gap-4 lg:grid-cols-2 items-start">
        {/* ── Top negative themes ── */}
        <Card>
          <CardContent className="p-4">
            <p className="font-semibold text-sm mb-3">{X.themes.title}</p>
            {themes.length === 0 ? (
              <p className="text-sm text-muted-foreground py-6 text-center">
                {X.themes.empty}
              </p>
            ) : (
              <div className="space-y-2">
                {themes.map((theme) => (
                  <div key={theme.theme} className="flex items-center gap-3">
                    <span className="text-xs w-40 truncate capitalize">
                      {theme.theme.replace(/_/g, " ")}
                    </span>
                    <div className="flex-1 h-3 rounded-full bg-muted overflow-hidden">
                      <div
                        className="h-full rounded-full bg-primary/70"
                        style={{ width: `${(theme.count / maxTheme) * 100}%` }}
                      />
                    </div>
                    <span className="text-xs tabular-nums w-8 text-right">{theme.count}</span>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>

        {/* ── Layer 3 — recovery queue ── */}
        <Card>
          <CardContent className="p-4">
            <p className="font-semibold text-sm mb-3">{X.queue.title}</p>
            {queue.length === 0 ? (
              <p className="text-sm text-muted-foreground py-6 text-center flex items-center justify-center gap-2">
                <CheckCircle2 className="h-4 w-4 text-emerald-600" aria-hidden />
                {X.queue.empty}
              </p>
            ) : (
              <div className="space-y-2">
                {queue.map((item) => (
                  <div
                    key={item.ticket_id}
                    className="flex flex-wrap items-center gap-2 rounded-xl border p-3"
                  >
                    <span className="text-sm font-medium flex-1 min-w-40 truncate">
                      {item.subject}
                    </span>
                    <Badge variant="secondary" className="text-[10px] capitalize">
                      {item.status.replace("_", " ")}
                    </Badge>
                    <Badge
                      variant={item.assigned ? "outline" : "warning"}
                      className="text-[10px]"
                    >
                      {item.assigned ? X.queue.assigned : X.queue.unassigned}
                    </Badge>
                    <span className="text-xs tabular-nums text-muted-foreground">
                      {Math.round(item.age_hours)}
                      {X.queue.hours}
                    </span>
                    {/* Status color never alone — icon + label ride along. */}
                    <Badge
                      variant={item.sla_breached ? "destructive" : "success"}
                      className="text-[10px]"
                    >
                      {item.sla_breached ? (
                        <>
                          <AlertTriangle className="h-3 w-3 mr-1" aria-hidden />
                          {X.queue.slaBreached}
                        </>
                      ) : (
                        X.queue.onTrack
                      )}
                    </Badge>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

export default function ExperiencePage() {
  return (
    <AdminGuard allow={["leadership_analytics", "admin"]} portal="analytics">
      <ExperienceInner />
    </AdminGuard>
  );
}
