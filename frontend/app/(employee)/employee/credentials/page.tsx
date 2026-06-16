"use client";

/**
 * ESS — My Credentialing & Privileges — /employee/credentials (P3.S1).
 *
 * Read-only view of the signed-in clinician's credentialing status and their
 * granted clinical privileges. Mutations live in the HR admin surface
 * (/hr/credentialing); this is the employee-facing mirror.
 */

import { useQuery } from "@tanstack/react-query";
import { ShieldCheck, BadgeCheck, GraduationCap, CheckCircle2, AlertTriangle } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { employeeApi } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

export default function MyCredentialsPage() {
  const { t, isHindi } = useI18n();
  const c = t.credentialing;
  const d = t.duty;

  const cred = useQuery({
    queryKey: ["employee", "credentialing"],
    queryFn: () => employeeApi.myCredentialing(),
  });
  const privs = useQuery({
    queryKey: ["employee", "privileges"],
    queryFn: () => employeeApi.myPrivileges(),
  });
  const cme = useQuery({
    queryKey: ["employee", "cme"],
    queryFn: () => employeeApi.myCme(),
  });

  const statusLabel: Record<string, string> = {
    verified: c.verified, under_review: c.underReview, rejected: c.rejected,
    expired: c.expired, draft: c.underReview,
    requested: c.requested, granted: c.granted, denied: c.denied, revoked: c.revoked,
  };

  return (
    <div className="max-w-3xl">
      <div className="mb-6">
        <h1 className={cn("text-2xl font-bold tracking-tight", isHindi && "font-hindi")}>{c.myTitle}</h1>
        <p className="text-sm text-muted-foreground mt-1">{c.subtitle}</p>
      </div>

      {/* Credentialing status */}
      <Card className="mb-5">
        <CardContent className="p-4">
          <div className="flex items-center gap-2 mb-3">
            <ShieldCheck className="h-4 w-4 text-primary" aria-hidden />
            <h2 className="font-semibold text-sm">{c.myStatus}</h2>
          </div>
          {cred.isLoading ? (
            <Skeleton className="h-10 w-full rounded-md" />
          ) : !cred.data ? (
            <p className="text-sm text-muted-foreground">{c.notCredentialed}</p>
          ) : (
            <div className="flex flex-wrap items-center gap-3 text-sm">
              <Badge variant={cred.data.status === "verified" ? "default" : "secondary"}>
                {statusLabel[cred.data.status] ?? cred.data.status}
              </Badge>
              {(cred.data.verified_qualifications ?? []).length > 0 && (
                <span className="text-muted-foreground">
                  {c.qualifications}: {cred.data.verified_qualifications.join(", ")}
                </span>
              )}
              {cred.data.valid_until && (
                <span className="text-muted-foreground">
                  {c.validUntil}: {cred.data.valid_until}
                </span>
              )}
            </div>
          )}
        </CardContent>
      </Card>

      {/* CME / CPD credit summary */}
      <Card className="mb-5">
        <CardContent className="p-4">
          <div className="flex items-center gap-2 mb-3">
            <GraduationCap className="h-4 w-4 text-primary" aria-hidden />
            <h2 className="font-semibold text-sm">{d.myCme}</h2>
          </div>
          {cme.isLoading ? (
            <Skeleton className="h-10 w-full rounded-md" />
          ) : !cme.data ? (
            <p className="text-sm text-muted-foreground">{d.noCme}</p>
          ) : (
            <div className="flex flex-wrap items-center gap-3 text-sm">
              <span>{d.credits}: <b>{cme.data.total_credits}</b> / {cme.data.required_credits}</span>
              {cme.data.eligible ? (
                <Badge variant="default" className="gap-1">
                  <CheckCircle2 className="h-3 w-3" aria-hidden />{d.eligible}
                </Badge>
              ) : (
                <Badge variant="destructive" className="gap-1">
                  <AlertTriangle className="h-3 w-3" aria-hidden />{d.shortfall}: {cme.data.shortfall}
                </Badge>
              )}
              <span className="text-xs text-muted-foreground">{d.window}</span>
            </div>
          )}
        </CardContent>
      </Card>

      {/* Granted privileges */}
      <Card>
        <CardContent className="p-4">
          <div className="flex items-center gap-2 mb-3">
            <BadgeCheck className="h-4 w-4 text-primary" aria-hidden />
            <h2 className="font-semibold text-sm">{c.myPrivileges}</h2>
          </div>
          {privs.isLoading ? (
            <Skeleton className="h-24 w-full rounded-md" />
          ) : !privs.data || privs.data.length === 0 ? (
            <p className="text-sm text-muted-foreground">{c.noMyPrivileges}</p>
          ) : (
            <ul className="divide-y">
              {privs.data.map((g) => (
                <li key={g.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                  <div className="min-w-0">
                    <p className="text-sm font-medium">{g.privilege_name_en ?? g.privilege_code}</p>
                    <p className="text-xs text-muted-foreground">
                      {g.category}
                      {g.expires_on && ` · ${c.expiresOn}: ${g.expires_on}`}
                    </p>
                  </div>
                  <Badge variant={g.status === "granted" ? "default" : "secondary"}>
                    {statusLabel[g.status] ?? g.status}
                  </Badge>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
