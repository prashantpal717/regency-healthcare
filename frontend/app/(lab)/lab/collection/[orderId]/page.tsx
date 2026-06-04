"use client";

/**
 * Order workspace — specimen collection + per-item actions (L1-D).
 *
 * Shows the order header, its specimens, a collection form (barcode +
 * container + site + fasting), and a per-test list where a received item
 * links into result entry. Drives `POST /lab/orders/{id}/collect`.
 */

import { useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, FlaskConical, TestTube, Home } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/lib/hooks/useI18n";
import { toast } from "@/lib/hooks/useToast";
import { labApi, type ApiError } from "@/lib/api";
import { orderStatusVariant, priorityVariant } from "@/lib/lab/labStatus";

interface PageProps {
  params: { orderId: string };
}

export default function LabCollectionPage({ params }: PageProps) {
  const { orderId } = params;
  const { t } = useI18n();
  const m = t.lab.collection;
  const qc = useQueryClient();

  const [barcode, setBarcode] = useState("");
  const [container, setContainer] = useState("");
  const [site, setSite] = useState("");
  const [fasting, setFasting] = useState(false);
  const [simMode, setSimMode] = useState("normal");
  const [homeAddr, setHomeAddr] = useState("");
  const [homeSched, setHomeSched] = useState("");
  const [referItemId, setReferItemId] = useState<string | null>(null);
  const [referLab, setReferLab] = useState("");

  const order = useQuery({
    queryKey: ["lab", "order", orderId],
    queryFn: () => labApi.getOrder(orderId),
  });

  const collect = useMutation({
    mutationFn: () =>
      labApi.collect(orderId, {
        barcode: barcode.trim(),
        container_type: container || null,
        collection_site: site || null,
        fasting_confirmed: fasting,
      }),
    onSuccess: () => {
      toast({ title: m.collected });
      setBarcode("");
      setContainer("");
      setSite("");
      qc.invalidateQueries({ queryKey: ["lab", "order", orderId] });
      qc.invalidateQueries({ queryKey: ["lab", "orders"] });
    },
    onError: (e: unknown) =>
      toast({ title: t.lab.common.error, description: (e as ApiError)?.message, variant: "destructive" }),
  });

  const simulate = useMutation({
    mutationFn: () => labApi.simulate(orderId, { mode: simMode, autoverify: true }),
    onSuccess: () => {
      toast({ title: t.lab.simulate.done });
      qc.invalidateQueries({ queryKey: ["lab", "order", orderId] });
      qc.invalidateQueries({ queryKey: ["lab", "orders"] });
      qc.invalidateQueries({ queryKey: ["lab", "validations"] });
    },
    onError: (e: unknown) =>
      toast({ title: t.lab.common.error, description: (e as ApiError)?.message, variant: "destructive" }),
  });

  const scheduleHome = useMutation({
    mutationFn: () =>
      labApi.scheduleHomeCollection(orderId, {
        home_address: homeAddr.trim(),
        scheduled_at: homeSched ? new Date(homeSched).toISOString() : null,
      }),
    onSuccess: () => {
      toast({ title: t.lab.home.saved });
      setHomeAddr("");
      setHomeSched("");
      qc.invalidateQueries({ queryKey: ["lab", "order", orderId] });
    },
    onError: (e: unknown) =>
      toast({ title: t.lab.common.error, description: (e as ApiError)?.message, variant: "destructive" }),
  });

  const refer = useMutation({
    mutationFn: (vars: { itemId: string; lab: string }) => labApi.referItem(vars.itemId, vars.lab),
    onSuccess: () => {
      toast({ title: t.lab.refer.done });
      setReferItemId(null);
      setReferLab("");
      qc.invalidateQueries({ queryKey: ["lab", "order", orderId] });
    },
    onError: (e: unknown) =>
      toast({ title: t.lab.common.error, description: (e as ApiError)?.message, variant: "destructive" }),
  });

  const statusLabel = (s: string) => (t.lab.status as Record<string, string>)[s] ?? s;
  const priorityLabel = (p: string) => (t.lab.priority as Record<string, string>)[p] ?? p;

  const d = order.data;

  return (
    <div className="space-y-6 max-w-3xl">
      <Button asChild variant="ghost" size="sm" className="text-muted-foreground -ml-2">
        <Link href="/lab">
          <ArrowLeft className="h-4 w-4 mr-1.5" aria-hidden />
          {m.backToWorklist}
        </Link>
      </Button>

      {order.isLoading ? (
        <Skeleton className="h-40 w-full" />
      ) : order.isError || !d ? (
        <p className="text-sm text-destructive">{t.lab.common.error}</p>
      ) : (
        <>
          {/* Header */}
          <Card>
            <CardHeader>
              <div className="flex items-center justify-between gap-2">
                <CardTitle className="text-lg">{d.patient_name ?? "—"}</CardTitle>
                <div className="flex items-center gap-2">
                  {d.collection_type === "home" && (
                    <Badge variant="secondary" className="gap-1">
                      <Home className="h-3 w-3" aria-hidden />
                      {t.lab.home.badge}
                    </Badge>
                  )}
                  <Badge variant={priorityVariant(d.priority)}>{priorityLabel(d.priority)}</Badge>
                  <Badge variant={orderStatusVariant(d.status)}>{statusLabel(d.status)}</Badge>
                </div>
              </div>
            </CardHeader>
            <CardContent className="text-sm text-muted-foreground space-y-1">
              {d.ordered_by_name && <p>{d.ordered_by_name}</p>}
              {d.clinical_notes && <p className="italic">“{d.clinical_notes}”</p>}
              {d.fasting_confirmed && (
                <p className="flex items-center gap-1.5 text-xs text-teal-600">
                  <FlaskConical className="h-3.5 w-3.5" aria-hidden /> {m.fasting}
                </p>
              )}
            </CardContent>
          </Card>

          {/* Tests */}
          <Card>
            <CardHeader>
              <CardTitle className="flex items-center gap-2 text-base">
                <TestTube className="h-4 w-4 text-teal-600" aria-hidden />
                {t.lab.dashboard.tests}
              </CardTitle>
            </CardHeader>
            <CardContent className="space-y-2">
              {d.items.map((it) => (
                <div key={it.id} className="rounded-md border px-3 py-2">
                  <div className="flex items-center justify-between gap-2">
                    <div className="min-w-0">
                      <p className="text-sm font-medium text-foreground truncate">{it.test_name_en}</p>
                      <p className="text-xs text-muted-foreground">
                        {it.test_code} · {it.department}
                        {it.referred_to && ` · ${t.lab.refer.referred.replace("{lab}", it.referred_to)}`}
                      </p>
                    </div>
                    <div className="flex items-center gap-2 shrink-0">
                      <Badge variant={orderStatusVariant(it.status)}>{statusLabel(it.status)}</Badge>
                      {it.status === "received" && (
                        <Button asChild size="sm" variant="outline">
                          <Link href={`/lab/result-entry/${it.id}`}>{t.lab.resultEntry.title}</Link>
                        </Button>
                      )}
                      {it.report_id && it.status === "released" && (
                        <Button asChild size="sm" variant="outline">
                          <Link href={`/lab/report/${it.report_id}`}>{t.lab.report.view}</Link>
                        </Button>
                      )}
                      {!["released", "cancelled", "referred"].includes(it.status) && (
                        <Button size="sm" variant="ghost" onClick={() => setReferItemId(referItemId === it.id ? null : it.id)}>
                          {t.lab.refer.action}
                        </Button>
                      )}
                    </div>
                  </div>
                  {referItemId === it.id && (
                    <div className="mt-2 flex gap-2">
                      <Input
                        value={referLab}
                        onChange={(e) => setReferLab(e.target.value)}
                        placeholder={t.lab.refer.lab}
                        className="h-9"
                      />
                      <Button
                        size="sm"
                        onClick={() => refer.mutate({ itemId: it.id, lab: referLab.trim() })}
                        disabled={!referLab.trim() || refer.isPending}
                      >
                        {t.lab.refer.action}
                      </Button>
                    </div>
                  )}
                </div>
              ))}
            </CardContent>
          </Card>

          {/* Home collection scheduling (L3-C) — before collection */}
          {d.status === "ordered" && d.collection_type !== "home" && (
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-base">
                  <Home className="h-4 w-4 text-teal-600" aria-hidden />
                  {t.lab.home.schedule}
                </CardTitle>
              </CardHeader>
              <CardContent className="flex flex-wrap items-end gap-3">
                <div className="flex-1 min-w-[12rem]">
                  <label className="text-xs font-medium text-muted-foreground">{t.lab.home.address}</label>
                  <Input value={homeAddr} onChange={(e) => setHomeAddr(e.target.value)} className="mt-1" />
                </div>
                <div>
                  <label className="text-xs font-medium text-muted-foreground">{t.lab.home.scheduled}</label>
                  <Input
                    type="datetime-local"
                    value={homeSched}
                    onChange={(e) => setHomeSched(e.target.value)}
                    className="mt-1"
                  />
                </div>
                <Button
                  onClick={() => scheduleHome.mutate()}
                  disabled={!homeAddr.trim() || scheduleHome.isPending}
                  variant="outline"
                >
                  {t.lab.home.schedule}
                </Button>
              </CardContent>
            </Card>
          )}

          {/* Analyzer simulator (L2-A) — available once accessioned */}
          {(d.status === "received" || d.status === "in_progress") && (
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-base">
                  <TestTube className="h-4 w-4 text-teal-600" aria-hidden />
                  {t.lab.simulate.title}
                </CardTitle>
              </CardHeader>
              <CardContent className="flex flex-wrap items-end gap-3">
                <div>
                  <label className="text-xs font-medium text-muted-foreground">{t.lab.simulate.mode}</label>
                  <select
                    value={simMode}
                    onChange={(e) => setSimMode(e.target.value)}
                    className="mt-1 block h-10 rounded-md border border-input bg-background px-3 text-sm"
                  >
                    <option value="normal">{t.lab.simulate.normal}</option>
                    <option value="abnormal">{t.lab.simulate.abnormal}</option>
                    <option value="critical">{t.lab.simulate.critical}</option>
                  </select>
                </div>
                <Button
                  onClick={() => simulate.mutate()}
                  disabled={simulate.isPending}
                  variant="outline"
                >
                  {t.lab.simulate.run}
                </Button>
              </CardContent>
            </Card>
          )}

          {/* Specimens */}
          {d.specimens.length > 0 && (
            <Card>
              <CardHeader>
                <CardTitle className="text-base">{m.orderInfo}</CardTitle>
              </CardHeader>
              <CardContent className="space-y-2">
                {d.specimens.map((s) => (
                  <div key={s.id} className="flex items-center justify-between gap-2 text-sm">
                    <span className="font-mono text-xs">{s.barcode}</span>
                    <span className="text-muted-foreground">{s.accession_number ?? "—"}</span>
                    <Badge variant={orderStatusVariant(s.status)}>{statusLabel(s.status)}</Badge>
                  </div>
                ))}
              </CardContent>
            </Card>
          )}

          {/* Collection form */}
          {(d.status === "ordered" || d.status === "collected") && (
            <Card>
              <CardHeader>
                <CardTitle className="flex items-center gap-2 text-base">
                  <FlaskConical className="h-4 w-4 text-teal-600" aria-hidden />
                  {m.title}
                </CardTitle>
              </CardHeader>
              <CardContent className="space-y-3">
                <div>
                  <label className="text-xs font-medium text-muted-foreground">{m.barcode}</label>
                  <Input
                    value={barcode}
                    onChange={(e) => setBarcode(e.target.value)}
                    placeholder={m.barcodePlaceholder}
                    className="mt-1 font-mono"
                  />
                </div>
                <div className="grid gap-3 sm:grid-cols-2">
                  <div>
                    <label className="text-xs font-medium text-muted-foreground">{m.container}</label>
                    <Input value={container} onChange={(e) => setContainer(e.target.value)} className="mt-1" />
                  </div>
                  <div>
                    <label className="text-xs font-medium text-muted-foreground">{m.site}</label>
                    <Input value={site} onChange={(e) => setSite(e.target.value)} className="mt-1" />
                  </div>
                </div>
                <label className="flex items-center gap-2 text-sm">
                  <input
                    type="checkbox"
                    checked={fasting}
                    onChange={(e) => setFasting(e.target.checked)}
                    className="h-4 w-4 rounded border-input"
                  />
                  {m.fasting}
                </label>
                <Button
                  onClick={() => collect.mutate()}
                  disabled={!barcode.trim() || collect.isPending}
                  className="bg-teal-600 hover:bg-teal-700 text-white"
                >
                  {m.confirm}
                </Button>
              </CardContent>
            </Card>
          )}
        </>
      )}
    </div>
  );
}
