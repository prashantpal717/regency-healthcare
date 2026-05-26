"use client";

/**
 * Caregiver dashboard — lists every dependent the signed-in user manages.
 *
 * Fetched from ``GET /api/caregiver/dependents``. Each card shows the
 * dependent's name, age + relationship, a status pill (active / pending
 * / revoked / expired), and a "Open" button that drops the user into
 * the dependent's profile page.
 */

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { Plus, Users, ChevronRight, Loader2, AlertCircle, UserCog } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { caregiverApi, type DependentSummary } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";
import { PortalPageHero } from "@/components/patient/PortalPageHero";
import { cn } from "@/lib/utils";


export default function CaregiverDependentsPage() {
  const { t } = useI18n();
  const { data: dependents, isLoading } = useQuery({
    queryKey: ["caregiver", "dependents"],
    queryFn: caregiverApi.listDependents,
    staleTime: 60_000,
  });

  return (
    <div className="space-y-6">
      <PortalPageHero
        title={t.portal.caregiver.title}
        subtitle={t.portal.caregiver.subtitle}
      />

      {/* Add CTA */}
      <div className="flex justify-end">
        <Button asChild size="lg" className="bg-gradient-to-br from-cyan-500 to-violet-600 hover:from-cyan-600 hover:to-violet-700 shadow-lg shadow-cyan-500/25">
          <Link href="/portal/caregiver/dependents/add">
            <Plus className="h-4 w-4 mr-1.5" aria-hidden />
            {t.portal.caregiver.addCta}
          </Link>
        </Button>
      </div>

      {isLoading ? (
        <div className="flex justify-center py-12">
          <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" aria-hidden />
        </div>
      ) : !dependents || dependents.length === 0 ? (
        <EmptyState />
      ) : (
        <div className="grid gap-3 md:grid-cols-2">
          {dependents.map((d) => <DependentCard key={d.patient_id} dependent={d} />)}
        </div>
      )}
    </div>
  );
}


function EmptyState() {
  const { t } = useI18n();
  return (
    <Card className="bg-gradient-to-br from-cyan-50/60 via-white to-violet-50/60 dark:from-cyan-950/20 dark:to-violet-950/20 border-cyan-200/50">
      <CardContent className="py-16 text-center">
        <div className="h-16 w-16 rounded-full bg-cyan-500/15 flex items-center justify-center mx-auto mb-4">
          <Users className="h-7 w-7 text-cyan-600" aria-hidden />
        </div>
        <h3 className="text-lg font-bold mb-1.5">{t.portal.caregiver.emptyTitle}</h3>
        <p className="text-sm text-muted-foreground max-w-md mx-auto mb-5">
          {t.portal.caregiver.emptyBody}
        </p>
        <Button asChild size="lg" className="bg-gradient-to-br from-cyan-500 to-violet-600 hover:from-cyan-600 hover:to-violet-700">
          <Link href="/portal/caregiver/dependents/add">
            <Plus className="h-4 w-4 mr-1.5" aria-hidden />
            {t.portal.caregiver.addCta}
          </Link>
        </Button>
      </CardContent>
    </Card>
  );
}


function DependentCard({ dependent }: { dependent: DependentSummary }) {
  const { t } = useI18n();
  const statusTheme = {
    active:          { label: t.portal.caregiver.cardManaging, ring: "ring-emerald-500/30", bg: "bg-emerald-500/10", fg: "text-emerald-700" },
    pending_consent: { label: t.portal.caregiver.cardPending,  ring: "ring-amber-500/30",   bg: "bg-amber-500/10",   fg: "text-amber-700"   },
    revoked:         { label: t.portal.caregiver.cardRevoked,  ring: "ring-rose-500/30",    bg: "bg-rose-500/10",    fg: "text-rose-700"    },
    expired:         { label: t.portal.caregiver.cardExpired,  ring: "ring-muted-foreground/30", bg: "bg-muted",     fg: "text-muted-foreground" },
    suspended:       { label: t.portal.caregiver.cardPending,  ring: "ring-amber-500/30",   bg: "bg-amber-500/10",   fg: "text-amber-700"   },
    pending_review:  { label: t.portal.caregiver.cardPending,  ring: "ring-amber-500/30",   bg: "bg-amber-500/10",   fg: "text-amber-700"   },
  }[dependent.status];

  return (
    <Card className={cn("transition-all hover:-translate-y-0.5 hover:shadow-lg hover:ring-2 hover:ring-cyan-500/30")}>
      <CardContent className="p-4 flex items-center gap-3">
        <div className="h-12 w-12 rounded-xl bg-gradient-to-br from-amber-500/20 to-orange-500/20 text-amber-800 flex items-center justify-center font-bold shrink-0 ring-1 ring-amber-500/30">
          {dependent.photo_initials ?? dependent.full_name.charAt(0).toUpperCase()}
        </div>
        <div className="min-w-0 flex-1">
          <p className="text-sm font-bold truncate">{dependent.full_name}</p>
          <div className="flex items-center gap-1.5 mt-1">
            {dependent.age != null && (
              <span className="text-[11px] text-muted-foreground">
                {t.portal.caregiver.cardAge} {dependent.age}
              </span>
            )}
            <span className="text-muted-foreground/40">·</span>
            <span className="text-[11px] text-muted-foreground capitalize truncate">
              {t.portal.caregiver.relationship[dependent.relationship_type]}
            </span>
          </div>
          <span className={cn(
            "inline-flex items-center gap-1 rounded-full px-1.5 py-0 text-[9px] font-bold uppercase tracking-wider mt-1.5 ring-1",
            statusTheme.bg, statusTheme.fg, statusTheme.ring,
          )}>
            <UserCog className="h-2 w-2" aria-hidden />
            {statusTheme.label}
          </span>
        </div>
        <Button asChild size="sm" variant="ghost" className="shrink-0">
          <Link href={`/portal/caregiver/dependents/${dependent.patient_id}`}>
            <span className="text-[11px]">{t.portal.caregiver.open}</span>
            <ChevronRight className="h-3.5 w-3.5 ml-0.5" aria-hidden />
          </Link>
        </Button>
      </CardContent>
    </Card>
  );
}
