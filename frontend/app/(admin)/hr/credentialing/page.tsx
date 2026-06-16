"use client";

/**
 * Credentialing & Privileging — /hr/credentialing (HR programme P3.S1).
 *
 * Gated to hr_manager / admin. Three tabs: credentialing dossiers (verify /
 * reject — the human sign-off), privilege grant requests (grant / deny /
 * revoke — the HITL gate), and the read-only privilege catalogue. A privilege
 * can only be granted to a clinician with a current verified dossier; the
 * backend enforces this and surfaces a 400 the UI shows inline.
 */

import { useState } from "react";
import Link from "next/link";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ShieldCheck, Check, X, Ban, Loader2, ClipboardList } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { credentialingApi, ApiError } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { cn } from "@/lib/utils";

type Tab = "records" | "grants" | "catalogue";

/** Status pill: maps a backend status string to a badge variant + i18n label. */
function StatusBadge({ status }: { status: string }) {
  const { t } = useI18n();
  const c = t.credentialing;
  const labels: Record<string, string> = {
    verified: c.verified, under_review: c.underReview, rejected: c.rejected,
    expired: c.expired, draft: c.underReview,
    requested: c.requested, granted: c.granted, denied: c.denied, revoked: c.revoked,
  };
  const variant: "default" | "destructive" | "secondary" =
    status === "verified" || status === "granted" ? "default"
      : status === "rejected" || status === "denied" || status === "revoked" || status === "expired" ? "destructive"
      : "secondary";
  return <Badge variant={variant}>{labels[status] ?? status}</Badge>;
}

function CredentialingInner() {
  const { t, isHindi } = useI18n();
  const c = t.credentialing;
  const qc = useQueryClient();
  const [tab, setTab] = useState<Tab>("records");
  const [actingId, setActingId] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const records = useQuery({
    queryKey: ["hr", "credentialing", "records"],
    queryFn: () => credentialingApi.listRecords({}),
  });
  const grants = useQuery({
    queryKey: ["hr", "credentialing", "grants"],
    queryFn: () => credentialingApi.listGrants({}),
  });
  const privileges = useQuery({
    queryKey: ["hr", "credentialing", "privileges"],
    queryFn: () => credentialingApi.listPrivileges({}),
  });

  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ["hr", "credentialing"] });
  };

  const decideRecord = useMutation({
    mutationFn: ({ id, action }: { id: string; action: "verify" | "reject" }) =>
      credentialingApi.decideRecord(id, { action, primary_source_verified: action === "verify" }),
    onMutate: ({ id }) => { setActingId(id); setError(null); },
    onError: (e) => setError(e instanceof ApiError ? e.message : String(e)),
    onSettled: () => { setActingId(null); invalidate(); },
  });

  const decideGrant = useMutation({
    mutationFn: ({ id, action }: { id: string; action: "grant" | "deny" | "revoke" }) =>
      credentialingApi.decideGrant(id, { action }),
    onMutate: ({ id }) => { setActingId(id); setError(null); },
    onError: (e) => setError(e instanceof ApiError ? e.message : String(e)),
    onSettled: () => { setActingId(null); invalidate(); },
  });

  const tabs: { key: Tab; label: string }[] = [
    { key: "records", label: c.tabRecords },
    { key: "grants", label: c.tabGrants },
    { key: "catalogue", label: c.tabCatalogue },
  ];

  return (
    <div className="max-w-4xl">
      <Link href="/hr" className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-primary mb-4">
        <ArrowLeft className="h-4 w-4" aria-hidden />
        {c.back}
      </Link>

      <div className="mb-5">
        <p className="text-[11px] font-bold tracking-[0.2em] text-primary mb-2">{c.eyebrow}</p>
        <h1 className={cn("text-2xl font-bold tracking-tight", isHindi && "font-hindi")}>{c.title}</h1>
        <p className="text-sm text-muted-foreground mt-1">{c.subtitle}</p>
      </div>

      {/* HITL safety note */}
      <div className="flex items-start gap-2 rounded-lg border border-primary/20 bg-primary/5 p-3 text-xs text-muted-foreground mb-5">
        <ShieldCheck className="h-4 w-4 text-primary shrink-0 mt-0.5" aria-hidden />
        <span>{c.gateNote}</span>
      </div>

      {/* Tabs */}
      <div className="flex gap-1 border-b mb-4">
        {tabs.map((tb) => (
          <button
            key={tb.key}
            onClick={() => setTab(tb.key)}
            className={cn(
              "px-3 py-2 text-sm font-medium border-b-2 -mb-px transition-colors",
              tab === tb.key ? "border-primary text-primary" : "border-transparent text-muted-foreground hover:text-foreground",
            )}
          >
            {tb.label}
          </button>
        ))}
      </div>

      {error && (
        <div className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-sm text-destructive mb-4">
          {error}
        </div>
      )}

      {/* ── Credentialing dossiers ── */}
      {tab === "records" && (
        records.isLoading ? <Skeleton className="h-48 w-full rounded-xl" />
          : !records.data || records.data.length === 0 ? (
            <EmptyState icon={<ClipboardList className="h-8 w-8" aria-hidden />} text={c.noRecords} />
          ) : (
            <div className="space-y-3">
              {records.data.map((r) => {
                const busy = actingId === r.id && decideRecord.isPending;
                const pending = r.status === "under_review" || r.status === "draft";
                return (
                  <Card key={r.id}>
                    <CardContent className="flex flex-wrap items-center justify-between gap-3 p-4">
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          <p className="font-medium">{r.employee_name ?? r.employee_id}</p>
                          <StatusBadge status={r.status} />
                        </div>
                        <p className="text-xs text-muted-foreground mt-0.5">
                          {(r.verified_qualifications ?? []).join(", ") || "—"}
                          {r.valid_until && ` · ${c.validUntil}: ${r.valid_until}`}
                        </p>
                      </div>
                      {pending && (
                        <div className="flex gap-2 shrink-0">
                          <Button size="sm" disabled={busy} onClick={() => decideRecord.mutate({ id: r.id, action: "verify" })}>
                            {busy ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> : <Check className="h-4 w-4 mr-1" aria-hidden />}
                            {c.verify}
                          </Button>
                          <Button size="sm" variant="outline" disabled={busy} onClick={() => decideRecord.mutate({ id: r.id, action: "reject" })}>
                            <X className="h-4 w-4 mr-1" aria-hidden />
                            {c.reject}
                          </Button>
                        </div>
                      )}
                    </CardContent>
                  </Card>
                );
              })}
            </div>
          )
      )}

      {/* ── Privilege grant requests ── */}
      {tab === "grants" && (
        grants.isLoading ? <Skeleton className="h-48 w-full rounded-xl" />
          : !grants.data || grants.data.length === 0 ? (
            <EmptyState icon={<ShieldCheck className="h-8 w-8" aria-hidden />} text={c.noGrants} />
          ) : (
            <div className="space-y-3">
              {grants.data.map((g) => {
                const busy = actingId === g.id && decideGrant.isPending;
                return (
                  <Card key={g.id}>
                    <CardContent className="flex flex-wrap items-center justify-between gap-3 p-4">
                      <div className="min-w-0">
                        <div className="flex items-center gap-2">
                          <p className="font-medium">{g.privilege_name_en ?? g.privilege_code}</p>
                          <StatusBadge status={g.status} />
                        </div>
                        <p className="text-xs text-muted-foreground mt-0.5">
                          {g.employee_name ?? g.employee_id}
                          {g.category && ` · ${g.category}`}
                          {g.expires_on && ` · ${c.expiresOn}: ${g.expires_on}`}
                        </p>
                      </div>
                      <div className="flex gap-2 shrink-0">
                        {g.status === "requested" && (
                          <>
                            <Button size="sm" disabled={busy} onClick={() => decideGrant.mutate({ id: g.id, action: "grant" })}>
                              {busy ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden /> : <Check className="h-4 w-4 mr-1" aria-hidden />}
                              {c.grant}
                            </Button>
                            <Button size="sm" variant="outline" disabled={busy} onClick={() => decideGrant.mutate({ id: g.id, action: "deny" })}>
                              <X className="h-4 w-4 mr-1" aria-hidden />
                              {c.deny}
                            </Button>
                          </>
                        )}
                        {g.status === "granted" && (
                          <Button size="sm" variant="outline" disabled={busy} onClick={() => decideGrant.mutate({ id: g.id, action: "revoke" })}>
                            <Ban className="h-4 w-4 mr-1" aria-hidden />
                            {c.revoke}
                          </Button>
                        )}
                      </div>
                    </CardContent>
                  </Card>
                );
              })}
            </div>
          )
      )}

      {/* ── Privilege catalogue (read-only list) ── */}
      {tab === "catalogue" && (
        privileges.isLoading ? <Skeleton className="h-48 w-full rounded-xl" />
          : !privileges.data || privileges.data.length === 0 ? (
            <EmptyState icon={<ClipboardList className="h-8 w-8" aria-hidden />} text={c.noPrivileges} />
          ) : (
            <Card className="overflow-hidden">
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="bg-muted/40 text-left text-xs text-muted-foreground">
                    <tr>
                      <th className="px-4 py-2.5 font-medium">{c.code}</th>
                      <th className="px-4 py-2.5 font-medium">{c.name}</th>
                      <th className="px-4 py-2.5 font-medium">{c.category}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {privileges.data.map((p) => (
                      <tr key={p.id} className="border-t">
                        <td className="px-4 py-3 font-mono text-xs">{p.code}</td>
                        <td className="px-4 py-3 font-medium">{isHindi && p.name_hi ? p.name_hi : p.name_en}</td>
                        <td className="px-4 py-3 text-muted-foreground">{p.category}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </Card>
          )
      )}
    </div>
  );
}

function EmptyState({ icon, text }: { icon: React.ReactNode; text: string }) {
  return (
    <Card>
      <CardContent className="flex flex-col items-center gap-2 py-12 text-muted-foreground">
        {icon}
        <p className="text-sm">{text}</p>
      </CardContent>
    </Card>
  );
}

export default function HRCredentialingPage() {
  return (
    <AdminGuard allow={["hr_manager", "admin"]} portal="employee">
      <CredentialingInner />
    </AdminGuard>
  );
}
