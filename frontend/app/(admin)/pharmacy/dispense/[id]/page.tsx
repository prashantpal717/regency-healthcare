"use client";

/**
 * Pharmacy MVP — guided dispensing workflow (F3).
 *
 * Three-panel layout matching the spec:
 *   LEFT   — Patient / order header (name, doctor, lane, picked time, SLA)
 *   CENTER — Scan / type barcode → POST verify-item; live feedback
 *   RIGHT  — Per-item checklist (verified / pending + batch info)
 *
 * Lifecycle
 * ---------
 * 1. Initial GET /orders/{id} loads the order detail; if status is
 *    still `queued`, we auto-fire /pick once so the page is functional
 *    even if the pharmacist navigated here directly (e.g. deep-link
 *    from notifications).
 * 2. Each verify is stateless on the server — the verified flag lives
 *    in `verifiedItems` (a Set keyed by item_id) in this component.
 * 3. "Complete Order" only enables when every item is verified. POSTs
 *    /complete → backend decrements stock, generates invoice + token,
 *    returns both → we show the success card.
 * 4. "Cancel Order" prompts for a reason and POSTs /cancel.
 *
 * Auth: page wraps in <AdminGuard allow={["pharmacist", ...]}>. Backend
 * accepts the call with or without a token (matches existing pharmacy
 * router convention) but a token gets attributed in audit logs.
 */

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  AlertTriangle, ArrowLeft, Check, CheckCircle2, Clock, Loader2,
  Pill, Printer, ScanLine, ShieldAlert, User, X, XCircle, Zap,
} from "lucide-react";

import { AdminGuard } from "@/components/layout/AdminGuard";
import { PortalHeader } from "@/components/layout/PortalHeader";
import { SubstitutionPanel } from "@/components/pharmacy/SubstitutionPanel";
import { ValidationFindings } from "@/components/pharmacy/ValidationFindings";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/lib/hooks/useI18n";
import {
  pharmacyMvpApi,
  type PharmacyCompleteOrderResponse,
  type PharmacyOrderDetail,
  type PharmacyOrderItem,
  type PharmacyValidationFinding,
  type PharmacyVerifyItemResponse,
} from "@/lib/api";
import { cn } from "@/lib/utils";
import { formatDate } from "@/lib/utils/format";

interface PageProps {
  params: { id: string };  // Next 14 — plain object, not Promise
}

function formatRupees(v: number): string {
  return `₹${v.toLocaleString("en-IN", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;
}

function formatMmSs(totalSeconds: number): string {
  const sign = totalSeconds < 0 ? "-" : "";
  const abs = Math.abs(totalSeconds);
  const m = Math.floor(abs / 60);
  const s = abs % 60;
  return `${sign}${m}m ${String(s).padStart(2, "0")}s`;
}

/**
 * EmergencySlaTimer — countdown banner for is_emergency orders (spec F5).
 *
 * Renders a red pulsing strip across the top of the dispense screen.
 * Updates every second, transitions to "SLA breached" once the target
 * elapses. Hidden when `queuedAtIso` is null.
 */
function EmergencySlaTimer({
  queuedAtIso, targetSeconds,
}: {
  queuedAtIso: string | null;
  targetSeconds: number;
}) {
  const { t, isHindi } = useI18n();
  const m = t.pharmacyMvp.emergency;
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const handle = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(handle);
  }, []);
  if (!queuedAtIso) return null;
  const queuedAt = new Date(queuedAtIso).getTime();
  const elapsed = Math.max(0, Math.floor((now - queuedAt) / 1000));
  const remaining = targetSeconds - elapsed;
  const isOverdue = remaining < 0;
  const isCritical = !isOverdue && remaining <= 60;

  const banner = isOverdue
    ? m.bannerOverdue
    : m.banner.replace("{time}", formatMmSs(remaining));

  return (
    <div
      role="alert"
      aria-live="polite"
      className={cn(
        "rounded-xl px-4 py-3 text-white font-bold flex items-center justify-between shadow-lg",
        isOverdue
          ? "bg-rose-700 motion-safe:animate-pulse shadow-rose-700/40"
          : isCritical
            ? "bg-rose-600 motion-safe:animate-pulse shadow-rose-600/40"
            : "bg-gradient-to-r from-rose-600 to-red-600 shadow-rose-500/40",
      )}
    >
      <div className="flex items-center gap-2">
        <Zap className="h-5 w-5" aria-hidden />
        <span className={cn("text-sm sm:text-base", isHindi && "font-hindi")}>
          {banner}
        </span>
      </div>
      <div className="flex items-center gap-2 text-[11px] uppercase tracking-wider opacity-90">
        <span>{m.slaCountdown}</span>
        {isCritical && <span className="rounded bg-white/20 px-1.5 py-0.5">{m.slaCritical}</span>}
      </div>
    </div>
  );
}

function DispensePageInner({ fulfillmentId }: { fulfillmentId: string }) {
  const { t, isHindi } = useI18n();
  const m = t.pharmacyMvp.dispense;
  const router = useRouter();
  const queryClient = useQueryClient();

  // ── State ─────────────────────────────────────────────────────────
  const [scanInput, setScanInput] = useState("");
  const [verifiedItems, setVerifiedItems] = useState<Record<string, PharmacyOrderItem>>({});
  const [verifyError, setVerifyError] = useState<string | null>(null);
  const [verifyOk, setVerifyOk] = useState<string | null>(null);
  const [completed, setCompleted] = useState<PharmacyCompleteOrderResponse | null>(null);
  const [showCancel, setShowCancel] = useState(false);
  const [cancelReason, setCancelReason] = useState("");

  // ── Server state ──────────────────────────────────────────────────
  const { data: order, isLoading, isError } = useQuery({
    queryKey: ["pharmacy-mvp", "order", fulfillmentId],
    queryFn: () => pharmacyMvpApi.orderDetail(fulfillmentId),
    refetchOnWindowFocus: false,
    enabled: completed == null,    // freeze the query after completion
  });

  // Auto-pick if order is still queued / flagged when the page loads —
  // covers the deep-link case (notification, refresh after pick).
  const autoPickMutation = useMutation({
    mutationFn: () => pharmacyMvpApi.pickOrder(fulfillmentId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["pharmacy-mvp", "order", fulfillmentId] });
    },
  });

  useEffect(() => {
    if (!order) return;
    const pickable = ["pending", "queued", "validated", "flagged"];
    if (pickable.includes(order.status) && !autoPickMutation.isPending) {
      autoPickMutation.mutate();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [order?.status]);

  // ── Verify ────────────────────────────────────────────────────────
  const verifyMutation = useMutation({
    mutationFn: (vars: { itemId: string; scan: string }) =>
      pharmacyMvpApi.verifyItem(fulfillmentId, {
        item_id: vars.itemId,
        // Try both fields — backend matches either.
        barcode: vars.scan,
        drug_code: vars.scan,
      }),
    onSuccess: (res: PharmacyVerifyItemResponse, vars) => {
      if (res.matched && res.item) {
        setVerifiedItems((prev) => ({ ...prev, [vars.itemId]: res.item! }));
        setVerifyError(null);
        setVerifyOk(`${m.itemVerified}: ${res.item.drug_name}`);
        setScanInput("");
        // Auto-clear the success toast after 2s.
        window.setTimeout(() => setVerifyOk(null), 2000);
      } else {
        setVerifyError(
          (isHindi ? res.message_hi : res.message_en) ?? m.verificationFailed,
        );
        setVerifyOk(null);
      }
    },
    onError: () => setVerifyError(m.verificationFailed),
  });

  // The dispensing screen verifies one item at a time: the user enters
  // a code and we try it against the first NOT-yet-verified item. The
  // matching backend response confirms or rejects.
  const nextPendingItem = useMemo<PharmacyOrderItem | null>(() => {
    if (!order) return null;
    return order.items.find((it) => !verifiedItems[it.item_id]) ?? null;
  }, [order, verifiedItems]);

  const allVerified = order && order.items.length > 0 &&
    order.items.every((it) => verifiedItems[it.item_id]);

  const handleVerify = () => {
    if (!nextPendingItem) return;
    const trimmed = scanInput.trim();
    if (!trimmed) return;
    verifyMutation.mutate({ itemId: nextPendingItem.item_id, scan: trimmed });
  };

  // ── Complete ──────────────────────────────────────────────────────
  const completeMutation = useMutation({
    mutationFn: () => pharmacyMvpApi.completeOrder(fulfillmentId),
    onSuccess: (res) => {
      setCompleted(res);
      queryClient.invalidateQueries({ queryKey: ["pharmacy-mvp", "queue", "lanes"] });
    },
  });

  // ── Re-validate ───────────────────────────────────────────────────
  const validateMutation = useMutation({
    mutationFn: () => pharmacyMvpApi.runValidation(fulfillmentId),
    onSuccess: () => {
      // The server already persisted the new findings to the row;
      // invalidating triggers a fresh GET that picks them up.
      queryClient.invalidateQueries({ queryKey: ["pharmacy-mvp", "order", fulfillmentId] });
    },
  });

  // ── Cancel ────────────────────────────────────────────────────────
  const cancelMutation = useMutation({
    mutationFn: () => pharmacyMvpApi.cancelOrder(fulfillmentId, cancelReason.trim()),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["pharmacy-mvp", "queue", "lanes"] });
      router.push("/pharmacy");
    },
  });

  // ── Render ────────────────────────────────────────────────────────

  if (isError) {
    return (
      <div className="rounded-xl border bg-rose-50 border-rose-200 p-6 text-rose-700">
        <p className="font-semibold">Could not load order {fulfillmentId}</p>
      </div>
    );
  }

  if (isLoading || !order) {
    return (
      <div className="grid lg:grid-cols-12 gap-4">
        <Skeleton className="lg:col-span-3 h-96" />
        <Skeleton className="lg:col-span-5 h-96" />
        <Skeleton className="lg:col-span-4 h-96" />
      </div>
    );
  }

  // ── Success screen after Complete ─────────────────────────────────
  if (completed) {
    return (
      <div className="max-w-2xl mx-auto">
        <Card className="border-emerald-200 bg-emerald-50/60">
          <CardHeader>
            <div className="flex items-center gap-3">
              <div className="h-10 w-10 rounded-full bg-emerald-500 text-white flex items-center justify-center shrink-0">
                <CheckCircle2 className="h-6 w-6" aria-hidden />
              </div>
              <div>
                <CardTitle className={cn("text-lg", isHindi && "font-hindi")}>
                  {m.orderComplete}
                </CardTitle>
                <p className="text-xs text-muted-foreground">
                  {completed.invoice.invoice_number} · {formatDate(completed.ready_at)}
                </p>
              </div>
            </div>
          </CardHeader>
          <CardContent className="space-y-4">
            <div className="rounded-xl bg-white border-2 border-dashed border-emerald-300 p-4 text-center">
              <p className="text-[10px] uppercase tracking-wider text-muted-foreground font-semibold">
                {m.tokenIssued}
              </p>
              <p className="text-3xl font-bold text-emerald-700 tabular-nums mt-1">
                {completed.token.token_code}
              </p>
              <p className="text-xs text-muted-foreground mt-1">
                {m.counter}:{" "}
                <span className="font-medium text-foreground">
                  {isHindi ? completed.token.counter_label_hi ?? completed.token.counter_label_en : completed.token.counter_label_en}
                </span>
              </p>
            </div>

            <div className="rounded-lg bg-white border p-4">
              <p className="text-xs uppercase tracking-wider text-muted-foreground font-semibold mb-2">
                {m.invoiceTotal}
              </p>
              <div className="space-y-1 text-sm">
                {completed.invoice.line_items.map((li, i) => (
                  <div key={i} className="flex justify-between text-xs">
                    <span className="truncate pr-2">{li.description}</span>
                    <span className="tabular-nums">{formatRupees(li.total)}</span>
                  </div>
                ))}
                <hr className="my-2" />
                <div className="flex justify-between text-xs text-muted-foreground">
                  <span>Subtotal</span><span className="tabular-nums">{formatRupees(completed.invoice.subtotal)}</span>
                </div>
                {completed.invoice.discount > 0 && (
                  <div className="flex justify-between text-xs text-emerald-700">
                    <span>Discount</span><span className="tabular-nums">−{formatRupees(completed.invoice.discount)}</span>
                  </div>
                )}
                <div className="flex justify-between text-xs text-muted-foreground">
                  <span>GST</span><span className="tabular-nums">{formatRupees(completed.invoice.tax)}</span>
                </div>
                <div className="flex justify-between text-base font-bold pt-2 border-t">
                  <span>Total</span>
                  <span className="tabular-nums">{formatRupees(completed.invoice.total)}</span>
                </div>
              </div>
            </div>

            <div className="flex gap-2 flex-wrap">
              <Button onClick={() => router.push("/pharmacy")} className="flex-1">
                <ArrowLeft className="h-4 w-4 mr-1" aria-hidden />
                {m.backToQueue}
              </Button>
              <Button variant="outline" onClick={() => window.print()} className="flex-1">
                <Printer className="h-4 w-4 mr-1" aria-hidden />
                {m.printInvoice}
              </Button>
            </div>
          </CardContent>
        </Card>
      </div>
    );
  }

  // ── Main 3-panel layout ───────────────────────────────────────────
  const progress = Object.keys(verifiedItems).length;
  const total = order.items.length;

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-2 flex-wrap">
        <Button variant="ghost" size="sm" onClick={() => router.push("/pharmacy")}>
          <ArrowLeft className="h-4 w-4 mr-1" aria-hidden />
          {m.back}
        </Button>
        <div className="flex items-center gap-2">
          <Badge
            variant={order.is_emergency ? "destructive" : "secondary"}
            className={cn("uppercase tracking-wide", order.is_emergency && "animate-pulse")}
          >
            {order.is_emergency && <Zap className="h-3 w-3 mr-1" aria-hidden />}
            {order.lane.toUpperCase()}
          </Badge>
          {order.senior_review_required && (
            <Badge variant="warning" className="gap-1">
              <ShieldAlert className="h-3 w-3" aria-hidden />
              Senior review
            </Badge>
          )}
        </div>
      </div>

      {/* ── Emergency SLA banner (F5) ─────────────────────────────── */}
      {order.is_emergency && (
        <EmergencySlaTimer
          queuedAtIso={order.queued_at}
          targetSeconds={order.sla_target_seconds}
        />
      )}

      {/* ── Validation findings (F2) ──────────────────────────────── */}
      {(order.validation_findings?.length ?? 0) > 0 && (
        <ValidationFindings
          status={order.validation_status}
          findings={order.validation_findings as unknown as PharmacyValidationFinding[]}
          seniorReviewRequired={order.senior_review_required}
          onRevalidate={() => validateMutation.mutate()}
          isRevalidating={validateMutation.isPending}
        />
      )}

      <div className="grid lg:grid-cols-12 gap-4">
        {/* ── LEFT panel — order header ──────────────────────────── */}
        <Card className="lg:col-span-3">
          <CardHeader className="pb-3">
            <CardTitle className={cn("text-sm", isHindi && "font-hindi")}>
              {m.title}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3 text-sm">
            <div>
              <p className="text-[10px] uppercase tracking-wider text-muted-foreground">{m.patient}</p>
              <p className="font-semibold flex items-center gap-1">
                <User className="h-3.5 w-3.5 text-muted-foreground" aria-hidden />
                {order.patient_name}
              </p>
            </div>
            {order.doctor_name && (
              <div>
                <p className="text-[10px] uppercase tracking-wider text-muted-foreground">{m.doctor}</p>
                <p>{order.doctor_name}</p>
              </div>
            )}
            {order.hospital_name && (
              <div>
                <p className="text-[10px] uppercase tracking-wider text-muted-foreground">{m.hospital}</p>
                <p className="text-xs">{order.hospital_name}</p>
              </div>
            )}
            <div>
              <p className="text-[10px] uppercase tracking-wider text-muted-foreground">{m.order}</p>
              <p className="text-xs font-mono">{order.fulfillment_id.slice(0, 8)}…</p>
            </div>
            {order.picked_at && (
              <div className="flex items-center gap-1 text-xs text-muted-foreground">
                <Clock className="h-3 w-3" aria-hidden />
                {m.pickedAt}: {formatDate(order.picked_at)}
              </div>
            )}
            <hr />
            <div>
              <p className="text-[10px] uppercase tracking-wider text-muted-foreground mb-1">
                {t.pharmacyMvp.items}
              </p>
              <ol className="space-y-1 text-xs">
                {order.items.map((it, i) => (
                  <li key={it.item_id} className="flex items-baseline gap-1">
                    <span className="text-muted-foreground">{i + 1}.</span>
                    <span className="truncate">
                      {it.drug_name} {it.strength ? `· ${it.strength}` : ""}
                      <span className="text-muted-foreground"> × {it.quantity}</span>
                    </span>
                  </li>
                ))}
              </ol>
            </div>
            {!showCancel ? (
              <Button
                variant="outline"
                size="sm"
                onClick={() => setShowCancel(true)}
                className="w-full text-rose-600 border-rose-200 hover:bg-rose-50"
              >
                <XCircle className="h-3.5 w-3.5 mr-1" aria-hidden />
                {m.cancelOrder}
              </Button>
            ) : (
              <div className="space-y-2">
                <Input
                  value={cancelReason}
                  onChange={(e) => setCancelReason(e.target.value)}
                  placeholder={m.cancelReason}
                  className="h-8 text-xs"
                />
                <div className="flex gap-1">
                  <Button
                    variant="destructive"
                    size="sm"
                    className="flex-1 h-7 text-[11px]"
                    disabled={cancelReason.trim().length < 3 || cancelMutation.isPending}
                    onClick={() => cancelMutation.mutate()}
                  >
                    {cancelMutation.isPending ? (
                      <Loader2 className="h-3 w-3 mr-1 animate-spin" aria-hidden />
                    ) : null}
                    {m.cancelConfirm}
                  </Button>
                  <Button
                    variant="outline"
                    size="sm"
                    className="h-7 text-[11px]"
                    onClick={() => { setShowCancel(false); setCancelReason(""); }}
                  >
                    {m.cancelKeep}
                  </Button>
                </div>
              </div>
            )}
          </CardContent>
        </Card>

        {/* ── CENTER panel — scan ────────────────────────────────── */}
        <Card className="lg:col-span-5">
          <CardHeader className="pb-3">
            <CardTitle className={cn("text-sm flex items-center gap-2", isHindi && "font-hindi")}>
              <ScanLine className="h-4 w-4 text-primary" aria-hidden />
              {m.scanHeader}
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {nextPendingItem ? (
              <div className="rounded-lg border-2 border-dashed border-primary/30 bg-primary/5 p-4">
                <p className="text-[10px] uppercase tracking-wider text-muted-foreground">
                  Next item
                </p>
                <p className="text-lg font-bold mt-1">{nextPendingItem.drug_name}</p>
                <p className="text-sm text-muted-foreground">
                  {nextPendingItem.strength} · {nextPendingItem.dosage} · qty {nextPendingItem.quantity}
                </p>
              </div>
            ) : (
              <div className="rounded-lg bg-emerald-50 border border-emerald-200 p-4 text-center">
                <CheckCircle2 className="h-6 w-6 text-emerald-600 mx-auto mb-1" aria-hidden />
                <p className="text-sm font-semibold text-emerald-700">All items verified</p>
              </div>
            )}

            <form
              onSubmit={(e) => { e.preventDefault(); handleVerify(); }}
              className="flex gap-2"
            >
              <Input
                value={scanInput}
                onChange={(e) => setScanInput(e.target.value)}
                placeholder={m.scanPlaceholder}
                disabled={!nextPendingItem || verifyMutation.isPending}
                className="h-10 font-mono"
                autoFocus
              />
              <Button
                type="submit"
                disabled={!nextPendingItem || !scanInput.trim() || verifyMutation.isPending}
                className="shrink-0"
              >
                {verifyMutation.isPending ? (
                  <Loader2 className="h-4 w-4 mr-1 animate-spin" aria-hidden />
                ) : (
                  <ScanLine className="h-4 w-4 mr-1" aria-hidden />
                )}
                {verifyMutation.isPending ? m.verifying : m.verify}
              </Button>
            </form>

            {verifyError && (
              <div className="rounded-lg bg-rose-50 border border-rose-200 p-3 flex items-start gap-2 text-rose-700 text-sm">
                <X className="h-4 w-4 shrink-0 mt-0.5" aria-hidden />
                <span>{verifyError}</span>
              </div>
            )}

            {verifyOk && (
              <div className="rounded-lg bg-emerald-50 border border-emerald-200 p-3 flex items-start gap-2 text-emerald-700 text-sm">
                <Check className="h-4 w-4 shrink-0 mt-0.5" aria-hidden />
                <span>{verifyOk}</span>
              </div>
            )}

            <Button
              disabled={!allVerified || completeMutation.isPending}
              onClick={() => completeMutation.mutate()}
              className="w-full h-11 text-base font-semibold bg-emerald-600 hover:bg-emerald-700 disabled:opacity-60"
            >
              {completeMutation.isPending ? (
                <Loader2 className="h-4 w-4 mr-2 animate-spin" aria-hidden />
              ) : (
                <CheckCircle2 className="h-5 w-5 mr-2" aria-hidden />
              )}
              {m.completeOrder} ({progress}/{total})
            </Button>
          </CardContent>
        </Card>

        {/* ── RIGHT panel — checklist ────────────────────────────── */}
        <Card className="lg:col-span-4">
          <CardHeader className="pb-3">
            <CardTitle className={cn("text-sm flex items-center justify-between", isHindi && "font-hindi")}>
              <span className="flex items-center gap-2">
                <Pill className="h-4 w-4 text-primary" aria-hidden />
                {m.checklist}
              </span>
              <span className="text-xs font-medium tabular-nums text-muted-foreground">
                {progress}/{total}
              </span>
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-2">
            {order.items.map((it) => {
              const verified = verifiedItems[it.item_id];
              return (
                <div
                  key={it.item_id}
                  className={cn(
                    "rounded-lg border p-2.5 transition-colors",
                    verified ? "bg-emerald-50 border-emerald-200" : "bg-card",
                  )}
                >
                  <div className="flex items-start gap-2">
                    <div
                      className={cn(
                        "h-5 w-5 rounded-full flex items-center justify-center shrink-0 mt-0.5",
                        verified
                          ? "bg-emerald-500 text-white"
                          : "bg-muted text-muted-foreground border border-dashed",
                      )}
                    >
                      {verified ? (
                        <Check className="h-3 w-3" aria-hidden />
                      ) : (
                        <span className="text-[10px]">○</span>
                      )}
                    </div>
                    <div className="min-w-0 flex-1">
                      <p className="text-sm font-medium leading-tight">{it.drug_name}</p>
                      <p className="text-[11px] text-muted-foreground">
                        {it.strength} · {it.dosage} · qty {it.quantity}
                      </p>
                      {(verified?.batch_number ?? it.batch_number) && (
                        <p className="text-[10px] text-muted-foreground mt-1">
                          {m.batch}:{" "}
                          <span className="font-mono">
                            {verified?.batch_number ?? it.batch_number}
                          </span>
                          {(verified?.batch_expiry ?? it.batch_expiry) && (
                            <>
                              {" · "}
                              {m.expiry}:{" "}
                              {formatDate(verified?.batch_expiry ?? it.batch_expiry!)}
                            </>
                          )}
                        </p>
                      )}
                      {(verified?.near_expiry ?? it.near_expiry) && (
                        <p className="text-[10px] text-amber-700 mt-1 inline-flex items-center gap-1">
                          <AlertTriangle className="h-3 w-3" aria-hidden />
                          {m.nearExpiryWarning}
                        </p>
                      )}
                      {!it.batch_id && !verified?.batch_id && (
                        <SubstitutionPanel
                          fulfillmentId={fulfillmentId}
                          item={it}
                          hospitalId={order.hospital_id ?? undefined}
                          onProposed={() =>
                            queryClient.invalidateQueries({
                              queryKey: ["pharmacy-mvp", "order", fulfillmentId],
                            })
                          }
                        />
                      )}
                    </div>
                  </div>
                </div>
              );
            })}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

export default function DispensePage({ params }: PageProps) {
  return (
    <AdminGuard allow={["pharmacist", "admin"]} portal="pharmacy">
      <div className="space-y-6 sm:space-y-8">
        <PortalHeader portal="pharmacy" />
        <DispensePageInner fulfillmentId={params.id} />
      </div>
    </AdminGuard>
  );
}
