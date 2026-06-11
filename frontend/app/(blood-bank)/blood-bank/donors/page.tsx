"use client";

/**
 * Donor registry — search, filter, and register blood donors (Phase 1).
 *
 * The register form is an inline expandable card (matching the lab portal's
 * inline-form convention). DPDP consent is mandatory before submit. Each row
 * links to the donor detail page.
 */

import { useState } from "react";
import Link from "next/link";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { UserPlus, Search, Users } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/lib/hooks/useI18n";
import { bloodBankApi, type ApiError, type BloodGroup } from "@/lib/api";
import { toast } from "@/lib/hooks/useToast";
import { donorStatusVariant } from "@/lib/blood-bank/bloodBankStatus";

const GROUPS: BloodGroup[] = ["O+", "O-", "A+", "A-", "B+", "B-", "AB+", "AB-"];

export default function DonorRegistryPage() {
  const { t } = useI18n();
  const m = t.bloodBank.donors;
  const qc = useQueryClient();

  const [query, setQuery] = useState("");
  const [groupFilter, setGroupFilter] = useState("");
  const [showForm, setShowForm] = useState(false);

  const donors = useQuery({
    queryKey: ["blood-bank", "donors", query, groupFilter],
    queryFn: () => bloodBankApi.listDonors({ q: query || undefined, blood_group: groupFilter || undefined, size: 100 }),
  });

  const statusLabel = (s: string) => (t.bloodBank.donorStatus as Record<string, string>)[s] ?? s;

  return (
    <div className="space-y-6 max-w-5xl">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-foreground">{m.title}</h1>
          <p className="text-sm text-muted-foreground mt-1">{m.subtitle}</p>
        </div>
        <Button onClick={() => setShowForm((v) => !v)} className="shrink-0">
          <UserPlus className="h-4 w-4 mr-1.5" aria-hidden />
          {m.register}
        </Button>
      </div>

      {showForm && <RegisterDonorForm onDone={() => { setShowForm(false); qc.invalidateQueries({ queryKey: ["blood-bank", "donors"] }); }} />}

      {/* Search + group filter */}
      <div className="flex flex-wrap items-center gap-2">
        <div className="relative flex-1 min-w-[200px]">
          <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" aria-hidden />
          <Input
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder={m.searchPlaceholder}
            className="pl-8"
          />
        </div>
        <select
          value={groupFilter}
          onChange={(e) => setGroupFilter(e.target.value)}
          className="h-10 rounded-md border bg-background px-3 text-sm"
          aria-label={m.group}
        >
          <option value="">{t.bloodBank.common.all}</option>
          {GROUPS.map((g) => (
            <option key={g} value={g}>{g}</option>
          ))}
        </select>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <Users className="h-4 w-4 text-red-600" aria-hidden />
            {m.title}
          </CardTitle>
        </CardHeader>
        <CardContent>
          {donors.isLoading ? (
            <div className="space-y-2">
              {[0, 1, 2].map((i) => <Skeleton key={i} className="h-12 w-full" />)}
            </div>
          ) : donors.isError ? (
            <p className="text-sm text-destructive">{t.bloodBank.common.error}</p>
          ) : !donors.data || donors.data.length === 0 ? (
            <p className="text-sm text-muted-foreground py-6 text-center">{m.empty}</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-xs text-muted-foreground border-b">
                    <th className="py-2 pr-3 font-medium">{m.code}</th>
                    <th className="py-2 pr-3 font-medium">{m.name}</th>
                    <th className="py-2 pr-3 font-medium">{m.group}</th>
                    <th className="py-2 pr-3 font-medium">{m.mobile}</th>
                    <th className="py-2 pr-3 font-medium">{m.donations}</th>
                    <th className="py-2 pr-3 font-medium" aria-label="status" />
                    <th className="py-2 font-medium text-right">{m.view}</th>
                  </tr>
                </thead>
                <tbody>
                  {donors.data.map((d) => (
                    <tr key={d.id} className="border-b last:border-0 hover:bg-accent/40">
                      <td className="py-2.5 pr-3 font-mono text-xs text-muted-foreground">{d.donor_code}</td>
                      <td className="py-2.5 pr-3 font-medium text-foreground">{d.full_name}</td>
                      <td className="py-2.5 pr-3">
                        {d.blood_group ? <Badge variant="destructive">{d.blood_group}</Badge> : "—"}
                      </td>
                      <td className="py-2.5 pr-3 tabular-nums text-muted-foreground">{d.mobile ?? "—"}</td>
                      <td className="py-2.5 pr-3 tabular-nums">{d.total_donations}</td>
                      <td className="py-2.5 pr-3">
                        <Badge variant={donorStatusVariant(d.status)}>{statusLabel(d.status)}</Badge>
                      </td>
                      <td className="py-2.5 text-right">
                        <Button asChild variant="outline" size="sm">
                          <Link href={`/blood-bank/donors/${d.id}`}>{m.view}</Link>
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

function RegisterDonorForm({ onDone }: { onDone: () => void }) {
  const { t } = useI18n();
  const m = t.bloodBank.donors;

  const [fullName, setFullName] = useState("");
  const [group, setGroup] = useState<BloodGroup | "">("");
  const [gender, setGender] = useState("");
  const [mobile, setMobile] = useState("");
  const [weight, setWeight] = useState("");
  const [city, setCity] = useState("");
  const [consent, setConsent] = useState(false);

  const create = useMutation({
    mutationFn: () =>
      bloodBankApi.registerDonor({
        full_name: fullName.trim(),
        blood_group: group || undefined,
        gender: gender || undefined,
        mobile: mobile.trim() || undefined,
        weight_kg: weight ? Number(weight) : undefined,
        city: city.trim() || undefined,
        consent_data_processing: consent,
      }),
    onSuccess: () => {
      toast({ title: m.registered });
      onDone();
    },
    onError: (e: unknown) =>
      toast({ title: t.bloodBank.common.error, description: (e as ApiError)?.message, variant: "destructive" }),
  });

  const canSubmit = fullName.trim().length >= 2 && consent;

  return (
    <Card className="border-red-500/30">
      <CardHeader>
        <CardTitle className="text-base">{m.registerTitle}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label className="text-xs text-muted-foreground">{m.fullName}</label>
            <Input value={fullName} onChange={(e) => setFullName(e.target.value)} className="mt-1" />
          </div>
          <div>
            <label className="text-xs text-muted-foreground">{m.group}</label>
            <select
              value={group}
              onChange={(e) => setGroup(e.target.value as BloodGroup | "")}
              className="mt-1 h-10 w-full rounded-md border bg-background px-3 text-sm"
            >
              <option value="">—</option>
              {GROUPS.map((g) => <option key={g} value={g}>{g}</option>)}
            </select>
          </div>
          <div>
            <label className="text-xs text-muted-foreground">{m.gender}</label>
            <select
              value={gender}
              onChange={(e) => setGender(e.target.value)}
              className="mt-1 h-10 w-full rounded-md border bg-background px-3 text-sm"
            >
              <option value="">—</option>
              <option value="male">{t.bloodBank.gender.male}</option>
              <option value="female">{t.bloodBank.gender.female}</option>
              <option value="other">{t.bloodBank.gender.other}</option>
            </select>
          </div>
          <div>
            <label className="text-xs text-muted-foreground">{m.mobile}</label>
            <Input value={mobile} onChange={(e) => setMobile(e.target.value)} className="mt-1" inputMode="numeric" />
          </div>
          <div>
            <label className="text-xs text-muted-foreground">{m.weight}</label>
            <Input value={weight} onChange={(e) => setWeight(e.target.value)} className="mt-1" inputMode="decimal" />
          </div>
          <div>
            <label className="text-xs text-muted-foreground">{m.city}</label>
            <Input value={city} onChange={(e) => setCity(e.target.value)} className="mt-1" />
          </div>
        </div>

        <label className="flex items-start gap-2 text-sm">
          <input
            type="checkbox"
            checked={consent}
            onChange={(e) => setConsent(e.target.checked)}
            className="mt-0.5"
          />
          <span className="text-muted-foreground">{m.consentLabel}</span>
        </label>
        {!consent && <p className="text-xs text-amber-600">{m.consentRequired}</p>}

        <div className="flex justify-end gap-2 pt-1">
          <Button variant="ghost" onClick={onDone}>{t.bloodBank.common.cancel}</Button>
          <Button disabled={!canSubmit || create.isPending} onClick={() => create.mutate()}>
            {m.register}
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}
