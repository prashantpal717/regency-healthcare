"use client";

/**
 * Donation camps (Phase 3b).
 *
 * Schedule blood drives and track live collection against the target. Cards
 * show aggregated stats (donations / donors / units collected) and a progress
 * bar; status buttons drive planned → active → completed / cancelled.
 */

import { useState } from "react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { Tent, Plus, Users, Droplet, CalendarDays } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/lib/hooks/useI18n";
import { bloodBankApi, type ApiError, type BloodCampItem, type CampStatusValue } from "@/lib/api";
import { toast } from "@/lib/hooks/useToast";
import { campStatusVariant } from "@/lib/blood-bank/bloodBankStatus";
import { formatDate } from "@/lib/utils/format";

export default function CampsPage() {
  const { t } = useI18n();
  const m = t.bloodBank.camps;
  const qc = useQueryClient();
  const [showForm, setShowForm] = useState(false);

  const camps = useQuery({
    queryKey: ["blood-bank", "camps"],
    queryFn: () => bloodBankApi.listCamps({ size: 100 }),
    refetchInterval: 15000,
  });

  return (
    <div className="space-y-6 max-w-5xl">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h1 className="text-2xl font-bold text-foreground">{m.title}</h1>
          <p className="text-sm text-muted-foreground mt-1">{m.subtitle}</p>
        </div>
        <Button onClick={() => setShowForm((v) => !v)} className="shrink-0">
          <Plus className="h-4 w-4 mr-1.5" aria-hidden />
          {m.create}
        </Button>
      </div>

      {showForm && <CreateCampForm onDone={() => { setShowForm(false); qc.invalidateQueries({ queryKey: ["blood-bank", "camps"] }); }} />}

      {camps.isLoading ? (
        <div className="grid gap-3 sm:grid-cols-2">{[0, 1].map((i) => <Skeleton key={i} className="h-40 w-full" />)}</div>
      ) : camps.isError ? (
        <p className="text-sm text-destructive">{t.bloodBank.common.error}</p>
      ) : !camps.data || camps.data.length === 0 ? (
        <Card><CardContent className="py-10 text-center text-sm text-muted-foreground">
          <Tent className="mx-auto mb-2 h-8 w-8 text-muted-foreground/50" aria-hidden />{m.empty}
        </CardContent></Card>
      ) : (
        <div className="grid gap-3 sm:grid-cols-2">
          {camps.data.map((camp) => <CampCard key={camp.id} camp={camp} onDone={() => qc.invalidateQueries({ queryKey: ["blood-bank", "camps"] })} />)}
        </div>
      )}
    </div>
  );
}

function CampCard({ camp, onDone }: { camp: BloodCampItem; onDone: () => void }) {
  const { t } = useI18n();
  const m = t.bloodBank.camps;

  const setStatus = useMutation({
    mutationFn: (status: CampStatusValue) => bloodBankApi.updateCampStatus(camp.id, status),
    onSuccess: () => { toast({ title: m.updated }); onDone(); },
    onError: (e: unknown) => toast({ title: t.bloodBank.common.error, description: (e as ApiError)?.message, variant: "destructive" }),
  });

  const statusLabel = (s: string) => (m.statusLabel as Record<string, string>)[s] ?? s;
  const pct = camp.target_units ? Math.min(100, Math.round((camp.units_collected / camp.target_units) * 100)) : null;

  return (
    <Card>
      <CardHeader className="pb-2">
        <CardTitle className="flex items-start justify-between gap-2 text-base">
          <span className="min-w-0">
            <span className="block truncate">{camp.name}</span>
            <span className="font-mono text-[11px] font-normal text-muted-foreground">{camp.camp_code}</span>
          </span>
          <Badge variant={campStatusVariant(camp.status)}>{statusLabel(camp.status)}</Badge>
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-3">
        <div className="space-y-1 text-xs text-muted-foreground">
          <p className="flex items-center gap-1.5"><CalendarDays className="h-3.5 w-3.5" aria-hidden />{formatDate(camp.scheduled_date)}</p>
          {camp.location && <p>{camp.location}</p>}
          {camp.organizer && <p>{camp.organizer}</p>}
        </div>

        <div className="flex gap-4 text-sm">
          <span className="flex items-center gap-1"><Droplet className="h-3.5 w-3.5 text-red-600" aria-hidden /><span className="font-bold tabular-nums">{camp.units_collected}</span><span className="text-xs text-muted-foreground">{m.collected}</span></span>
          <span className="flex items-center gap-1"><Users className="h-3.5 w-3.5 text-muted-foreground" aria-hidden /><span className="font-bold tabular-nums">{camp.donors}</span><span className="text-xs text-muted-foreground">{m.donors}</span></span>
        </div>

        {pct !== null && (
          <div>
            <div className="flex justify-between text-[11px] text-muted-foreground mb-1">
              <span>{m.progress}</span>
              <span className="tabular-nums">{camp.units_collected}/{camp.target_units}</span>
            </div>
            <div className="h-2 rounded bg-muted overflow-hidden">
              <div className="h-full bg-red-500/70" style={{ width: `${pct}%` }} />
            </div>
          </div>
        )}

        {camp.status !== "completed" && camp.status !== "cancelled" && (
          <div className="flex flex-wrap gap-2 pt-1">
            {camp.status === "planned" && (
              <Button size="sm" variant="outline" disabled={setStatus.isPending} onClick={() => setStatus.mutate("active")}>{m.markActive}</Button>
            )}
            {camp.status === "active" && (
              <Button size="sm" variant="outline" disabled={setStatus.isPending} onClick={() => setStatus.mutate("completed")}>{m.markCompleted}</Button>
            )}
            <Button size="sm" variant="ghost" disabled={setStatus.isPending} onClick={() => setStatus.mutate("cancelled")}>{m.cancel}</Button>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function CreateCampForm({ onDone }: { onDone: () => void }) {
  const { t } = useI18n();
  const m = t.bloodBank.camps;
  const [name, setName] = useState("");
  const [date, setDate] = useState("");
  const [location, setLocation] = useState("");
  const [organizer, setOrganizer] = useState("");
  const [target, setTarget] = useState("");

  const create = useMutation({
    mutationFn: () => bloodBankApi.createCamp({
      name: name.trim(),
      scheduled_date: date,
      location: location.trim() || undefined,
      organizer: organizer.trim() || undefined,
      target_units: target ? Number(target) : undefined,
    }),
    onSuccess: () => { toast({ title: m.created }); onDone(); },
    onError: (e: unknown) => toast({ title: t.bloodBank.common.error, description: (e as ApiError)?.message, variant: "destructive" }),
  });

  const canSubmit = name.trim().length >= 2 && !!date;

  return (
    <Card className="border-red-500/30">
      <CardHeader><CardTitle className="text-base">{m.createTitle}</CardTitle></CardHeader>
      <CardContent className="space-y-3">
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label className="text-xs text-muted-foreground">{m.name}</label>
            <Input value={name} onChange={(e) => setName(e.target.value)} className="mt-1" />
          </div>
          <div>
            <label className="text-xs text-muted-foreground">{m.scheduledDate}</label>
            <Input type="date" value={date} onChange={(e) => setDate(e.target.value)} className="mt-1" />
          </div>
          <div>
            <label className="text-xs text-muted-foreground">{m.location}</label>
            <Input value={location} onChange={(e) => setLocation(e.target.value)} className="mt-1" />
          </div>
          <div>
            <label className="text-xs text-muted-foreground">{m.organizer}</label>
            <Input value={organizer} onChange={(e) => setOrganizer(e.target.value)} className="mt-1" />
          </div>
          <div>
            <label className="text-xs text-muted-foreground">{m.target}</label>
            <Input value={target} onChange={(e) => setTarget(e.target.value)} className="mt-1" inputMode="numeric" />
          </div>
        </div>
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onDone}>{t.bloodBank.common.cancel}</Button>
          <Button disabled={!canSubmit || create.isPending} onClick={() => create.mutate()}>{m.create}</Button>
        </div>
      </CardContent>
    </Card>
  );
}
