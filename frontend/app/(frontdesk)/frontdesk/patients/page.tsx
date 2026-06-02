"use client";

/**
 * Front Desk — Patients (M19.10) — /frontdesk/patients
 *
 * Two tabs:
 *  - Search: find an existing patient by name or mobile (server ilike).
 *  - Register new: staff-side registration (no OTP) — name + DOB + gender →
 *    creates a claimable patient profile under that phone.
 */

import { useState } from "react";
import { useMutation, useQuery } from "@tanstack/react-query";
import { Search, UserPlus, Loader2, User, Phone, CheckCircle2 } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { useToast } from "@/lib/hooks/useToast";
import { frontDeskApi, type FrontDeskPatient, ApiError } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { FrontDeskPageHeader } from "@/components/frontdesk/PageHeader";
import { cn } from "@/lib/utils";

type Tab = "search" | "register";

function tmpl(s: string, vars: Record<string, string>): string {
  return s.replace(/\{(\w+)\}/g, (_, k) => vars[k] ?? "");
}

function PatientRow({ p, yAbbr, noPhone }: { p: FrontDeskPatient; yAbbr: string; noPhone: string }) {
  return (
    <Card>
      <CardContent className="p-3 flex items-center gap-3">
        <span className="h-9 w-9 rounded-full bg-violet-500/10 flex items-center justify-center shrink-0">
          <User className="h-4 w-4 text-violet-600" aria-hidden />
        </span>
        <div className="min-w-0 flex-1">
          <p className="font-semibold truncate">{p.name}</p>
          <p className="text-xs text-muted-foreground flex items-center gap-1">
            <Phone className="h-3 w-3" aria-hidden /> {p.phone ?? noPhone}
          </p>
        </div>
        {p.age != null && <Badge variant="secondary" className="tabular-nums">{p.age}{yAbbr}</Badge>}
        {p.gender && <Badge variant="outline" className="capitalize">{p.gender}</Badge>}
      </CardContent>
    </Card>
  );
}

export default function FrontDeskPatientsPage() {
  const { t } = useI18n();
  const p = t.frontDesk.patients;
  const { toast } = useToast();
  const [tab, setTab] = useState<Tab>("search");

  // ── Search ──
  const [q, setQ] = useState("");
  const { data: results = [], isFetching } = useQuery({
    queryKey: ["frontdesk", "patient-search", q.trim()],
    queryFn: () => frontDeskApi.searchPatients(q.trim()),
    enabled: q.trim().length >= 2,
    staleTime: 10_000,
  });

  // ── Register ──
  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [dob, setDob] = useState("");
  const [gender, setGender] = useState("");
  const todayIso = new Date().toISOString().slice(0, 10);

  const register = useMutation({
    mutationFn: () => frontDeskApi.registerPatient({
      name: name.trim(),
      phone: phone.trim(),
      dob: dob || undefined,
      gender: gender || undefined,
    }),
    onSuccess: (res) => {
      toast({ title: tmpl(p.registered, { name: res.name }) });
      setName(""); setPhone(""); setDob(""); setGender("");
    },
    onError: (err) => {
      const e = err as ApiError;
      let msg = p.registerFailed;
      try { const b = JSON.parse(e.message ?? ""); if (b?.detail) msg = b.detail; } catch { /* */ }
      toast({ title: msg, variant: "destructive" });
    },
  });

  const canRegister = name.trim().length >= 2 && phone.trim().length >= 10 && !register.isPending;

  return (
    <div className="space-y-6 max-w-3xl">
      <FrontDeskPageHeader title={p.title} subtitle={p.subtitle} />

      {/* Tabs */}
      <div className="inline-flex rounded-lg border bg-muted/40 p-1">
        {(["search", "register"] as Tab[]).map((tk) => (
          <button
            key={tk}
            type="button"
            onClick={() => setTab(tk)}
            className={cn(
              "px-4 py-1.5 rounded-md text-sm font-medium transition-colors inline-flex items-center gap-1.5",
              tab === tk ? "bg-background shadow-sm text-foreground" : "text-muted-foreground hover:text-foreground",
            )}
            aria-pressed={tab === tk}
          >
            {tk === "search" ? <Search className="h-4 w-4" aria-hidden /> : <UserPlus className="h-4 w-4" aria-hidden />}
            {tk === "search" ? p.searchTab : p.registerTab}
          </button>
        ))}
      </div>

      {/* Search tab */}
      {tab === "search" && (
        <div className="space-y-4">
          <div className="relative">
            <Search className="h-4 w-4 text-muted-foreground absolute left-3 top-1/2 -translate-y-1/2" aria-hidden />
            <Input
              className="pl-9"
              placeholder={p.searchPlaceholder}
              value={q}
              onChange={(e) => setQ(e.target.value)}
            />
          </div>
          {q.trim().length < 2 ? (
            <p className="text-xs text-muted-foreground">{p.searchHint}</p>
          ) : isFetching ? (
            <div className="space-y-2">{Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-14 rounded-xl" />)}</div>
          ) : results.length === 0 ? (
            <p className="text-sm text-muted-foreground py-6 text-center">{p.noResults}</p>
          ) : (
            <div className="space-y-2">
              {results.map((r) => <PatientRow key={r.id} p={r} yAbbr={p.yearsAbbr} noPhone={p.noPhone} />)}
            </div>
          )}
        </div>
      )}

      {/* Register tab */}
      {tab === "register" && (
        <Card className="max-w-md">
          <CardContent className="p-5 space-y-3">
            <div className="space-y-1">
              <label className="text-sm font-medium">{p.nameLabel}</label>
              <Input placeholder={p.namePlaceholder} value={name} onChange={(e) => setName(e.target.value)} />
            </div>
            <div className="space-y-1">
              <label className="text-sm font-medium">{p.phoneLabel}</label>
              <Input
                placeholder={p.phonePlaceholder}
                value={phone}
                onChange={(e) => setPhone(e.target.value.replace(/\D/g, "").slice(0, 10))}
                inputMode="numeric"
                maxLength={10}
              />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div className="space-y-1">
                <label className="text-sm font-medium">{p.dobLabel}</label>
                <Input type="date" max={todayIso} value={dob} onChange={(e) => setDob(e.target.value)} />
              </div>
              <div className="space-y-1">
                <label className="text-sm font-medium">{p.genderLabel}</label>
                <select
                  value={gender}
                  onChange={(e) => setGender(e.target.value)}
                  className="w-full h-10 rounded-md border border-input bg-background px-3 text-sm focus:outline-none focus:ring-2 focus:ring-ring"
                >
                  <option value="">—</option>
                  <option value="male">{p.genderMale}</option>
                  <option value="female">{p.genderFemale}</option>
                  <option value="other">{p.genderOther}</option>
                </select>
              </div>
            </div>
            <Button className="w-full" disabled={!canRegister} onClick={() => register.mutate()}>
              {register.isPending
                ? <><Loader2 className="h-4 w-4 mr-2 animate-spin" aria-hidden />{p.registering}</>
                : <><CheckCircle2 className="h-4 w-4 mr-2" aria-hidden />{p.registerCta}</>}
            </Button>
          </CardContent>
        </Card>
      )}
    </div>
  );
}
