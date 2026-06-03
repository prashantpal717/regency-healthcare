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
import { ArrowLeft, Wallet, Plus, FileText, Percent, Loader2, Printer, PiggyBank, Boxes, LogOut, ShieldCheck } from "lucide-react";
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
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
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
        <Card><CardContent className="p-8 text-center text-sm text-muted-foreground">…</CardContent></Card>
      </div>
    );
  }

  const s = data.summary;

  return (
    <div className="max-w-3xl mx-auto px-4 py-6 space-y-5">
      <BillingNav />

      <div className="flex items-center justify-between gap-2">
        <Link href="/billing/accounts" className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground">
          <ArrowLeft className="h-4 w-4" aria-hidden /> {d.back}
        </Link>
        <div className="flex items-center gap-2">
          {data.account_type === "ipd" && <Badge className="bg-violet-600">{d.ipd}</Badge>}
          <Badge variant={data.status === "open" ? "secondary" : "outline"} className="capitalize">{data.status}</Badge>
        </div>
      </div>

      {/* Header */}
      <Card>
        <CardContent className="p-4">
          <p className="text-lg font-bold">{data.patient_name ?? "—"}</p>
          <p className="text-xs text-muted-foreground font-mono">{data.account_number}</p>
          <div className="mt-2 flex flex-wrap gap-x-6 gap-y-1 text-xs text-muted-foreground">
            <span>{d.payer}: {data.payer_name ?? d.selfPay}</span>
            {data.hospital_name && <span>{d.hospital}: {data.hospital_name}</span>}
            {data.admitted_at && <span>{d.admitted}: {new Date(data.admitted_at).toLocaleDateString("en-IN")}</span>}
            {data.discharged_at && <span>{d.discharged}: {new Date(data.discharged_at).toLocaleDateString("en-IN")}</span>}
          </div>
        </CardContent>
      </Card>

      {/* Summary + actions */}
      <Card>
        <CardContent className="p-4 space-y-3">
          <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-sm">
            <Sum label={d.summary.charges} value={formatINR(s.charges_paise)} />
            <Sum label={d.summary.tax} value={formatINR(s.tax_paise)} />
            <Sum label={d.summary.paid} value={formatINR(s.paid_paise)} />
            <Sum label={d.summary.balance} value={formatINR(s.balance_paise)} strong tone={s.balance_paise > 0 ? "red" : "emerald"} />
          </div>
          <div className="flex flex-wrap gap-2 pt-1">
            <Button size="sm" onClick={() => setModal("collect")} disabled={data.status !== "open"}>
              <Wallet className="h-4 w-4 mr-1.5" aria-hidden />{d.collect}
            </Button>
            {data.account_type === "ipd" && (
              <Button size="sm" variant="outline" onClick={() => setModal("advance")} disabled={data.status !== "open"}>
                <PiggyBank className="h-4 w-4 mr-1.5" aria-hidden />{d.advance}
              </Button>
            )}
            <Button size="sm" variant="outline" onClick={() => setModal("charge")} disabled={data.status !== "open"}>
              <Plus className="h-4 w-4 mr-1.5" aria-hidden />{d.addCharge}
            </Button>
            <Button size="sm" variant="outline" onClick={() => setModal("package")} disabled={data.status !== "open"}>
              <Boxes className="h-4 w-4 mr-1.5" aria-hidden />{d.applyPackage}
            </Button>
            <Button size="sm" variant="outline" onClick={() => setModal("discount")} disabled={data.status !== "open"}>
              <Percent className="h-4 w-4 mr-1.5" aria-hidden />{d.discount}
            </Button>
            <Button size="sm" variant="outline" onClick={() => setModal("claim")}>
              <ShieldCheck className="h-4 w-4 mr-1.5" aria-hidden />{t.billingPortal.claims.raise}
            </Button>
            <InvoiceButton id={id} />
            {data.account_type === "ipd" && data.status === "open" && (
              <DischargeButton id={id} onDone={() => qc.invalidateQueries({ queryKey: ["billing-portal", "account", id] })} />
            )}
          </div>
        </CardContent>
      </Card>

      {/* Charges */}
      <Section title={d.charges}>
        {data.charges.length === 0 ? (
          <Empty>{d.noCharges}</Empty>
        ) : (
          <table className="w-full text-sm">
            <tbody className="divide-y">
              {data.charges.map((c) => (
                <tr key={c.id}>
                  <td className="py-2">
                    <p className="font-medium">{c.description}</p>
                    <p className="text-xs text-muted-foreground capitalize">
                      {c.category} · {c.quantity}× · {c.invoiced ? d.invoiced : d.pending}
                    </p>
                  </td>
                  <td className="py-2 text-right tabular-nums font-medium">{formatINR(c.total_paise)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Section>

      {/* Payments */}
      <Section title={d.payments}>
        {data.payments.length === 0 ? (
          <Empty>{d.noPayments}</Empty>
        ) : (
          <table className="w-full text-sm">
            <tbody className="divide-y">
              {data.payments.map((p) => (
                <tr key={p.id}>
                  <td className="py-2">
                    <p className="font-medium capitalize">{p.method}</p>
                    {p.receipt_no && <p className="text-xs text-muted-foreground">{d.cols.receipt}: {p.receipt_no}</p>}
                  </td>
                  <td className={"py-2 text-right tabular-nums font-medium " + (p.amount_paise < 0 ? "text-amber-600" : "")}>
                    {formatINR(p.amount_paise)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </Section>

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

function Sum({ label, value, strong, tone }: { label: string; value: string; strong?: boolean; tone?: "red" | "emerald" }) {
  return (
    <div>
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className={"tabular-nums " + (strong ? "text-base font-bold " : "font-medium ") + (tone === "red" ? "text-red-600" : tone === "emerald" ? "text-emerald-600" : "")}>
        {value}
      </p>
    </div>
  );
}

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <div>
      <h2 className="text-sm font-bold uppercase tracking-wider text-muted-foreground mb-2">{title}</h2>
      <Card><CardContent className="p-4">{children}</CardContent></Card>
    </div>
  );
}
function Empty({ children }: { children: React.ReactNode }) {
  return <p className="text-sm text-muted-foreground text-center py-2">{children}</p>;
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
