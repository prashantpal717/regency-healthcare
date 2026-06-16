"use client";

/**
 * Blood requests worklist + raise-request form (Phase 2).
 *
 * Polls the request list every 5 s. The create form picks a recipient via the
 * shared front-desk patient search, then a component + recipient group + units.
 * Each row links to the request workspace (reserve → crossmatch → issue →
 * transfusion).
 */

import { useState } from "react";
import Link from "next/link";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { ClipboardList, Plus, Search } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/lib/hooks/useI18n";
import {
  bloodBankApi,
  frontDeskApi,
  type ApiError,
  type BloodGroup,
  type ComponentTypeValue,
  type RequestPriorityValue,
} from "@/lib/api";
import { toast } from "@/lib/hooks/useToast";
import { priorityVariant, requestStatusVariant } from "@/lib/blood-bank/bloodBankStatus";

const COMPONENTS: ComponentTypeValue[] = ["prbc", "ffp", "platelet", "cryoprecipitate", "whole_blood", "prp"];
const GROUPS: BloodGroup[] = ["O+", "O-", "A+", "A-", "B+", "B-", "AB+", "AB-"];
const PRIORITIES: RequestPriorityValue[] = ["routine", "urgent", "emergency"];

export default function RequestsPage() {
  const { t } = useI18n();
  const m = t.bloodBank.requests;
  const qc = useQueryClient();
  const [showForm, setShowForm] = useState(false);

  const requests = useQuery({
    queryKey: ["blood-bank", "requests"],
    queryFn: () => bloodBankApi.listRequests({ size: 100 }),
    refetchInterval: 5000,
  });

  const componentLabel = (c: string) => (t.bloodBank.components as Record<string, string>)[c] ?? c;
  const priorityLabel = (p: string) => (t.bloodBank.priority as Record<string, string>)[p] ?? p;
  const statusLabel = (s: string) => (t.bloodBank.requestStatus as Record<string, string>)[s] ?? s;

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

      {showForm && (
        <CreateRequestForm onDone={() => { setShowForm(false); qc.invalidateQueries({ queryKey: ["blood-bank", "requests"] }); }} />
      )}

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <ClipboardList className="h-4 w-4 text-red-600" aria-hidden />
            {m.title}
          </CardTitle>
        </CardHeader>
        <CardContent>
          {requests.isLoading ? (
            <div className="space-y-2">{[0, 1, 2].map((i) => <Skeleton key={i} className="h-12 w-full" />)}</div>
          ) : requests.isError ? (
            <p className="text-sm text-destructive">{t.bloodBank.common.error}</p>
          ) : !requests.data || requests.data.length === 0 ? (
            <p className="text-sm text-muted-foreground py-6 text-center">{m.empty}</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead>
                  <tr className="text-left text-xs text-muted-foreground border-b">
                    <th className="py-2 pr-3 font-medium">{m.code}</th>
                    <th className="py-2 pr-3 font-medium">{m.patient}</th>
                    <th className="py-2 pr-3 font-medium">{m.component}</th>
                    <th className="py-2 pr-3 font-medium">{m.group}</th>
                    <th className="py-2 pr-3 font-medium">{m.units}</th>
                    <th className="py-2 pr-3 font-medium" aria-label="priority" />
                    <th className="py-2 pr-3 font-medium" aria-label="status" />
                    <th className="py-2 font-medium text-right">{m.view}</th>
                  </tr>
                </thead>
                <tbody>
                  {requests.data.map((r) => (
                    <tr key={r.id} className="border-b last:border-0 hover:bg-accent/40">
                      <td className="py-2.5 pr-3 font-mono text-xs text-muted-foreground">{r.request_code}</td>
                      <td className="py-2.5 pr-3 font-medium text-foreground">{r.patient_name ?? "—"}</td>
                      <td className="py-2.5 pr-3">{componentLabel(r.component_type)}</td>
                      <td className="py-2.5 pr-3"><Badge variant="destructive">{r.blood_group}</Badge></td>
                      <td className="py-2.5 pr-3 tabular-nums">{r.units_required}</td>
                      <td className="py-2.5 pr-3"><Badge variant={priorityVariant(r.priority)}>{priorityLabel(r.priority)}</Badge></td>
                      <td className="py-2.5 pr-3"><Badge variant={requestStatusVariant(r.status)}>{statusLabel(r.status)}</Badge></td>
                      <td className="py-2.5 text-right">
                        <Button asChild variant="outline" size="sm">
                          <Link href={`/blood-bank/requests/${r.id}`}>{m.view}</Link>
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

function CreateRequestForm({ onDone }: { onDone: () => void }) {
  const { t } = useI18n();
  const m = t.bloodBank.requests;

  const [patientId, setPatientId] = useState<string | null>(null);
  const [patientName, setPatientName] = useState("");
  const [pQuery, setPQuery] = useState("");
  const [component, setComponent] = useState<ComponentTypeValue>("prbc");
  const [group, setGroup] = useState<BloodGroup>("O+");
  const [units, setUnits] = useState("1");
  const [priority, setPriority] = useState<RequestPriorityValue>("routine");
  const [indication, setIndication] = useState("");

  const matches = useQuery({
    queryKey: ["blood-bank", "req-patient-search", pQuery],
    queryFn: () => frontDeskApi.searchPatients(pQuery),
    enabled: !patientId && pQuery.trim().length >= 2,
  });

  const create = useMutation({
    mutationFn: () =>
      bloodBankApi.createRequest({
        patient_id: patientId as string,
        component_type: component,
        blood_group: group,
        units_required: Number(units) || 1,
        priority,
        indication: indication.trim() || undefined,
      }),
    onSuccess: () => {
      toast({ title: m.raised });
      onDone();
    },
    onError: (e: unknown) =>
      toast({ title: t.bloodBank.common.error, description: (e as ApiError)?.message, variant: "destructive" }),
  });

  const componentLabel = (c: string) => (t.bloodBank.components as Record<string, string>)[c] ?? c;
  const priorityLabel = (p: string) => (t.bloodBank.priority as Record<string, string>)[p] ?? p;

  return (
    <Card className="border-red-500/30">
      <CardHeader>
        <CardTitle className="text-base">{m.createTitle}</CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        {/* Patient picker */}
        <div>
          <label className="text-xs text-muted-foreground">{m.selectPatient}</label>
          {patientId ? (
            <div className="mt-1 flex items-center gap-2">
              <Badge variant="secondary">{patientName}</Badge>
              <Button variant="ghost" size="sm" onClick={() => { setPatientId(null); setPatientName(""); }}>
                {t.bloodBank.common.cancel}
              </Button>
            </div>
          ) : (
            <div className="relative mt-1">
              <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" aria-hidden />
              <Input value={pQuery} onChange={(e) => setPQuery(e.target.value)} placeholder={t.bloodBank.donors.searchPlaceholder} className="pl-8" />
              {matches.data && matches.data.length > 0 && (
                <div className="mt-1 rounded-md border bg-card shadow-sm">
                  {matches.data.map((p) => (
                    <button
                      key={p.id}
                      type="button"
                      onClick={() => { setPatientId(p.id); setPatientName(p.name); }}
                      className="flex w-full items-center justify-between px-3 py-2 text-left text-sm hover:bg-accent"
                    >
                      <span className="font-medium">{p.name}</span>
                      <span className="text-xs text-muted-foreground">{p.phone ?? ""}</span>
                    </button>
                  ))}
                </div>
              )}
            </div>
          )}
        </div>

        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <div>
            <label className="text-xs text-muted-foreground">{m.component}</label>
            <select value={component} onChange={(e) => setComponent(e.target.value as ComponentTypeValue)} className="mt-1 h-10 w-full rounded-md border bg-background px-3 text-sm">
              {COMPONENTS.map((c) => <option key={c} value={c}>{componentLabel(c)}</option>)}
            </select>
          </div>
          <div>
            <label className="text-xs text-muted-foreground">{m.recipientGroup}</label>
            <select value={group} onChange={(e) => setGroup(e.target.value as BloodGroup)} className="mt-1 h-10 w-full rounded-md border bg-background px-3 text-sm">
              {GROUPS.map((g) => <option key={g} value={g}>{g}</option>)}
            </select>
          </div>
          <div>
            <label className="text-xs text-muted-foreground">{m.unitsRequired}</label>
            <Input value={units} onChange={(e) => setUnits(e.target.value)} className="mt-1" inputMode="numeric" />
          </div>
          <div>
            <label className="text-xs text-muted-foreground">{m.priority}</label>
            <select value={priority} onChange={(e) => setPriority(e.target.value as RequestPriorityValue)} className="mt-1 h-10 w-full rounded-md border bg-background px-3 text-sm">
              {PRIORITIES.map((p) => <option key={p} value={p}>{priorityLabel(p)}</option>)}
            </select>
          </div>
        </div>

        <div>
          <label className="text-xs text-muted-foreground">{m.indication}</label>
          <Input value={indication} onChange={(e) => setIndication(e.target.value)} className="mt-1" />
        </div>

        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onDone}>{t.bloodBank.common.cancel}</Button>
          <Button disabled={!patientId || create.isPending} onClick={() => create.mutate()}>{m.create}</Button>
        </div>
      </CardContent>
    </Card>
  );
}
