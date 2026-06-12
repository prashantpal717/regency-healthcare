"use client";

/**
 * Blood Bank analytics & compliance (Phase 3).
 *
 * Read-only roll-up: KPI strip (collection vs demand, wastage, TAT, retention),
 * a daily-collection trend, component/group distribution bars, request
 * breakdowns, the operational alerts panel (low stock / expiring / recall), and
 * eRaktKosh/NABH CSV export buttons. Polls alerts at 30 s.
 */

import { useQuery } from "@tanstack/react-query";
import { BarChart3, AlertTriangle, Clock, Recycle, Download, Bell } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/lib/hooks/useI18n";
import { bloodBankApi } from "@/lib/api";

const GROUP_ORDER = ["O+", "O-", "A+", "A-", "B+", "B-", "AB+", "AB-"];

function downloadCsv(text: string, name: string) {
  const blob = new Blob([text], { type: "text/csv" });
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  URL.revokeObjectURL(url);
}

function Bars({ data }: { data: { label: string; value: number }[] }) {
  const max = Math.max(1, ...data.map((d) => d.value));
  return (
    <div className="space-y-1.5">
      {data.map((d) => (
        <div key={d.label} className="flex items-center gap-2 text-xs">
          <span className="w-20 shrink-0 text-muted-foreground truncate">{d.label}</span>
          <div className="flex-1 h-4 rounded bg-muted overflow-hidden">
            <div className="h-full bg-red-500/70" style={{ width: `${(d.value / max) * 100}%` }} />
          </div>
          <span className="w-8 shrink-0 text-right tabular-nums">{d.value}</span>
        </div>
      ))}
    </div>
  );
}

export default function AnalyticsPage() {
  const { t } = useI18n();
  const m = t.bloodBank.analytics;

  const analytics = useQuery({
    queryKey: ["blood-bank", "analytics"],
    queryFn: () => bloodBankApi.analytics(30),
    refetchInterval: 30000,
  });
  const alerts = useQuery({
    queryKey: ["blood-bank", "alerts"],
    queryFn: () => bloodBankApi.alerts(),
    refetchInterval: 30000,
  });

  const a = analytics.data;
  const al = alerts.data;
  const componentLabel = (c: string) => (t.bloodBank.components as Record<string, string>)[c] ?? c;

  const onExport = async (report: "donors" | "stock" | "issues") => {
    const csv = await bloodBankApi.exportCsv(report);
    downloadCsv(csv, `blood_bank_${report}.csv`);
  };

  return (
    <div className="space-y-6 max-w-6xl">
      <div>
        <h1 className="text-2xl font-bold text-foreground">{m.title}</h1>
        <p className="text-sm text-muted-foreground mt-1">{m.subtitle}</p>
      </div>

      {/* KPI strip */}
      {analytics.isLoading ? (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          {[0, 1, 2, 3, 4, 5].map((i) => <Skeleton key={i} className="h-16 w-full" />)}
        </div>
      ) : a ? (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          <Kpi label={m.donations} value={a.donations_in_window} />
          <Kpi label={m.unitsIssued} value={a.units_issued} />
          <Kpi label={m.unitsRequested} value={a.units_requested} />
          <Kpi label={m.wastageRate} value={`${(a.wastage_rate * 100).toFixed(0)}%`} icon={Recycle} accent={a.wastage_rate > 0.1 ? "text-amber-600" : undefined} />
          <Kpi label={m.avgTat} value={`${a.avg_tat_hours}${m.hours}`} icon={Clock} />
          <Kpi label={m.retention} value={`${(a.retention_rate * 100).toFixed(0)}%`} />
        </div>
      ) : (
        <p className="text-sm text-destructive">{t.bloodBank.common.error}</p>
      )}

      {/* Alerts panel */}
      <Card className={al && (al.low_stock.length > 0 || al.expiring_count > 0) ? "border-amber-500/30" : undefined}>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <Bell className="h-4 w-4 text-amber-600" aria-hidden />
            {m.alerts}
          </CardTitle>
        </CardHeader>
        <CardContent>
          {!al ? (
            <Skeleton className="h-20 w-full" />
          ) : al.low_stock.length === 0 && al.expiring_count === 0 && al.recall_count === 0 ? (
            <p className="text-sm text-muted-foreground py-4 text-center">{m.noAlerts}</p>
          ) : (
            <div className="grid gap-4 sm:grid-cols-3">
              <div>
                <p className="text-xs font-medium text-muted-foreground mb-2 flex items-center gap-1.5">
                  <AlertTriangle className="h-3.5 w-3.5 text-amber-500" aria-hidden />{m.lowStock}
                </p>
                <div className="flex flex-wrap gap-1.5">
                  {al.low_stock.map((c) => (
                    <Badge key={c.blood_group} variant={c.available === 0 ? "destructive" : "warning"}>
                      {c.blood_group}: {c.available}
                    </Badge>
                  ))}
                </div>
              </div>
              <div>
                <p className="text-xs font-medium text-muted-foreground mb-2">{m.expiring} ({al.expiring_count})</p>
                <ul className="space-y-1 text-xs">
                  {al.expiring.slice(0, 5).map((u) => (
                    <li key={u.unit_number} className="flex justify-between gap-2">
                      <span className="font-mono text-muted-foreground">{u.unit_number}</span>
                      <span className="text-amber-600">{u.days_to_expiry} {m.daysLeft}</span>
                    </li>
                  ))}
                </ul>
              </div>
              <div>
                <p className="text-xs font-medium text-muted-foreground mb-2">{m.recall} ({al.recall_count})</p>
                <ul className="space-y-1 text-xs">
                  {al.recall_donors.slice(0, 5).map((d) => (
                    <li key={d.donor_code} className="flex justify-between gap-2">
                      <span className="text-foreground truncate">{d.full_name}</span>
                      <span className="text-muted-foreground">{d.blood_group ?? ""}</span>
                    </li>
                  ))}
                </ul>
              </div>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Trends + distributions */}
      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardHeader><CardTitle className="flex items-center gap-2 text-base"><BarChart3 className="h-4 w-4 text-red-600" aria-hidden />{m.collectionTrend}</CardTitle></CardHeader>
          <CardContent>
            {a && a.daily_collections.some((d) => d.count > 0) ? (
              <div className="flex items-end gap-0.5 h-28">
                {a.daily_collections.map((d) => {
                  const max = Math.max(1, ...a.daily_collections.map((x) => x.count));
                  return (
                    <div key={d.date} className="flex-1 bg-red-500/60 rounded-t" style={{ height: `${(d.count / max) * 100}%` }} title={`${d.date}: ${d.count}`} />
                  );
                })}
              </div>
            ) : (
              <p className="text-sm text-muted-foreground py-6 text-center">{m.noData}</p>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader><CardTitle className="text-base">{m.groupMix}</CardTitle></CardHeader>
          <CardContent>
            {a ? (
              <Bars data={GROUP_ORDER.map((g) => ({ label: g, value: a.group_distribution[g] ?? 0 }))} />
            ) : <Skeleton className="h-32 w-full" />}
          </CardContent>
        </Card>

        <Card>
          <CardHeader><CardTitle className="text-base">{m.componentMix}</CardTitle></CardHeader>
          <CardContent>
            {a && Object.keys(a.component_distribution).length > 0 ? (
              <Bars data={Object.entries(a.component_distribution).map(([k, v]) => ({ label: componentLabel(k), value: v }))} />
            ) : <p className="text-sm text-muted-foreground py-6 text-center">{m.noData}</p>}
          </CardContent>
        </Card>

        <Card>
          <CardHeader><CardTitle className="text-base">{m.requestStatus}</CardTitle></CardHeader>
          <CardContent>
            {a && Object.keys(a.requests_by_status).length > 0 ? (
              <Bars data={Object.entries(a.requests_by_status).map(([k, v]) => ({
                label: (t.bloodBank.requestStatus as Record<string, string>)[k] ?? k, value: v,
              }))} />
            ) : <p className="text-sm text-muted-foreground py-6 text-center">{m.noData}</p>}
          </CardContent>
        </Card>
      </div>

      {/* Exports */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base"><Download className="h-4 w-4 text-red-600" aria-hidden />{m.exports}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <p className="text-xs text-muted-foreground">{m.exportHint}</p>
          <div className="flex flex-wrap gap-2">
            <Button variant="outline" size="sm" onClick={() => onExport("donors")}><Download className="h-3.5 w-3.5 mr-1.5" aria-hidden />{m.exportDonors}</Button>
            <Button variant="outline" size="sm" onClick={() => onExport("stock")}><Download className="h-3.5 w-3.5 mr-1.5" aria-hidden />{m.exportStock}</Button>
            <Button variant="outline" size="sm" onClick={() => onExport("issues")}><Download className="h-3.5 w-3.5 mr-1.5" aria-hidden />{m.exportIssues}</Button>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}

function Kpi({ label, value, icon: Icon, accent }: { label: string; value: string | number; icon?: typeof Clock; accent?: string }) {
  return (
    <Card>
      <CardContent className="py-3">
        <p className={`text-2xl font-bold tabular-nums ${accent ?? "text-foreground"}`}>{value}</p>
        <p className="text-[11px] text-muted-foreground mt-0.5 flex items-center gap-1">
          {Icon && <Icon className="h-3 w-3" aria-hidden />}{label}
        </p>
      </CardContent>
    </Card>
  );
}
