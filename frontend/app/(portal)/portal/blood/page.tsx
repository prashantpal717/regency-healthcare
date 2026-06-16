"use client";

/**
 * Patient portal — Blood Bank (Phase 3b).
 *
 * Shows the patient's donor card (if they're a linked donor) and the blood
 * requests raised for them, with issue progress. Caregiver-aware: queries key
 * on `acting ?? "self"` and the API client sends `X-Acting-For` so a caregiver
 * sees the dependent's data.
 */

import { useQuery } from "@tanstack/react-query";
import { Droplet, ClipboardList, CheckCircle2, Clock } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { PortalPageHero } from "@/components/patient/PortalPageHero";
import { PortalEmptyState } from "@/components/patient/PortalEmptyState";
import { useRequireAuth } from "@/lib/hooks/useRequireAuth";
import { useI18n } from "@/lib/hooks/useI18n";
import { useAppStore } from "@/lib/store";
import { bloodBankApi } from "@/lib/api";
import { requestStatusVariant } from "@/lib/blood-bank/bloodBankStatus";
import { formatDate } from "@/lib/utils/format";

export default function PortalBloodPage() {
  const { isAuthenticated } = useRequireAuth();
  const { t } = useI18n();
  const m = t.portal.blood;
  const acting = useAppStore((s) => s.activeDependentId);

  const card = useQuery({
    queryKey: ["portal", "blood", "card", acting ?? "self"],
    queryFn: () => bloodBankApi.myDonorCard(),
    enabled: isAuthenticated,
  });
  const requests = useQuery({
    queryKey: ["portal", "blood", "requests", acting ?? "self"],
    queryFn: () => bloodBankApi.myBloodRequests(),
    enabled: isAuthenticated,
  });

  if (!isAuthenticated) return null;

  const componentLabel = (c: string) => (t.bloodBank.components as Record<string, string>)[c] ?? c;
  const statusLabel = (s: string) => (t.bloodBank.requestStatus as Record<string, string>)[s] ?? s;

  return (
    <div className="space-y-6">
      <PortalPageHero title={m.title} subtitle={m.subtitle} />

      {/* Donor card */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <Droplet className="h-4 w-4 text-red-600" aria-hidden />
            {m.donorCard}
          </CardTitle>
        </CardHeader>
        <CardContent>
          {card.isLoading ? (
            <Skeleton className="h-20 w-full" />
          ) : !card.data?.is_donor ? (
            <p className="text-sm text-muted-foreground">{m.notDonor}</p>
          ) : (
            <div className="space-y-3">
              <div className="flex items-center gap-3">
                <span className="font-mono text-xs text-muted-foreground">{card.data.donor_code}</span>
                {card.data.blood_group && <Badge variant="destructive">{card.data.blood_group}</Badge>}
                {card.data.eligible ? (
                  <span className="flex items-center gap-1 text-xs text-emerald-600"><CheckCircle2 className="h-3.5 w-3.5" aria-hidden />{m.eligible}</span>
                ) : (
                  <span className="flex items-center gap-1 text-xs text-amber-600"><Clock className="h-3.5 w-3.5" aria-hidden />{m.notEligible}</span>
                )}
              </div>
              <dl className="grid grid-cols-2 gap-x-6 gap-y-2 text-sm sm:grid-cols-3">
                <div>
                  <dt className="text-xs text-muted-foreground">{m.donations}</dt>
                  <dd className="font-medium text-foreground">{card.data.total_donations ?? 0}</dd>
                </div>
                <div>
                  <dt className="text-xs text-muted-foreground">{m.lastDonation}</dt>
                  <dd className="font-medium text-foreground">{card.data.last_donation_date ? formatDate(card.data.last_donation_date) : "—"}</dd>
                </div>
                {!card.data.eligible && card.data.next_eligible_date && (
                  <div>
                    <dt className="text-xs text-muted-foreground">{m.nextEligible}</dt>
                    <dd className="font-medium text-foreground">{formatDate(card.data.next_eligible_date)}</dd>
                  </div>
                )}
              </dl>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Requests */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <ClipboardList className="h-4 w-4 text-red-600" aria-hidden />
            {m.requests}
          </CardTitle>
        </CardHeader>
        <CardContent>
          {requests.isLoading ? (
            <Skeleton className="h-16 w-full" />
          ) : !requests.data || requests.data.length === 0 ? (
            <PortalEmptyState icon={ClipboardList} title={m.noRequests} iconColor="text-red-500" />
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-xs text-muted-foreground border-b">
                    <th className="py-2 pr-3 font-medium">{m.request}</th>
                    <th className="py-2 pr-3 font-medium">{t.bloodBank.donations.group}</th>
                    <th className="py-2 pr-3 font-medium">{m.issued}</th>
                    <th className="py-2 pr-3 font-medium" aria-label="status" />
                    <th className="py-2 font-medium">{m.raised}</th>
                  </tr>
                </thead>
                <tbody>
                  {requests.data.map((r) => (
                    <tr key={r.request_code} className="border-b last:border-0">
                      <td className="py-2.5 pr-3">
                        <span className="font-mono text-xs text-muted-foreground">{r.request_code}</span>
                        <span className="ml-2 text-foreground">{componentLabel(r.component_type)}</span>
                      </td>
                      <td className="py-2.5 pr-3"><Badge variant="destructive">{r.blood_group}</Badge></td>
                      <td className="py-2.5 pr-3 tabular-nums">{r.units_issued}/{r.units_required}</td>
                      <td className="py-2.5 pr-3"><Badge variant={requestStatusVariant(r.status)}>{statusLabel(r.status)}</Badge></td>
                      <td className="py-2.5 text-xs text-muted-foreground">{r.created_at ? formatDate(r.created_at) : "—"}</td>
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
