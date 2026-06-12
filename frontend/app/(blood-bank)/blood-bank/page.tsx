"use client";

/**
 * Blood Bank dashboard — the portal landing page (Phase 1).
 *
 * Polls the metrics endpoint every 5 s (admin-portal live-queue convention)
 * and renders a KPI strip, available-stock-by-group chips, the
 * component × group stock grid, and quick links into the donor registry +
 * donation worklist + screening review queue.
 */

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { Droplet, Users, HeartPulse, ShieldCheck, ClipboardList, ArrowRight, AlertTriangle } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/lib/hooks/useI18n";
import { bloodBankApi } from "@/lib/api";

const GROUP_ORDER = ["O+", "O-", "A+", "A-", "B+", "B-", "AB+", "AB-"];

export default function BloodBankDashboardPage() {
  const { t } = useI18n();
  const m = t.bloodBank.dashboard;

  const metrics = useQuery({
    queryKey: ["blood-bank", "metrics"],
    queryFn: () => bloodBankApi.metrics(),
    refetchInterval: 5000,
  });

  const data = metrics.data;
  const componentLabel = (c: string) => (t.bloodBank.components as Record<string, string>)[c] ?? c;

  return (
    <div className="space-y-6 max-w-6xl">
      <div>
        <h1 className="text-2xl font-bold text-foreground">{m.title}</h1>
        <p className="text-sm text-muted-foreground mt-1">{m.subtitle}</p>
      </div>

      {/* KPI strip */}
      {metrics.isLoading ? (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          {[0, 1, 2, 3, 4, 5].map((i) => (
            <Skeleton key={i} className="h-16 w-full" />
          ))}
        </div>
      ) : data ? (
        <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6">
          {([
            ["availableUnits", data.available_units, "text-red-600"],
            ["expiringSoon", data.expiring_soon, data.expiring_soon > 0 ? "text-amber-600" : "text-foreground"],
            ["pendingScreening", data.pending_screening, data.pending_screening > 0 ? "text-amber-600" : "text-foreground"],
            ["openRequests", data.open_requests, data.open_requests > 0 ? "text-amber-600" : "text-foreground"],
            ["activeDonors", data.active_donors, "text-foreground"],
            ["donationsToday", data.donations_today, "text-foreground"],
          ] as const).map(([key, value, color]) => (
            <Card key={key}>
              <CardContent className="py-3">
                <p className={`text-2xl font-bold tabular-nums ${color}`}>{value}</p>
                <p className="text-[11px] text-muted-foreground mt-0.5">{m[key]}</p>
              </CardContent>
            </Card>
          ))}
        </div>
      ) : (
        <p className="text-sm text-destructive">{t.bloodBank.common.error}</p>
      )}

      {/* Quick links */}
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        <QuickLink href="/blood-bank/donors" icon={Users} label={t.bloodBank.nav.donors} sub={m.registerDonor} />
        <QuickLink href="/blood-bank/donations" icon={HeartPulse} label={t.bloodBank.nav.donations} sub={m.recordDonation} />
        <QuickLink
          href="/blood-bank/screening"
          icon={ShieldCheck}
          label={m.reviewQueue}
          badge={data?.pending_screening}
        />
        <QuickLink
          href="/blood-bank/requests"
          icon={ClipboardList}
          label={m.requestQueue}
          badge={data?.open_requests}
        />
      </div>

      {/* Available stock by blood group */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <Droplet className="h-4 w-4 text-red-600" aria-hidden />
            {m.stockByGroup}
          </CardTitle>
        </CardHeader>
        <CardContent>
          {data ? (
            <div className="grid grid-cols-4 gap-3 sm:grid-cols-8">
              {GROUP_ORDER.map((g) => {
                const count = data.by_group[g] ?? 0;
                const low = count === 0;
                return (
                  <div
                    key={g}
                    className="rounded-lg border bg-card px-2 py-3 text-center"
                  >
                    <p className="text-sm font-bold text-red-600">{g}</p>
                    <p className={`mt-1 text-xl font-bold tabular-nums ${low ? "text-muted-foreground" : "text-foreground"}`}>
                      {count}
                    </p>
                    {low && (
                      <AlertTriangle className="mx-auto mt-1 h-3 w-3 text-amber-500" aria-hidden />
                    )}
                  </div>
                );
              })}
            </div>
          ) : (
            <Skeleton className="h-20 w-full" />
          )}
        </CardContent>
      </Card>

      {/* Component × group grid */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">{m.stockGrid}</CardTitle>
        </CardHeader>
        <CardContent>
          {!data || data.stock_grid.length === 0 ? (
            <p className="text-sm text-muted-foreground py-6 text-center">{m.noStock}</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-xs text-muted-foreground border-b">
                    <th className="py-2 pr-3 font-medium">{m.component}</th>
                    <th className="py-2 pr-3 font-medium">{m.group}</th>
                    <th className="py-2 font-medium text-right">{t.bloodBank.dashboard.availableUnits}</th>
                  </tr>
                </thead>
                <tbody>
                  {data.stock_grid.map((cell, i) => (
                    <tr key={`${cell.component_type}-${cell.blood_group}-${i}`} className="border-b last:border-0">
                      <td className="py-2 pr-3 text-foreground">{componentLabel(cell.component_type)}</td>
                      <td className="py-2 pr-3">
                        <Badge variant="destructive">{cell.blood_group}</Badge>
                      </td>
                      <td className="py-2 text-right font-medium tabular-nums">{cell.available}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

function QuickLink({
  href,
  icon: Icon,
  label,
  sub,
  badge,
}: {
  href: string;
  icon: typeof Users;
  label: string;
  sub?: string;
  badge?: number;
}) {
  return (
    <Link href={href} className="block">
      <Card className="hover:border-red-500/40 transition-colors">
        <CardContent className="flex items-center gap-3 py-4">
          <div className="h-10 w-10 rounded-lg bg-red-500/10 flex items-center justify-center">
            <Icon className="h-5 w-5 text-red-600" aria-hidden />
          </div>
          <div className="flex-1 min-w-0">
            <p className="text-sm font-medium text-foreground">{label}</p>
            {sub && <p className="text-xs text-muted-foreground">{sub}</p>}
          </div>
          {typeof badge === "number" && badge > 0 ? (
            <Badge variant="warning">{badge}</Badge>
          ) : (
            <ArrowRight className="h-4 w-4 text-muted-foreground" aria-hidden />
          )}
        </CardContent>
      </Card>
    </Link>
  );
}
