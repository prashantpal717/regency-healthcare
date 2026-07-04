"use client";

/**
 * IPD command centre — house-wide KPI row (occupancy, census, EDD queues,
 * pending work) per docs/ipd-portal-design.md §3.1. The first real page in
 * this repo to use the `components/staff/kit.tsx` primitives.
 */

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { BedDouble, Brush, ClipboardPlus, DoorOpen, LayoutDashboard } from "lucide-react";

import { AdminGuard } from "@/components/layout/AdminGuard";
import { ipdPortalApi } from "@/lib/api";
import { useI18n } from "@/lib/hooks/useI18n";
import { StaffPageHeader, StatCard } from "@/components/staff/kit";
import { Card, CardContent } from "@/components/ui/card";

function IpdDashboardPage() {
  const { t } = useI18n();
  const d = t.ipd.dashboard;

  const { data, isLoading } = useQuery({
    queryKey: ["ipd", "dashboard"],
    queryFn: () => ipdPortalApi.dashboard(),
    refetchInterval: 30_000,
  });

  return (
    <>
      <StaffPageHeader eyebrow={t.ipd.eyebrow} title={d.title} subtitle={d.subtitle} accent="fuchsia" />

      <div className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4">
        <StatCard
          label={d.occupancy}
          value={data ? `${data.occupancy_pct}%` : "—"}
          icon={LayoutDashboard}
          accent="fuchsia"
          loading={isLoading}
          hero
        />
        <StatCard label={d.totalBeds} value={data?.total_beds ?? "—"} icon={BedDouble} accent="fuchsia" loading={isLoading} />
        <StatCard label={d.occupiedBeds} value={data?.occupied_beds ?? "—"} icon={BedDouble} accent="blue" loading={isLoading} />
        <StatCard label={d.vacantBeds} value={data?.vacant_beds ?? "—"} icon={BedDouble} accent="emerald" loading={isLoading} />
        <StatCard label={d.cleaningBeds} value={data?.cleaning_beds ?? "—"} icon={Brush} accent="amber" loading={isLoading} />
        <StatCard label={d.blockedBeds} value={data?.blocked_beds ?? "—"} icon={BedDouble} accent="rose" loading={isLoading} />
        <StatCard label={d.admissionsToday} value={data?.admissions_today ?? "—"} icon={ClipboardPlus} accent="fuchsia" loading={isLoading} />
        <StatCard label={d.dischargesToday} value={data?.expected_discharges_today ?? "—"} icon={DoorOpen} accent="indigo" loading={isLoading} />
        <StatCard label={d.dischargesTomorrow} value={data?.expected_discharges_tomorrow ?? "—"} icon={DoorOpen} accent="indigo" loading={isLoading} />
        <StatCard label={d.pendingRequests} value={data?.pending_admission_requests ?? "—"} icon={ClipboardPlus} accent="orange" loading={isLoading} />
        <StatCard label={d.pendingHousekeeping} value={data?.pending_housekeeping_tasks ?? "—"} icon={Brush} accent="amber" loading={isLoading} />
      </div>

      <Card className="mt-6">
        <CardContent className="p-5">
          <p className="mb-3 text-sm font-semibold text-muted-foreground">{d.quickLinks}</p>
          <div className="flex flex-wrap gap-3 text-sm">
            <Link href="/ipd/beds" className="text-fuchsia-600 hover:underline">{t.ipd.nav.beds}</Link>
            <Link href="/ipd/admissions" className="text-fuchsia-600 hover:underline">{t.ipd.nav.admissions}</Link>
            <Link href="/ipd/transfers" className="text-fuchsia-600 hover:underline">{t.ipd.nav.transfers}</Link>
            <Link href="/ipd/discharges" className="text-fuchsia-600 hover:underline">{t.ipd.nav.discharges}</Link>
            <Link href="/ipd/housekeeping" className="text-fuchsia-600 hover:underline">{t.ipd.nav.housekeeping}</Link>
          </div>
        </CardContent>
      </Card>
    </>
  );
}

export default function Page() {
  return (
    <AdminGuard allow={["ipd_coordinator", "admin", "front_desk", "nurse"]} portal="ipd">
      <IpdDashboardPage />
    </AdminGuard>
  );
}
