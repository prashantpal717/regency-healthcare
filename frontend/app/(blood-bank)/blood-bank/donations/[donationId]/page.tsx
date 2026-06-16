"use client";

/**
 * Donation detail — component separation + TTI/typing result entry (Phase 1).
 *
 * Technician surface: split the bag into components, then enter the
 * confirmatory ABO group and the five mandatory TTI markers. Entered results
 * sit in `entered` status awaiting the officer's HITL review (on the Screening
 * page) — units are never auto-released here.
 */

import { useState } from "react";
import Link from "next/link";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, FlaskConical, Layers, ShieldCheck } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/lib/hooks/useI18n";
import {
  bloodBankApi,
  type ApiError,
  type BloodGroup,
  type ComponentTypeValue,
  type ScreeningMarker,
} from "@/lib/api";
import { toast } from "@/lib/hooks/useToast";
import { screeningStatusVariant, unitStatusVariant } from "@/lib/blood-bank/bloodBankStatus";
import { formatDate, formatDateTime } from "@/lib/utils/format";

const COMPONENTS: ComponentTypeValue[] = ["prbc", "ffp", "platelet", "cryoprecipitate", "whole_blood", "prp"];
const GROUPS: BloodGroup[] = ["O+", "O-", "A+", "A-", "B+", "B-", "AB+", "AB-"];
const MARKERS = ["hiv", "hbsag", "hcv", "syphilis", "malaria"] as const;

export default function DonationDetailPage({ params }: { params: { donationId: string } }) {
  const { donationId } = params;
  const { t } = useI18n();
  const tb = t.bloodBank;
  const qc = useQueryClient();

  const donation = useQuery({
    queryKey: ["blood-bank", "donation", donationId],
    queryFn: () => bloodBankApi.getDonation(donationId),
  });

  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ["blood-bank", "donation", donationId] });
    qc.invalidateQueries({ queryKey: ["blood-bank", "donations"] });
    qc.invalidateQueries({ queryKey: ["blood-bank", "metrics"] });
  };

  if (donation.isLoading) return <Skeleton className="h-64 w-full max-w-3xl" />;
  if (donation.isError || !donation.data) return <p className="text-sm text-destructive">{tb.common.error}</p>;

  const d = donation.data;
  const componentLabel = (c: string) => (tb.components as Record<string, string>)[c] ?? c;
  const unitStatusLabel = (s: string) => (tb.unitStatus as Record<string, string>)[s] ?? s;
  const screeningLabel = (s: string) => (tb.screeningStatus as Record<string, string>)[s] ?? s;
  const canSeparate = d.status === "collected" || d.status === "separated";
  const screeningOpen = d.screening && (d.screening.status === "pending" || d.screening.status === "entered");

  return (
    <div className="space-y-6 max-w-3xl">
      <Link href="/blood-bank/donations" className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeft className="h-4 w-4" aria-hidden />
        {tb.common.back}
      </Link>

      <div className="flex items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-foreground flex items-center gap-2">
            {d.donation_code}
            {d.blood_group && <Badge variant="destructive">{d.blood_group}</Badge>}
          </h1>
          <p className="text-sm text-muted-foreground mt-1">
            <Link href={`/blood-bank/donors/${d.donor_id}`} className="hover:text-foreground hover:underline">
              {d.donor_name}
            </Link>
            {d.donor_code && <span className="font-mono"> · {d.donor_code}</span>}
          </p>
        </div>
        <Badge variant={screeningStatusVariant(d.status)}>
          {(tb.donationStatus as Record<string, string>)[d.status] ?? d.status}
        </Badge>
      </div>

      {/* Donation info */}
      <Card>
        <CardHeader>
          <CardTitle className="text-base">{tb.donations.donationInfo}</CardTitle>
        </CardHeader>
        <CardContent>
          <dl className="grid grid-cols-2 gap-x-6 gap-y-3 text-sm sm:grid-cols-3">
            <Field label={tb.donations.date} value={formatDateTime(d.donation_date)} />
            <Field label={tb.donations.volume} value={d.volume_ml ? `${d.volume_ml} ml` : "—"} />
            <Field label={tb.donations.hemoglobin} value={d.hemoglobin ? String(d.hemoglobin) : "—"} />
            <Field
              label={tb.donations.systolic + "/" + tb.donations.diastolic}
              value={d.bp_systolic && d.bp_diastolic ? `${d.bp_systolic}/${d.bp_diastolic}` : "—"}
            />
            <Field label={tb.donations.pulse} value={d.pulse ? String(d.pulse) : "—"} />
          </dl>
        </CardContent>
      </Card>

      {/* Component separation */}
      {canSeparate && <SeparatePanel donationId={donationId} onDone={invalidate} />}

      {/* Units */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <Layers className="h-4 w-4 text-red-600" aria-hidden />
            {tb.donations.units}
          </CardTitle>
        </CardHeader>
        <CardContent>
          {d.units.length === 0 ? (
            <p className="text-sm text-muted-foreground py-4 text-center">{tb.separate.noUnits}</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-xs text-muted-foreground border-b">
                    <th className="py-2 pr-3 font-medium">{tb.inventory.unit}</th>
                    <th className="py-2 pr-3 font-medium">{tb.inventory.component}</th>
                    <th className="py-2 pr-3 font-medium">{tb.inventory.expiry}</th>
                    <th className="py-2 font-medium text-right" aria-label="status" />
                  </tr>
                </thead>
                <tbody>
                  {d.units.map((u) => (
                    <tr key={u.id} className="border-b last:border-0">
                      <td className="py-2 pr-3 font-mono text-xs text-muted-foreground">{u.unit_number}</td>
                      <td className="py-2 pr-3 text-foreground">{componentLabel(u.component_type)}</td>
                      <td className="py-2 pr-3 text-xs text-muted-foreground">{formatDate(u.expiry_date)}</td>
                      <td className="py-2 text-right">
                        <Badge variant={unitStatusVariant(u.status)}>{unitStatusLabel(u.status)}</Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Screening */}
      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <ShieldCheck className="h-4 w-4 text-red-600" aria-hidden />
            {tb.screening.title}
            {d.screening && (
              <Badge variant={screeningStatusVariant(d.screening.status)} className="ml-1">
                {screeningLabel(d.screening.status)}
              </Badge>
            )}
          </CardTitle>
        </CardHeader>
        <CardContent>
          {d.units.length === 0 ? (
            <p className="text-sm text-muted-foreground">{tb.separate.selectComponents}</p>
          ) : screeningOpen ? (
            <ScreeningEntryForm
              donationId={donationId}
              defaultGroup={d.blood_group}
              current={d.screening}
              onDone={invalidate}
            />
          ) : d.screening?.status === "passed" ? (
            <p className="text-sm text-emerald-600">{tb.screening.accepted}</p>
          ) : d.screening?.status === "failed" ? (
            <p className="text-sm text-destructive">{tb.screening.rejected}</p>
          ) : null}
          {d.screening?.status === "entered" && (
            <p className="mt-3 text-xs text-amber-600">
              {tb.screening.awaitingReview} ·{" "}
              <Link href="/blood-bank/screening" className="underline">{tb.screening.review}</Link>
            </p>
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

function SeparatePanel({ donationId, onDone }: { donationId: string; onDone: () => void }) {
  const { t } = useI18n();
  const tb = t.bloodBank;
  const [selected, setSelected] = useState<ComponentTypeValue[]>(["prbc", "ffp"]);

  const toggle = (c: ComponentTypeValue) =>
    setSelected((prev) => (prev.includes(c) ? prev.filter((x) => x !== c) : [...prev, c]));

  const separate = useMutation({
    mutationFn: () => bloodBankApi.separate(donationId, selected.map((c) => ({ component_type: c }))),
    onSuccess: () => {
      toast({ title: tb.separate.separated });
      onDone();
    },
    onError: (e: unknown) =>
      toast({ title: tb.common.error, description: (e as ApiError)?.message, variant: "destructive" }),
  });

  return (
    <Card className="border-red-500/30">
      <CardHeader>
        <CardTitle className="flex items-center gap-2 text-base">
          <FlaskConical className="h-4 w-4 text-red-600" aria-hidden />
          {tb.separate.title}
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        <p className="text-xs text-muted-foreground">{tb.separate.subtitle}</p>
        <div className="flex flex-wrap gap-2">
          {COMPONENTS.map((c) => {
            const on = selected.includes(c);
            return (
              <button
                key={c}
                type="button"
                onClick={() => toggle(c)}
                className={
                  "rounded-full border px-3 py-1.5 text-xs font-medium transition-colors " +
                  (on ? "bg-red-500/10 border-red-500/40 text-red-700" : "text-muted-foreground hover:bg-accent")
                }
              >
                {(tb.components as Record<string, string>)[c] ?? c}
              </button>
            );
          })}
        </div>
        <div className="flex justify-end">
          <Button disabled={selected.length === 0 || separate.isPending} onClick={() => separate.mutate()}>
            {tb.separate.prepare}
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}

function ScreeningEntryForm({
  donationId,
  defaultGroup,
  current,
  onDone,
}: {
  donationId: string;
  defaultGroup: BloodGroup | null;
  current: { abo_group: BloodGroup | null; hiv: ScreeningMarker; hbsag: ScreeningMarker; hcv: ScreeningMarker; syphilis: ScreeningMarker; malaria: ScreeningMarker } | null;
  onDone: () => void;
}) {
  const { t } = useI18n();
  const tb = t.bloodBank;

  const [abo, setAbo] = useState<BloodGroup | "">(current?.abo_group ?? defaultGroup ?? "");
  const [markers, setMarkers] = useState<Record<string, ScreeningMarker>>({
    hiv: current?.hiv ?? "non_reactive",
    hbsag: current?.hbsag ?? "non_reactive",
    hcv: current?.hcv ?? "non_reactive",
    syphilis: current?.syphilis ?? "non_reactive",
    malaria: current?.malaria ?? "non_reactive",
  });

  const submit = useMutation({
    mutationFn: () =>
      bloodBankApi.enterScreening(donationId, {
        abo_group: abo || undefined,
        hiv: markers.hiv,
        hbsag: markers.hbsag,
        hcv: markers.hcv,
        syphilis: markers.syphilis,
        malaria: markers.malaria,
      }),
    onSuccess: () => {
      toast({ title: tb.screening.entered });
      onDone();
    },
    onError: (e: unknown) =>
      toast({ title: tb.common.error, description: (e as ApiError)?.message, variant: "destructive" }),
  });

  const markerOptions: ScreeningMarker[] = ["non_reactive", "reactive", "pending"];

  return (
    <div className="space-y-4">
      <div>
        <label className="text-xs text-muted-foreground">{tb.screening.abo}</label>
        <select
          value={abo}
          onChange={(e) => setAbo(e.target.value as BloodGroup | "")}
          className="mt-1 h-10 w-full max-w-[180px] rounded-md border bg-background px-3 text-sm"
        >
          <option value="">—</option>
          {GROUPS.map((g) => <option key={g} value={g}>{g}</option>)}
        </select>
      </div>

      <div>
        <p className="text-xs font-medium text-muted-foreground mb-2">{tb.screening.markers}</p>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {MARKERS.map((mk) => (
            <div key={mk}>
              <label className="text-xs text-muted-foreground">{(tb.screening as Record<string, string>)[mk]}</label>
              <select
                value={markers[mk]}
                onChange={(e) => setMarkers((prev) => ({ ...prev, [mk]: e.target.value as ScreeningMarker }))}
                className={
                  "mt-1 h-10 w-full rounded-md border bg-background px-3 text-sm " +
                  (markers[mk] === "reactive" ? "border-rose-500/50 text-rose-600" : "")
                }
              >
                {markerOptions.map((o) => (
                  <option key={o} value={o}>{(tb.markers as Record<string, string>)[o]}</option>
                ))}
              </select>
            </div>
          ))}
        </div>
      </div>

      <div className="flex justify-end">
        <Button disabled={submit.isPending} onClick={() => submit.mutate()}>{tb.screening.submit}</Button>
      </div>
    </div>
  );
}
