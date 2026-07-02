"use client";

/**
 * Billing Account detail — /billing/accounts/[id] (Epic E4)
 *
 * The billing desk's work surface for one account: charges, payments,
 * running balance, and the counter-collection flow (collect / add charge /
 * generate invoice / discount). Money is entered in rupees, sent as paise.
 */

import { useState } from "react";
import { useParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Wallet, Plus, FileText, Percent, Loader2, Printer, PiggyBank, Boxes, LogOut, ShieldCheck, Receipt } from "lucide-react";
import Link from "next/link";
import { useRouter } from "next/navigation";

import { useI18n } from "@/lib/hooks/useI18n";
import { useToast } from "@/lib/hooks/useToast";
import {
  billingPortalApi, billingClaimsApi, ApiError,
  type CollectReceipt, type TariffPick, type PackagePick, type PayerPick,
} from "@/lib/api";
import { formatINR } from "@/lib/utils/format";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { BillingNav } from "@/components/billing/BillingNav";
import { SectionCard, StatusPill, BarMeter } from "@/components/billing/kit";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import {
  Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";

const BILLING_ROLES = ["admin", "finance", "billing_exec", "cashier"] as const;
const METHODS = ["cash", "card", "upi"] as const;
const CATEGORIES = ["consultation", "procedure", "lab", "pharmacy", "room", "other"] as const;

function toPaise(rupees: string | number): number {
  return Math.round(Number(rupees) * 100);
}
function apiError(err: unknown, fallback: string): string {
  const e = err as ApiError;
  try { const b = JSON.parse(e?.message ?? ""); if (b?.detail) return String(b.detail); } catch { /* */ }
  return fallback;
}

export default function BillingAccountDetailPage() {
  return (
    <AdminGuard allow={[...BILLING_ROLES]} portal="billing">
      <Inner />
    </AdminGuard>
  );
}

function Inner() {
  const { t } = useI18n();
  const d = t.billingPortal.detail;
  const { id } = useParams<{ id: string }>();
  const [modal, setModal] = useState<null | "collect" | "charge" | "discount" | "advance" | "package" | "claim">(null);
  const [receipt, setReceipt] = useState<CollectReceipt | null>(null);
  const { toast } = useToast();
  const qc = useQueryClient();

  const { data, isLoading } = useQuery({
    queryKey: ["billing-portal", "account", id],
    queryFn: () => billingPortalApi.account(id),
    enabled: !!id,
  });

  if (isLoading || !data) {
    return (
      <div className="max-w-3xl mx-auto px-4 py-6 space-y-4">
        <BillingNav />
        <Skeleton className="h-24 rounded-2xl" />
        <Skeleton className="h-44 rounded-2xl" />
      </div>
    );
  }

  const s = data.summary;
  const owed = s.balance_paise > 0;
  const credit = s.balance_paise < 0;
  const isOpen = data.status === "open";

  return (
    <div className="max-w-3xl mx-auto px-4 py-6 space-y-5">
      <BillingNav />

      <Link href="/billing/accounts" className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground">
        <ArrowLeft className="h-4 w-4" aria-hidden /> {d.back}
      </Link>

      {/* Patient header */}
      <div className="rounded-2xl border border-border bg-card p-4 shadow-sm">
        <div className="flex items-start gap-3">
          <span className="grid h-12 w-12 shrink-0 place-items-center rounded-xl bg-gradient-to-br from-emerald-100 to-teal-100 text-base font-bold text-emerald-700 dark:from-emerald-900/40 dark:to-teal-900/40 dark:text-emerald-300">
            {initials(data.patient_name)}
          </span>
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <p className="text-lg font-bold truncate">{data.patient_name ?? "—"}</p>
              {data.account_type === "ipd" && <StatusPill tone="violet">{d.ipd}</StatusPill>}
              <StatusPill tone={isOpen ? "teal" : "slate"}><span className="capitalize">{data.status}</span></StatusPill>
            </div>
            <p className="text-xs text-muted-foreground font-mono">{data.account_number}</p>
            <div className="mt-1.5 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground">
              <span>{d.payer}: <span className="font-medium text-foreground/80">{data.payer_name ?? d.selfPay}</span></span>
              {data.hospital_name && <span>{d.hospital}: {data.hospital_name}</span>}
              {data.admitted_at && <span>{d.admitted}: {new Date(data.admitted_at).toLocaleDateString("en-IN")}</span>}
              {data.discharged_at && <span>{d.discharged}: {new Date(data.discharged_at).toLocaleDateString("en-IN")}</span>}
            </div>
          </div>
        </div>
      </div>

      {/* Balance hero + action toolbar */}
      <div className="overflow-hidden rounded-2xl border border-emerald-100/70 bg-gradient-to-br from-emerald-50/60 via-card to-card shadow-sm dark:border-emerald-900/30 dark:from-emerald-950/20">
        <div className="p-5">
          <div className="flex flex-wrap items-end justify-between gap-4">
            <div>
              <p className="text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">
                {credit ? "Credit balance" : d.summary.balance}
              </p>
              <p className={"mt-1 text-3xl font-bold tabular-nums " + (owed ? "text-rose-600" : "text-emerald-600")}>
                {formatINR(Math.abs(s.balance_paise))}
              </p>
            </div>
            <div className="grid grid-cols-3 gap-x-5 text-right">
              <MiniStat label={d.summary.charges} value={formatINR(s.charges_paise)} />
              <MiniStat label={d.summary.tax} value={formatINR(s.tax_paise)} />
              <MiniStat label={d.summary.paid} value={formatINR(s.paid_paise)} accent />
            </div>
          </div>
          <div className="mt-4">
            <BarMeter
              value={s.paid_paise}
              max={Math.max(s.total_paise, s.paid_paise, 1)}
              tone="emerald"
              label={`${d.summary.paid} / ${d.summary.total}`}
              right={`${formatINR(s.paid_paise)} · ${formatINR(s.total_paise)}`}
            />
          </div>
        </div>
        <div className="flex flex-wrap gap-2 border-t border-emerald-100/60 bg-card/40 px-4 py-3 dark:border-emerald-900/20">
          <Button size="sm" className="bg-gradient-to-br from-emerald-500 to-teal-600 hover:from-emerald-600 hover:to-teal-700 shadow-sm shadow-emerald-500/20" onClick={() => setModal("collect")} disabled={!isOpen}>
            <Wallet className="h-4 w-4 mr-1.5" aria-hidden />{d.collect}
          </Button>
          {data.account_type === "ipd" && (
            <Button size="sm" variant="outline" onClick={() => setModal("advance")} disabled={!isOpen}>
              <PiggyBank className="h-4 w-4 mr-1.5" aria-hidden />{d.advance}
            </Button>
          )}
          <Button size="sm" variant="outline" onClick={() => setModal("charge")} disabled={!isOpen}>
            <Plus className="h-4 w-4 mr-1.5" aria-hidden />{d.addCharge}
          </Button>
          <Button size="sm" variant="outline" onClick={() => setModal("package")} disabled={!isOpen}>
            <Boxes className="h-4 w-4 mr-1.5" aria-hidden />{d.applyPackage}
          </Button>
          <Button size="sm" variant="outline" onClick={() => setModal("discount")} disabled={!isOpen}>
            <Percent className="h-4 w-4 mr-1.5" aria-hidden />{d.discount}
          </Button>
          <Button size="sm" variant="outline" onClick={() => setModal("claim")}>
            <ShieldCheck className="h-4 w-4 mr-1.5" aria-hidden />{t.billingPortal.claims.raise}
          </Button>
          <InvoiceButton id={id} />
          {data.account_type === "ipd" && isOpen && (
            <DischargeButton id={id} onDone={() => qc.invalidateQueries({ queryKey: ["billing-portal", "account", id] })} />
          )}
        </div>
      </div>

      {/* Charges */}
      <SectionCard title={d.charges} icon={Receipt} right={<span className="text-xs text-muted-foreground tabular-nums">{data.charges.length}</span>} bodyClassName="p-0">
        {data.charges.length === 0 ? (
          <p className="px-4 py-7 text-center text-sm text-muted-foreground">{d.noCharges}</p>
        ) : (
          <ul className="divide-y divide-border/70">
            {data.charges.map((c) => (
              <li key={c.id} className="flex items-center gap-3 px-4 py-2.5">
                <span className="h-2 w-2 shrink-0 rounded-full" style={{ backgroundColor: catColor(c.category) }} />
                <div className="min-w-0 flex-1">
                  <p className="font-medium truncate">{c.description}</p>
                  <p className="text-xs text-muted-foreground capitalize">
                    {c.category} · {c.quantity}× · {c.invoiced ? d.invoiced : d.pending}
                  </p>
                </div>
                <span className={"shrink-0 font-semibold tabular-nums " + (c.total_paise < 0 ? "text-emerald-600" : "")}>{formatINR(c.total_paise)}</span>
              </li>
            ))}
          </ul>
        )}
      </SectionCard>

      {/* Payments */}
      <SectionCard title={d.payments} icon={Wallet} right={<span className="text-xs text-muted-foreground tabular-nums">{data.payments.length}</span>} bodyClassName="p-0">
        {data.payments.length === 0 ? (
          <p className="px-4 py-7 text-center text-sm text-muted-foreground">{d.noPayments}</p>
        ) : (
          <ul className="divide-y divide-border/70">
            {data.payments.map((p) => (
              <li key={p.id} className="flex items-center gap-3 px-4 py-2.5">
                <span className="grid h-8 w-8 shrink-0 place-items-center rounded-lg bg-emerald-500/10 text-emerald-600">
                  <Wallet className="h-4 w-4" aria-hidden />
                </span>
                <div className="min-w-0 flex-1">
                  <p className="font-medium capitalize">{p.method}</p>
                  {p.receipt_no && <p className="text-xs text-muted-foreground">{d.cols.receipt}: {p.receipt_no}</p>}
                </div>
                <span className={"shrink-0 font-semibold tabular-nums " + (p.amount_paise < 0 ? "text-amber-600" : "text-emerald-600")}>{formatINR(p.amount_paise)}</span>
              </li>
            ))}
          </ul>
        )}
      </SectionCard>

      {modal === "collect" && <CollectDialog id={id} balance={s.balance_paise} onDone={(r) => { setModal(null); setReceipt(r); }} onClose={() => setModal(null)} />}
      {modal === "charge" && <AddChargeDialog id={id} onClose={() => setModal(null)} />}
      {modal === "discount" && <DiscountDialog id={id} onClose={() => setModal(null)} />}
      {modal === "advance" && <AdvanceDialog id={id} onClose={() => setModal(null)} />}
      {modal === "package" && <PackageDialog id={id} onClose={() => setModal(null)} />}
      {modal === "claim" && <RaiseClaimDialog accountId={id} balance={s.balance_paise} onClose={() => setModal(null)} />}
      {receipt && <ReceiptOverlay receipt={receipt} patient={data.patient_name} onClose={() => setReceipt(null)} />}
    </div>
  );
}

function initials(name: string | null): string {
  if (!name) return "—";
  return name.trim().split(/\s+/).slice(0, 2).map((w) => w[0]?.toUpperCase() ?? "").join("");
}

const CAT_COLOR: Record<string, string> = {
  consultation: "#0284c7", procedure: "#d97706", lab: "#7c3aed",
  pharmacy: "#059669", room: "#0d9488", other: "#64748b",
};
function catColor(c: string): string {
  return CAT_COLOR[c] ?? "#64748b";
}

function MiniStat({ label, value, accent }: { label: string; value: string; accent?: boolean }) {
  return (
    <div>
      <p className="text-[11px] text-muted-foreground">{label}</p>
      <p className={"text-sm font-semibold tabular-nums " + (accent ? "text-emerald-600" : "")}>{value}</p>
    </div>
  );
}

function InvoiceButton({ id }: { id: string }) {
  const { t } = useI18n();
  const d = t.billingPortal.detail;
  const { toast } = useToast();
  const qc = useQueryClient();
  const m = useMutation({
    mutationFn: () => billingPortalApi.generateInvoice(id),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["billing-portal", "account", id] }); },
    onError: (e) => toast({ title: apiError(e, t.billingPortal.common.error), variant: "destructive" }),
  });
  return (
    <Button size="sm" variant="outline" disabled={m.isPending} onClick={() => m.mutate()}>
      {m.isPending ? <Loader2 className="h-4 w-4 mr-1.5 animate-spin" aria-hidden /> : <FileText className="h-4 w-4 mr-1.5" aria-hidden />}
      {d.generateInvoice}
    </Button>
  );
}

function DischargeButton({ id, onDone }: { id: string; onDone: () => void }) {
  const { t } = useI18n();
  const d = t.billingPortal.detail;
  const { toast } = useToast();
  const m = useMutation({
    mutationFn: () => billingPortalApi.discharge(id),
    onSuccess: () => { onDone(); },
    onError: (e) => toast({ title: apiError(e, t.billingPortal.common.error), variant: "destructive" }),
  });
  return (
    <Button size="sm" variant="outline" className="text-red-600 border-red-200" disabled={m.isPending} onClick={() => m.mutate()}>
      {m.isPending ? <Loader2 className="h-4 w-4 mr-1.5 animate-spin" aria-hidden /> : <LogOut className="h-4 w-4 mr-1.5" aria-hidden />}
      {d.discharge}
    </Button>
  );
}

function AdvanceDialog({ id, onClose }: { id: string; onClose: () => void }) {
  const { t } = useI18n();
  const av = t.billingPortal.advance;
  const cm = t.billingPortal.common;
  const { toast } = useToast();
  const qc = useQueryClient();
  const [amount, setAmount] = useState("");
  const [method, setMethod] = useState<(typeof METHODS)[number]>("cash");
  const methodLabel: Record<string, string> = { cash: cm.methodCash, card: cm.methodCard, upi: cm.methodUpi };

  const m = useMutation({
    mutationFn: () => billingPortalApi.advance(id, { amount_paise: toPaise(amount), method }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["billing-portal", "account", id] }); onClose(); },
    onError: (e) => toast({ title: apiError(e, cm.error), variant: "destructive" }),
  });

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader><DialogTitle>{av.title}</DialogTitle></DialogHeader>
        <div className="space-y-3">
          <Labeled label={av.amount}>
            <Input type="number" min={0} step="0.01" value={amount} onChange={(e) => setAmount(e.target.value)} autoFocus />
          </Labeled>
          <Labeled label={av.method}>
            <Select value={method} onValueChange={(v) => setMethod(v as (typeof METHODS)[number])}>
              <SelectTrigger><SelectValue /></SelectTrigger>
              <SelectContent>{METHODS.map((mm) => <SelectItem key={mm} value={mm}>{methodLabel[mm]}</SelectItem>)}</SelectContent>
            </Select>
          </Labeled>
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>{cm.cancel}</Button>
          <Button disabled={!(Number(amount) > 0) || m.isPending} onClick={() => m.mutate()}>
            {m.isPending && <Loader2 className="h-4 w-4 mr-1.5 animate-spin" aria-hidden />}{av.confirm}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function PackageDialog({ id, onClose }: { id: string; onClose: () => void }) {
  const { t } = useI18n();
  const pk = t.billingPortal.pkg;
  const cm = t.billingPortal.common;
  const { toast } = useToast();
  const qc = useQueryClient();
  const [packageId, setPackageId] = useState<string>("");

  const { data: packages } = useQuery({
    queryKey: ["billing-portal", "packages"],
    queryFn: () => billingPortalApi.listPackages(),
  });

  const m = useMutation({
    mutationFn: () => billingPortalApi.applyPackage(id, { package_id: packageId }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["billing-portal", "account", id] }); onClose(); },
    onError: (e) => toast({ title: apiError(e, cm.error), variant: "destructive" }),
  });

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader><DialogTitle>{pk.title}</DialogTitle></DialogHeader>
        {(packages?.length ?? 0) === 0 ? (
          <p className="text-sm text-muted-foreground py-2">{pk.empty}</p>
        ) : (
          <Select value={packageId} onValueChange={setPackageId}>
            <SelectTrigger><SelectValue placeholder={pk.select} /></SelectTrigger>
            <SelectContent>
              {(packages ?? []).map((p: PackagePick) => (
                <SelectItem key={p.id} value={p.id}>{p.name_en} — {formatINR(p.price_paise)}</SelectItem>
              ))}
            </SelectContent>
          </Select>
        )}
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>{cm.cancel}</Button>
          <Button disabled={!packageId || m.isPending} onClick={() => m.mutate()}>
            {m.isPending && <Loader2 className="h-4 w-4 mr-1.5 animate-spin" aria-hidden />}{pk.apply}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function CollectDialog({ id, balance, onDone, onClose }: { id: string; balance: number; onDone: (r: CollectReceipt) => void; onClose: () => void }) {
  const { t } = useI18n();
  const c = t.billingPortal.collect;
  const cm = t.billingPortal.common;
  const { toast } = useToast();
  const qc = useQueryClient();
  const [amount, setAmount] = useState(balance > 0 ? (balance / 100).toFixed(2) : "");
  const [method, setMethod] = useState<(typeof METHODS)[number]>("cash");
  const [reference, setReference] = useState("");

  const m = useMutation({
    mutationFn: () =>
      billingPortalApi.collect(id, { amount_paise: toPaise(amount), method, reference_no: reference || undefined }),
    onSuccess: (r) => {
      qc.invalidateQueries({ queryKey: ["billing-portal", "account", id] });
      toast({ title: c.success });
      onDone(r);
    },
    onError: (e) => toast({ title: apiError(e, cm.error), variant: "destructive" }),
  });

  const methodLabel: Record<string, string> = { cash: cm.methodCash, card: cm.methodCard, upi: cm.methodUpi };
  const valid = Number(amount) > 0;

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader><DialogTitle>{c.title}</DialogTitle></DialogHeader>
        <div className="space-y-3">
          <Labeled label={c.amount}>
            <Input type="number" min={0} step="0.01" value={amount} onChange={(e) => setAmount(e.target.value)} autoFocus />
          </Labeled>
          <Labeled label={c.method}>
            <Select value={method} onValueChange={(v) => setMethod(v as (typeof METHODS)[number])}>
              <SelectTrigger><SelectValue /></SelectTrigger>
              <SelectContent>
                {METHODS.map((mm) => <SelectItem key={mm} value={mm}>{methodLabel[mm]}</SelectItem>)}
              </SelectContent>
            </Select>
          </Labeled>
          <Labeled label={c.reference}>
            <Input value={reference} onChange={(e) => setReference(e.target.value)} />
          </Labeled>
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>{cm.cancel}</Button>
          <Button disabled={!valid || m.isPending} onClick={() => m.mutate()}>
            {m.isPending && <Loader2 className="h-4 w-4 mr-1.5 animate-spin" aria-hidden />}{c.confirm}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function AddChargeDialog({ id, onClose }: { id: string; onClose: () => void }) {
  const { t } = useI18n();
  const ac = t.billingPortal.addCharge;
  const cm = t.billingPortal.common;
  const { toast } = useToast();
  const qc = useQueryClient();
  const [mode, setMode] = useState<"catalogue" | "custom">("catalogue");
  const [tariffId, setTariffId] = useState("");
  const [form, setForm] = useState({ description: "", category: "procedure", quantity: "1", unitPrice: "", taxable: false, gstRate: "0" });

  const { data: tariffs } = useQuery({
    queryKey: ["billing-portal", "tariffs"],
    queryFn: () => billingPortalApi.listTariffs(),
    enabled: mode === "catalogue",
  });

  // Map a tariff category to a valid invoice line category.
  const catMap: Record<string, string> = {
    consultation: "consultation", procedure: "procedure", lab: "lab",
    investigation: "lab", radiology: "lab", bed: "room", ot: "procedure",
    nursing: "other", consumable: "other", package: "other", pharmacy: "pharmacy",
    service: "other", other: "other",
  };

  const m = useMutation({
    mutationFn: () => {
      const qty = Number(form.quantity) || 1;
      if (mode === "catalogue") {
        const tf = (tariffs ?? []).find((x) => x.id === tariffId);
        return billingPortalApi.addCharge(id, {
          description: tf?.name_en ?? "Service",
          category: catMap[tf?.category ?? "other"] ?? "other",
          quantity: qty,
          tariff_id: tariffId,
        });
      }
      return billingPortalApi.addCharge(id, {
        description: form.description.trim(),
        category: form.category,
        quantity: qty,
        unit_price_paise: toPaise(form.unitPrice),
        is_taxable: form.taxable,
        gst_rate: Number(form.gstRate) || 0,
      });
    },
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["billing-portal", "account", id] }); onClose(); },
    onError: (e) => toast({ title: apiError(e, cm.error), variant: "destructive" }),
  });

  const valid = mode === "catalogue"
    ? !!tariffId
    : form.description.trim().length >= 1 && form.unitPrice !== "" && Number(form.unitPrice) >= 0;

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader><DialogTitle>{ac.title}</DialogTitle></DialogHeader>

        <div className="inline-flex rounded-lg border bg-muted/40 p-1 mb-1">
          {(["catalogue", "custom"] as const).map((md) => (
            <button
              key={md}
              type="button"
              onClick={() => setMode(md)}
              className={"px-3 py-1 rounded-md text-sm font-medium transition-colors " + (mode === md ? "bg-background shadow-sm" : "text-muted-foreground")}
              aria-pressed={mode === md}
            >
              {md === "catalogue" ? ac.fromCatalogue : ac.custom}
            </button>
          ))}
        </div>

        <div className="space-y-3">
          {mode === "catalogue" ? (
            <>
              <Labeled label={ac.fromCatalogue}>
                <Select value={tariffId} onValueChange={setTariffId}>
                  <SelectTrigger><SelectValue placeholder={ac.pickItem} /></SelectTrigger>
                  <SelectContent>
                    {(tariffs ?? []).map((tf: TariffPick) => (
                      <SelectItem key={tf.id} value={tf.id}>{tf.name_en} — {formatINR(tf.base_price_paise)}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </Labeled>
              <Labeled label={ac.qty}>
                <Input type="number" min={1} value={form.quantity} onChange={(e) => setForm({ ...form, quantity: e.target.value })} />
              </Labeled>
            </>
          ) : (
            <>
              <Labeled label={ac.description}>
                <Input value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} autoFocus />
              </Labeled>
              <div className="grid grid-cols-2 gap-3">
                <Labeled label={ac.category}>
                  <Select value={form.category} onValueChange={(v) => setForm({ ...form, category: v })}>
                    <SelectTrigger><SelectValue /></SelectTrigger>
                    <SelectContent>
                      {CATEGORIES.map((c) => <SelectItem key={c} value={c} className="capitalize">{c}</SelectItem>)}
                    </SelectContent>
                  </Select>
                </Labeled>
                <Labeled label={ac.qty}>
                  <Input type="number" min={1} value={form.quantity} onChange={(e) => setForm({ ...form, quantity: e.target.value })} />
                </Labeled>
              </div>
              <div className="grid grid-cols-2 gap-3 items-end">
                <Labeled label={ac.unitPrice}>
                  <Input type="number" min={0} step="0.01" value={form.unitPrice} onChange={(e) => setForm({ ...form, unitPrice: e.target.value })} />
                </Labeled>
                <label className="flex items-center gap-2 text-sm pb-2">
                  <input type="checkbox" checked={form.taxable} onChange={(e) => setForm({ ...form, taxable: e.target.checked })} />
                  {ac.taxable}
                </label>
              </div>
              {form.taxable && (
                <Labeled label={ac.gstRate}>
                  <Input type="number" min={0} max={100} step="0.01" value={form.gstRate} onChange={(e) => setForm({ ...form, gstRate: e.target.value })} />
                </Labeled>
              )}
            </>
          )}
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>{cm.cancel}</Button>
          <Button disabled={!valid || m.isPending} onClick={() => m.mutate()}>
            {m.isPending && <Loader2 className="h-4 w-4 mr-1.5 animate-spin" aria-hidden />}{ac.add}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function DiscountDialog({ id, onClose }: { id: string; onClose: () => void }) {
  const { t } = useI18n();
  const dc = t.billingPortal.discount;
  const cm = t.billingPortal.common;
  const { toast } = useToast();
  const qc = useQueryClient();
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("");

  const m = useMutation({
    mutationFn: () => billingPortalApi.discount(id, { amount_paise: toPaise(amount), reason: reason.trim() }),
    onSuccess: () => { qc.invalidateQueries({ queryKey: ["billing-portal", "account", id] }); onClose(); },
    onError: (e) => toast({ title: apiError(e, cm.error), variant: "destructive" }),
  });

  const valid = Number(amount) > 0 && reason.trim().length >= 2;

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader><DialogTitle>{dc.title}</DialogTitle></DialogHeader>
        <div className="space-y-3">
          <Labeled label={dc.amount}>
            <Input type="number" min={0} step="0.01" value={amount} onChange={(e) => setAmount(e.target.value)} autoFocus />
          </Labeled>
          <Labeled label={dc.reason}>
            <Input value={reason} onChange={(e) => setReason(e.target.value)} />
          </Labeled>
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>{cm.cancel}</Button>
          <Button disabled={!valid || m.isPending} onClick={() => m.mutate()}>
            {m.isPending && <Loader2 className="h-4 w-4 mr-1.5 animate-spin" aria-hidden />}{dc.apply}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

function Labeled({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="block space-y-1">
      <span className="text-xs font-medium text-muted-foreground">{label}</span>
      {children}
    </label>
  );
}

function ReceiptOverlay({ receipt, patient, onClose }: { receipt: CollectReceipt; patient: string | null; onClose: () => void }) {
  const { t } = useI18n();
  const c = t.billingPortal.collect;
  const cm = t.billingPortal.common;
  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-black/50 p-4 print:bg-white print:p-0">
      <style>{`@media print { body * { visibility: hidden; } #bp-receipt, #bp-receipt * { visibility: visible; } #bp-receipt { position: absolute; inset: 0; margin: 0; box-shadow: none; } .bp-no-print { display: none !important; } }`}</style>
      <div className="my-8 w-full max-w-sm">
        <div className="flex justify-end gap-2 mb-2 bp-no-print">
          <Button size="sm" variant="secondary" onClick={() => window.print()}><Printer className="h-4 w-4 mr-1.5" aria-hidden />{cm.print}</Button>
          <Button size="sm" variant="ghost" className="bg-white/90" onClick={onClose}>{cm.close}</Button>
        </div>
        <div id="bp-receipt" className="rounded-xl bg-white p-6 shadow-xl text-sm text-slate-800">
          <p className="text-lg font-bold text-slate-900">{c.success}</p>
          <p className="text-xs text-slate-500 mb-3">{c.receiptNo}: {receipt.receipt_no}</p>
          <div className="grid grid-cols-2 gap-y-1 text-xs">
            {patient && (<><span className="text-slate-500">Patient</span><span className="text-right font-medium">{patient}</span></>)}
            <span className="text-slate-500">Invoice</span><span className="text-right font-medium">{receipt.invoice_number}</span>
            <span className="text-slate-500">Method</span><span className="text-right font-medium capitalize">{receipt.method}</span>
          </div>
          <div className="mt-3 border-t pt-2 flex justify-between font-bold">
            <span>{c.amount}</span><span className="tabular-nums">{formatINR(receipt.amount_paise, 2)}</span>
          </div>
          <div className="flex justify-between text-xs text-slate-500 mt-1">
            <span>{c.balance}</span><span className="tabular-nums">{formatINR(receipt.balance_paise, 2)}</span>
          </div>
        </div>
      </div>
    </div>
  );
}

function RaiseClaimDialog({ accountId, balance, onClose }: { accountId: string; balance: number; onClose: () => void }) {
  const { t } = useI18n();
  const cl = t.billingPortal.claims;
  const cm = t.billingPortal.common;
  const { toast } = useToast();
  const router = useRouter();
  const [payerId, setPayerId] = useState("");
  const [policy, setPolicy] = useState("");
  const [member, setMember] = useState("");
  const [claimed, setClaimed] = useState(balance > 0 ? (balance / 100).toFixed(2) : "");
  const [copay, setCopay] = useState("");

  const { data: payers } = useQuery({
    queryKey: ["billing-portal", "payers"],
    queryFn: () => billingPortalApi.listPayers(),
  });
  const claimablePayers = (payers ?? []).filter((p: PayerPick) => p.type !== "self_pay");

  const m = useMutation({
    mutationFn: () =>
      billingClaimsApi.create({
        account_id: accountId, payer_id: payerId,
        policy_no: policy || undefined, member_id: member || undefined,
        claimed_paise: toPaise(claimed), copay_paise: copay ? toPaise(copay) : 0,
      }),
    onSuccess: (claim) => { onClose(); router.push(`/billing/claims/${claim.id}`); },
    onError: (e) => toast({ title: apiError(e, cm.error), variant: "destructive" }),
  });

  const valid = !!payerId && Number(claimed) > 0;

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader><DialogTitle>{cl.raiseTitle}</DialogTitle></DialogHeader>
        <div className="space-y-3">
          <Labeled label={cl.fields.payer}>
            {claimablePayers.length === 0 ? (
              <p className="text-sm text-muted-foreground">{cl.noPayers}</p>
            ) : (
              <Select value={payerId} onValueChange={setPayerId}>
                <SelectTrigger><SelectValue placeholder={cl.selectPayer} /></SelectTrigger>
                <SelectContent>
                  {claimablePayers.map((p: PayerPick) => <SelectItem key={p.id} value={p.id}>{p.name}</SelectItem>)}
                </SelectContent>
              </Select>
            )}
          </Labeled>
          <div className="grid grid-cols-2 gap-3">
            <Labeled label={cl.fields.policy}><Input value={policy} onChange={(e) => setPolicy(e.target.value)} /></Labeled>
            <Labeled label={cl.fields.member}><Input value={member} onChange={(e) => setMember(e.target.value)} /></Labeled>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <Labeled label={cl.fields.claimed}><Input type="number" min={0} step="0.01" value={claimed} onChange={(e) => setClaimed(e.target.value)} /></Labeled>
            <Labeled label={cl.fields.copay}><Input type="number" min={0} step="0.01" value={copay} onChange={(e) => setCopay(e.target.value)} /></Labeled>
          </div>
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>{cm.cancel}</Button>
          <Button disabled={!valid || m.isPending} onClick={() => m.mutate()}>
            {m.isPending && <Loader2 className="h-4 w-4 mr-1.5 animate-spin" aria-hidden />}{cl.create}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}
