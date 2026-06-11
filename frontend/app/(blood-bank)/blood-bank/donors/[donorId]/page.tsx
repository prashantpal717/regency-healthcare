"use client";

/**
 * Donor detail — profile, eligibility verdict, and deferral controls (Phase 1).
 *
 * The eligibility card reflects the server-computed verdict (interval, weight,
 * age, deferral). Officers can defer / reinstate a donor (NABH deferral
 * register). When eligible, a quick link starts a donation with the donor
 * pre-selected on the donations page.
 */

import { useState } from "react";
import Link from "next/link";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, CheckCircle2, XCircle, HeartPulse } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/lib/hooks/useI18n";
import { bloodBankApi, type ApiError } from "@/lib/api";
import { toast } from "@/lib/hooks/useToast";
import { donorStatusVariant } from "@/lib/blood-bank/bloodBankStatus";
import { formatDate } from "@/lib/utils/format";

export default function DonorDetailPage({ params }: { params: { donorId: string } }) {
  const { donorId } = params;
  const { t } = useI18n();
  const m = t.bloodBank.donors;
  const qc = useQueryClient();
  const [showDefer, setShowDefer] = useState(false);

  const donor = useQuery({
    queryKey: ["blood-bank", "donor", donorId],
    queryFn: () => bloodBankApi.getDonor(donorId),
  });

  const reinstate = useMutation({
    mutationFn: () => bloodBankApi.deferDonor(donorId, { action: "reinstate" }),
    onSuccess: () => {
      toast({ title: m.reinstated });
      qc.invalidateQueries({ queryKey: ["blood-bank", "donor", donorId] });
    },
    onError: (e: unknown) =>
      toast({ title: t.bloodBank.common.error, description: (e as ApiError)?.message, variant: "destructive" }),
  });

  const statusLabel = (s: string) => (t.bloodBank.donorStatus as Record<string, string>)[s] ?? s;

  if (donor.isLoading) return <Skeleton className="h-64 w-full max-w-3xl" />;
  if (donor.isError || !donor.data) return <p className="text-sm text-destructive">{t.bloodBank.common.error}</p>;

  const d = donor.data;
  const elig = d.eligibility;

  return (
    <div className="space-y-6 max-w-3xl">
      <Link href="/blood-bank/donors" className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeft className="h-4 w-4" aria-hidden />
        {t.bloodBank.common.back}
      </Link>

      <div className="flex items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-foreground flex items-center gap-2">
            {d.full_name}
            {d.blood_group && <Badge variant="destructive">{d.blood_group}</Badge>}
          </h1>
          <p className="text-sm text-muted-foreground mt-1 font-mono">{d.donor_code}</p>
        </div>
        <Badge variant={donorStatusVariant(d.status)}>{statusLabel(d.status)}</Badge>
      </div>

      {/* Eligibility */}
      <Card className={elig?.eligible ? "border-emerald-500/30" : "border-amber-500/30"}>
        <CardHeader>
          <CardTitle className="text-base">{m.eligibility}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          {elig?.eligible ? (
            <p className="flex items-center gap-2 text-sm font-medium text-emerald-600">
              <CheckCircle2 className="h-4 w-4" aria-hidden />
              {m.eligible}
            </p>
          ) : (
            <div className="space-y-1.5">
              <p className="flex items-center gap-2 text-sm font-medium text-amber-600">
                <XCircle className="h-4 w-4" aria-hidden />
                {m.notEligible}
              </p>
              <ul className="list-disc pl-6 text-xs text-muted-foreground">
                {elig?.reasons.map((r, i) => <li key={i}>{r}</li>)}
              </ul>
              {elig?.next_eligible_date && (
                <p className="text-xs text-muted-foreground">
                  {m.nextEligible}: <span className="font-medium">{formatDate(elig.next_eligible_date)}</span>
                </p>
              )}
            </div>
          )}
          {elig?.eligible && (
            <Button asChild size="sm">
              <Link href={`/blood-bank/donations?donor=${d.id}&name=${encodeURIComponent(d.full_name)}`}>
                <HeartPulse className="h-4 w-4 mr-1.5" aria-hidden />
                {t.bloodBank.donations.record}
              </Link>
            </Button>
          )}
        </CardContent>
      </Card>

      {/* Profile */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">{m.profile}</CardTitle>
        </CardHeader>
        <CardContent>
          <dl className="grid grid-cols-2 gap-x-6 gap-y-3 text-sm sm:grid-cols-3">
            <Field label={m.gender} value={d.gender ? (t.bloodBank.gender as Record<string, string>)[d.gender] ?? d.gender : "—"} />
            <Field label={m.mobile} value={d.mobile ?? "—"} />
            <Field label={m.weight} value={d.weight_kg ? String(d.weight_kg) : "—"} />
            <Field label={m.city} value={d.city ?? "—"} />
            <Field label={m.donations} value={String(d.total_donations)} />
            <Field label={m.lastDonation} value={d.last_donation_date ? formatDate(d.last_donation_date) : m.none} />
          </dl>
        </CardContent>
      </Card>

      {/* Deferral controls */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">{m.defer}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          {d.status === "deferred" || d.status === "blacklisted" ? (
            <>
              {d.deferral_reason && (
                <p className="text-sm text-muted-foreground">
                  {m.deferReason}: <span className="text-foreground">{d.deferral_reason}</span>
                  {d.deferred_until && <> · {m.deferUntil} {formatDate(d.deferred_until)}</>}
                </p>
              )}
              <Button variant="outline" size="sm" disabled={reinstate.isPending} onClick={() => reinstate.mutate()}>
                {m.reinstate}
              </Button>
            </>
          ) : showDefer ? (
            <DeferForm donorId={donorId} onDone={() => { setShowDefer(false); qc.invalidateQueries({ queryKey: ["blood-bank", "donor", donorId] }); }} />
          ) : (
            <Button variant="outline" size="sm" onClick={() => setShowDefer(true)}>{m.defer}</Button>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

function Field({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="font-medium text-foreground">{value}</dd>
    </div>
  );
}

function DeferForm({ donorId, onDone }: { donorId: string; onDone: () => void }) {
  const { t } = useI18n();
  const m = t.bloodBank.donors;
  const [deferralType, setDeferralType] = useState<"temporary" | "permanent">("temporary");
  const [reason, setReason] = useState("");
  const [until, setUntil] = useState("");

  const defer = useMutation({
    mutationFn: () =>
      bloodBankApi.deferDonor(donorId, {
        action: "defer",
        deferral_type: deferralType,
        reason: reason.trim() || undefined,
        deferred_until: deferralType === "temporary" ? until || undefined : undefined,
      }),
    onSuccess: () => {
      toast({ title: m.deferred });
      onDone();
    },
    onError: (e: unknown) =>
      toast({ title: t.bloodBank.common.error, description: (e as ApiError)?.message, variant: "destructive" }),
  });

  const canSubmit = deferralType === "permanent" || !!until;

  return (
    <div className="space-y-3">
      <div className="grid gap-3 sm:grid-cols-3">
        <div>
          <label className="text-xs text-muted-foreground">{m.deferType}</label>
          <select
            value={deferralType}
            onChange={(e) => setDeferralType(e.target.value as "temporary" | "permanent")}
            className="mt-1 h-10 w-full rounded-md border bg-background px-3 text-sm"
          >
            <option value="temporary">{m.temporary}</option>
            <option value="permanent">{m.permanent}</option>
          </select>
        </div>
        {deferralType === "temporary" && (
          <div>
            <label className="text-xs text-muted-foreground">{m.deferUntil}</label>
            <Input type="date" value={until} onChange={(e) => setUntil(e.target.value)} className="mt-1" />
          </div>
        )}
        <div className="sm:col-span-1">
          <label className="text-xs text-muted-foreground">{m.deferReason}</label>
          <Input value={reason} onChange={(e) => setReason(e.target.value)} className="mt-1" />
        </div>
      </div>
      <div className="flex justify-end gap-2">
        <Button variant="ghost" size="sm" onClick={onDone}>{t.bloodBank.common.cancel}</Button>
        <Button variant="destructive" size="sm" disabled={!canSubmit || defer.isPending} onClick={() => defer.mutate()}>
          {m.defer}
        </Button>
      </div>
    </div>
  );
}
