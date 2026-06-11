"use client";

/**
 * Donations worklist + record-collection form (Phase 1).
 *
 * Polls the donation list every 5 s. The record form takes a donor (pre-filled
 * when arriving from a donor's eligibility card via `?donor=&name=`, otherwise
 * picked via a live donor search) plus the pre-donation vitals snapshot. The
 * backend re-checks eligibility before accepting the collection.
 */

import { Suspense, useState } from "react";
import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { HeartPulse, Plus, Search } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/lib/hooks/useI18n";
import { bloodBankApi, type ApiError } from "@/lib/api";
import { toast } from "@/lib/hooks/useToast";
import { screeningStatusVariant } from "@/lib/blood-bank/bloodBankStatus";
import { formatDateTime } from "@/lib/utils/format";

export default function DonationsPage() {
  return (
    <Suspense fallback={null}>
      <DonationsInner />
    </Suspense>
  );
}

function DonationsInner() {
  const { t } = useI18n();
  const m = t.bloodBank.donations;
  const qc = useQueryClient();
  const search = useSearchParams();
  const preDonor = search.get("donor");
  const preName = search.get("name");

  const [showForm, setShowForm] = useState(!!preDonor);

  const donations = useQuery({
    queryKey: ["blood-bank", "donations"],
    queryFn: () => bloodBankApi.listDonations({ size: 100 }),
    refetchInterval: 5000,
  });

  const statusLabel = (s: string) => (t.bloodBank.donationStatus as Record<string, string>)[s] ?? s;
  const screeningLabel = (s: string) => (t.bloodBank.screeningStatus as Record<string, string>)[s] ?? s;

  return (
    <div className="space-y-6 max-w-5xl">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-foreground">{m.title}</h1>
          <p className="text-sm text-muted-foreground mt-1">{m.subtitle}</p>
        </div>
        <Button onClick={() => setShowForm((v) => !v)} className="shrink-0">
          <Plus className="h-4 w-4 mr-1.5" aria-hidden />
          {m.record}
        </Button>
      </div>

      {showForm && (
        <RecordDonationForm
          preDonorId={preDonor}
          preDonorName={preName}
          onDone={() => { setShowForm(false); qc.invalidateQueries({ queryKey: ["blood-bank", "donations"] }); }}
        />
      )}

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <HeartPulse className="h-4 w-4 text-red-600" aria-hidden />
            {m.title}
          </CardTitle>
        </CardHeader>
        <CardContent>
          {donations.isLoading ? (
            <div className="space-y-2">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-12 w-full" />)}</div>
          ) : donations.isError ? (
            <p className="text-sm text-destructive">{t.bloodBank.common.error}</p>
          ) : !donations.data || donations.data.length === 0 ? (
            <p className="text-sm text-muted-foreground py-6 text-center">{m.empty}</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-xs text-muted-foreground border-b">
                    <th className="py-2 pr-3 font-medium">{m.code}</th>
                    <th className="py-2 pr-3 font-medium">{m.donor}</th>
                    <th className="py-2 pr-3 font-medium">{m.group}</th>
                    <th className="py-2 pr-3 font-medium">{m.date}</th>
                    <th className="py-2 pr-3 font-medium" aria-label="status" />
                    <th className="py-2 pr-3 font-medium">{m.screening}</th>
                    <th className="py-2 pr-3 font-medium">{m.units}</th>
                    <th className="py-2 font-medium text-right">{m.open}</th>
                  </tr>
                </thead>
                <tbody>
                  {donations.data.map((d) => (
                    <tr key={d.id} className="border-b last:border-0 hover:bg-accent/40">
                      <td className="py-2.5 pr-3 font-mono text-xs text-muted-foreground">{d.donation_code}</td>
                      <td className="py-2.5 pr-3 font-medium text-foreground">{d.donor_name ?? "—"}</td>
                      <td className="py-2.5 pr-3">
                        {d.blood_group ? <Badge variant="destructive">{d.blood_group}</Badge> : "—"}
                      </td>
                      <td className="py-2.5 pr-3 text-xs text-muted-foreground">{formatDateTime(d.donation_date)}</td>
                      <td className="py-2.5 pr-3">
                        <Badge variant={screeningStatusVariant(d.status)}>{statusLabel(d.status)}</Badge>
                      </td>
                      <td className="py-2.5 pr-3">
                        {d.screening_status ? (
                          <Badge variant={screeningStatusVariant(d.screening_status)}>{screeningLabel(d.screening_status)}</Badge>
                        ) : "—"}
                      </td>
                      <td className="py-2.5 pr-3 tabular-nums">{d.unit_count}</td>
                      <td className="py-2.5 text-right">
                        <Button asChild variant="outline" size="sm">
                          <Link href={`/blood-bank/donations/${d.id}`}>{m.open}</Link>
                        </Button>
                      </td>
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

function RecordDonationForm({
  preDonorId,
  preDonorName,
  onDone,
}: {
  preDonorId: string | null;
  preDonorName: string | null;
  onDone: () => void;
}) {
  const { t } = useI18n();
  const m = t.bloodBank.donations;

  const [donorId, setDonorId] = useState<string | null>(preDonorId);
  const [donorName, setDonorName] = useState<string>(preDonorName ?? "");
  const [donorQuery, setDonorQuery] = useState("");
  const [hb, setHb] = useState("");
  const [sys, setSys] = useState("");
  const [dia, setDia] = useState("");
  const [pulse, setPulse] = useState("");
  const [volume, setVolume] = useState("450");

  const matches = useQuery({
    queryKey: ["blood-bank", "donor-search", donorQuery],
    queryFn: () => bloodBankApi.listDonors({ q: donorQuery, status: "active", size: 8 }),
    enabled: !donorId && donorQuery.trim().length >= 2,
  });

  const record = useMutation({
    mutationFn: () =>
      bloodBankApi.recordDonation({
        donor_id: donorId as string,
        hemoglobin: hb ? Number(hb) : undefined,
        bp_systolic: sys ? Number(sys) : undefined,
        bp_diastolic: dia ? Number(dia) : undefined,
        pulse: pulse ? Number(pulse) : undefined,
        volume_ml: volume ? Number(volume) : undefined,
      }),
    onSuccess: () => {
      toast({ title: m.recorded });
      onDone();
    },
    onError: (e: unknown) =>
      toast({ title: t.bloodBank.common.error, description: (e as ApiError)?.message, variant: "destructive" }),
  });

  return (
    <Card className="border-red-500/30">
      <CardHeader>
        <CardTitle className="text-base">{m.recordTitle}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        {/* Donor selection */}
        <div>
          <label className="text-xs text-muted-foreground">{m.selectDonor}</label>
          {donorId ? (
            <div className="mt-1 flex items-center gap-2">
              <Badge variant="destructive">{donorName || donorId}</Badge>
              <Button variant="ghost" size="sm" onClick={() => { setDonorId(null); setDonorName(""); }}>
                {t.bloodBank.common.cancel}
              </Button>
            </div>
          ) : (
            <div className="relative mt-1">
              <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" aria-hidden />
              <Input
                value={donorQuery}
                onChange={(e) => setDonorQuery(e.target.value)}
                placeholder={t.bloodBank.donors.searchPlaceholder}
                className="pl-8"
              />
              {matches.data && matches.data.length > 0 && (
                <div className="mt-1 rounded-md border bg-card shadow-sm">
                  {matches.data.map((d) => (
                    <button
                      key={d.id}
                      type="button"
                      onClick={() => { setDonorId(d.id); setDonorName(d.full_name); }}
                      className="flex w-full items-center justify-between px-3 py-2 text-left text-sm hover:bg-accent"
                    >
                      <span className="font-medium">{d.full_name}</span>
                      <span className="text-xs text-muted-foreground">{d.donor_code} · {d.blood_group ?? "—"}</span>
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>

        {/* Vitals */}
        <div>
          <p className="text-xs font-medium text-muted-foreground mb-2">{m.vitals}</p>
          <div className="grid gap-3 sm:grid-cols-3">
            <LabeledInput label={m.hemoglobin} value={hb} onChange={setHb} />
            <LabeledInput label={m.systolic} value={sys} onChange={setSys} />
            <LabeledInput label={m.diastolic} value={dia} onChange={setDia} />
            <LabeledInput label={m.pulse} value={pulse} onChange={setPulse} />
            <LabeledInput label={m.volume} value={volume} onChange={setVolume} />
          </div>
        </div>

        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onDone}>{t.bloodBank.common.cancel}</Button>
          <Button disabled={!donorId || record.isPending} onClick={() => record.mutate()}>
            {m.record}
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}

function LabeledInput({ label, value, onChange }: { label: string; value: string; onChange: (v: string) => void }) {
  return (
    <div>
      <label className="text-xs text-muted-foreground">{label}</label>
      <Input value={value} onChange={(e) => onChange(e.target.value)} className="mt-1" inputMode="decimal" />
    </div>
  );
}
