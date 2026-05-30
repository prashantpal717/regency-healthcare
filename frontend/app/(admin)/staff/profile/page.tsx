"use client";

/**
 * Staff Profile (/staff/profile)
 *
 * Single in-portal entry-point for any staff member (admin / doctor /
 * pharmacist / senior_pharmacist / inventory_manager / nurse) to:
 *
 *   1. See the identity the system has on file (name, email, role).
 *      Read-only — there's no admin endpoint to rename a staff member
 *      from the front-end yet; that's a back-office operation.
 *   2. Rotate their own password (`POST /api/auth/staff/change-password`).
 *
 * Linked from the user-menu dropdown in the top `PortalLogoBar`. Guard
 * is intentionally permissive — every authenticated staff role can see
 * their own profile.
 *
 * Why this lives at `/staff/profile` and not under each portal:
 *   The profile is per-user, not per-portal. Pharmacy operators
 *   wanted a single canonical "where do I change my password" URL
 *   instead of a duplicate page per portal.
 */

import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useMutation } from "@tanstack/react-query";
import {
  ArrowLeft, CheckCircle2, KeyRound, Loader2, ShieldCheck, User,
} from "lucide-react";

import { AdminGuard } from "@/components/layout/AdminGuard";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { staffAuthApi } from "@/lib/api";
import { useI18n } from "@/lib/hooks/useI18n";
import { useAppStore } from "@/lib/store";
import { cn } from "@/lib/utils";

/** Pretty role labels — kept in sync with `PortalLogoBar.STAFF_ROLE_LABELS`. */
const STAFF_ROLE_LABELS: Record<string, string> = {
  admin:              "Administrator",
  doctor:             "Clinician",
  pharmacist:         "Pharmacy Staff",
  senior_pharmacist:  "Senior Pharmacist",
  inventory_manager:  "Inventory Manager",
  nurse:              "Nursing Staff",
};

function StaffProfileInner() {
  const { t, isHindi } = useI18n();
  const m = t.staffPortal.profile;
  const router = useRouter();

  // Identity from the auth store. We don't have a /staff/me endpoint —
  // everything the user needs is already in the JWT claims that the
  // login response wrote into Zustand.
  const displayName = useAppStore((s) => s.displayName);
  const username    = useAppStore((s) => s.username);
  const role        = useAppStore((s) => s.role);

  const roleLabel = role ? STAFF_ROLE_LABELS[role] ?? role : "";

  // ── Password change form state ────────────────────────────────────
  const [oldPwd,     setOldPwd]     = useState("");
  const [newPwd,     setNewPwd]     = useState("");
  const [confirmPwd, setConfirmPwd] = useState("");
  const [clientErr,  setClientErr]  = useState<string | null>(null);
  const [success,    setSuccess]    = useState(false);

  const changeMutation = useMutation({
    mutationFn: () => staffAuthApi.changePassword(oldPwd, newPwd),
    onSuccess: () => {
      setSuccess(true);
      setOldPwd(""); setNewPwd(""); setConfirmPwd("");
      // Hide success banner after 4 s so subsequent rotations get a
      // fresh visual confirmation.
      window.setTimeout(() => setSuccess(false), 4000);
    },
  });

  const serverErrStatus = (changeMutation.error as { status?: number } | null)?.status;
  const serverErr = changeMutation.error
    ? serverErrStatus === 401
      ? m.passwordWrong
      : m.passwordGenericError
    : null;

  function handleSubmit(e: React.FormEvent) {
    e.preventDefault();
    setClientErr(null);
    if (newPwd.length < 8) {
      setClientErr(m.passwordTooShort);
      return;
    }
    if (newPwd !== confirmPwd) {
      setClientErr(m.passwordMismatch);
      return;
    }
    changeMutation.mutate();
  }

  const submitDisabled =
    !oldPwd || !newPwd || !confirmPwd || changeMutation.isPending;

  return (
    <div className="space-y-6 sm:space-y-8 max-w-3xl mx-auto">
      {/* Title */}
      <header>
        <Button
          variant="ghost"
          size="sm"
          onClick={() => router.push("/staff-portal")}
          className="-ml-2 mb-2 text-muted-foreground hover:text-foreground"
        >
          <ArrowLeft className="h-4 w-4 mr-1" aria-hidden />
          {m.backToPortal}
        </Button>
        <p className="text-[11px] font-bold tracking-[0.2em] text-primary mb-2 uppercase">
          {m.eyebrow}
        </p>
        <h1 className={cn("text-2xl sm:text-3xl font-bold tracking-tight", isHindi && "font-hindi")}>
          {m.title}
        </h1>
        <p className={cn("text-sm text-muted-foreground mt-2", isHindi && "font-hindi")}>
          {m.subtitle}
        </p>
      </header>

      {/* Identity card — read-only */}
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-sm flex items-center gap-2">
            <User className="h-4 w-4 text-primary" aria-hidden />
            {m.identity}
          </CardTitle>
        </CardHeader>
        <CardContent className="grid sm:grid-cols-2 gap-4 text-sm">
          <div>
            <p className="text-[10px] uppercase tracking-wider text-muted-foreground font-semibold">
              {m.nameLabel}
            </p>
            <p className="font-medium mt-1">{displayName ?? username ?? "—"}</p>
          </div>
          <div>
            <p className="text-[10px] uppercase tracking-wider text-muted-foreground font-semibold">
              {m.emailLabel}
            </p>
            <p className="font-mono text-xs mt-1 break-all">{username ?? "—"}</p>
          </div>
          <div>
            <p className="text-[10px] uppercase tracking-wider text-muted-foreground font-semibold">
              {m.roleLabel}
            </p>
            <Badge variant="secondary" className="mt-1">{roleLabel || "—"}</Badge>
          </div>
        </CardContent>
      </Card>

      {/* Change password card */}
      <Card>
        <CardHeader className="pb-3">
          <CardTitle className="text-sm flex items-center gap-2">
            <KeyRound className="h-4 w-4 text-primary" aria-hidden />
            {m.passwordTitle}
          </CardTitle>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleSubmit} className="space-y-3 max-w-md">
            <div>
              <label className="text-xs font-medium text-muted-foreground block mb-1">
                {m.oldPassword}
              </label>
              <Input
                type="password"
                value={oldPwd}
                onChange={(e) => setOldPwd(e.target.value)}
                autoComplete="current-password"
                className="h-9"
              />
            </div>
            <div>
              <label className="text-xs font-medium text-muted-foreground block mb-1">
                {m.newPassword}
              </label>
              <Input
                type="password"
                value={newPwd}
                onChange={(e) => setNewPwd(e.target.value)}
                autoComplete="new-password"
                className="h-9"
              />
              <p className="text-[10px] text-muted-foreground mt-1">{m.passwordHelp}</p>
            </div>
            <div>
              <label className="text-xs font-medium text-muted-foreground block mb-1">
                {m.confirmPassword}
              </label>
              <Input
                type="password"
                value={confirmPwd}
                onChange={(e) => setConfirmPwd(e.target.value)}
                autoComplete="new-password"
                className="h-9"
              />
            </div>

            {/* Client-side or server-side error */}
            {(clientErr || serverErr) && (
              <div className="rounded-lg bg-rose-50 border border-rose-200 px-3 py-2 text-xs text-rose-700">
                {clientErr ?? serverErr}
              </div>
            )}

            {/* Success banner */}
            {success && (
              <div className="rounded-lg bg-emerald-50 border border-emerald-200 px-3 py-2 text-xs text-emerald-700 flex items-center gap-1.5">
                <CheckCircle2 className="h-3.5 w-3.5 shrink-0" aria-hidden />
                {m.passwordUpdated}
              </div>
            )}

            <Button type="submit" disabled={submitDisabled} className="w-full sm:w-auto">
              {changeMutation.isPending ? (
                <Loader2 className="h-4 w-4 mr-1.5 animate-spin" aria-hidden />
              ) : (
                <ShieldCheck className="h-4 w-4 mr-1.5" aria-hidden />
              )}
              {changeMutation.isPending ? m.submitting : m.submit}
            </Button>
          </form>
        </CardContent>
      </Card>
    </div>
  );
}

export default function StaffProfilePage() {
  // Permissive — every authenticated staff role lands here.
  return (
    <AdminGuard allow={["admin", "doctor", "pharmacist", "nurse"]}>
      <StaffProfileInner />
    </AdminGuard>
  );
}
