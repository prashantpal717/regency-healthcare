"use client";

/**
 * Front Desk — Billing (M19.10) — /frontdesk/billing
 *
 * Today's billable appointments split into "to collect" / "collected".
 * Reception picks a payment method and collects the consultation fee
 * (idempotent), which produces a paid invoice + payment. The invoice
 * opens in a printable overlay (window.print() with a scoped print
 * stylesheet so only the receipt prints).
 */

import { useMemo, useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  Search, IndianRupee, Loader2, Receipt, Printer, X, Stethoscope, Video, CheckCircle2, Wallet,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { useToast } from "@/lib/hooks/useToast";
import { frontDeskApi, type BillingRow, type InvoiceDetail, ApiError } from "@/lib/api";
import { useFrontDeskHospital } from "@/lib/frontdesk/hospital-context";
import { Card, CardContent } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { FrontDeskPageHeader } from "@/components/frontdesk/PageHeader";
import { formatINR } from "@/lib/utils/format";

const METHODS = ["cash", "card", "upi"] as const;
type Method = (typeof METHODS)[number];

// Amounts arrive as integer paise (E1 invariant); render rupees at the edge.
function rupee(paise: number): string {
  return formatINR(paise);
}
function tmpl(s: string, vars: Record<string, string>): string {
  return s.replace(/\{(\w+)\}/g, (_, k) => vars[k] ?? "");
}

export default function FrontDeskBillingPage() {
  const { t } = useI18n();
  const bl = t.frontDesk.billing;
  const { toast } = useToast();
  const { hospitalId } = useFrontDeskHospital();
  const qc = useQueryClient();
  const [filter, setFilter] = useState("");
  const [method, setMethod] = useState<Method>("cash");
  const [invoice, setInvoice] = useState<InvoiceDetail | null>(null);

  const boardKey = ["frontdesk", "billing", hospitalId] as const;
  const { data, isLoading } = useQuery({
    queryKey: boardKey,
    queryFn: () => frontDeskApi.billingBoard(hospitalId ?? undefined),
    enabled: !!hospitalId,
    refetchInterval: 30_000,
  });

  const collect = useMutation({
    mutationFn: (appointmentId: string) =>
      frontDeskApi.collectFee({ appointment_id: appointmentId, method }),
    onSuccess: (inv) => {
      setInvoice(inv);
      qc.invalidateQueries({ queryKey: boardKey });
    },
    onError: (err) => {
      const e = err as ApiError;
      let msg = bl.collectFailed;
      try { const b = JSON.parse(e.message ?? ""); if (b?.detail) msg = b.detail; } catch { /* */ }
      toast({ title: msg, variant: "destructive" });
    },
  });

  const viewInvoice = useMutation({
    mutationFn: (invoiceId: string) => frontDeskApi.getInvoice(invoiceId),
    onSuccess: (inv) => setInvoice(inv),
  });

  const methodLabel: Record<Method, string> = {
    cash: bl.methodCash, card: bl.methodCard, upi: bl.methodUpi,
  };

  const { unpaid, paid } = useMemo(() => {
    const f = filter.trim().toLowerCase();
    const rows = (data?.rows ?? []).filter(
      (r) => !f || r.patient_name.toLowerCase().includes(f) || r.doctor_name.toLowerCase().includes(f),
    );
    return { unpaid: rows.filter((r) => !r.paid), paid: rows.filter((r) => r.paid) };
  }, [data, filter]);

  function Row({ r }: { r: BillingRow }) {
    const isOpd = r.type === "opd";
    const busy = collect.isPending && collect.variables === r.appointment_id;
    const viewing = viewInvoice.isPending && viewInvoice.variables === r.invoice_id;
    return (
      <Card>
        <CardContent className="p-3 flex items-center gap-3">
          <span className="h-9 w-9 rounded-full bg-muted flex items-center justify-center shrink-0">
            {isOpd ? <Stethoscope className="h-4 w-4 text-blue-600" aria-hidden />
                   : <Video className="h-4 w-4 text-violet-600" aria-hidden />}
          </span>
          <div className="min-w-0 flex-1">
            <p className="font-semibold truncate">{r.patient_name}</p>
            <p className="text-xs text-muted-foreground truncate">
              {r.doctor_name} · {r.appointment_time}
              {isOpd && r.token_number != null && ` · ${bl.tokenAbbr} #${r.token_number}`}
            </p>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <span className="text-sm font-bold tabular-nums">{rupee(r.consultation_fee)}</span>
            {r.paid ? (
              <Button size="sm" variant="outline" disabled={!r.invoice_id || viewing}
                      onClick={() => r.invoice_id && viewInvoice.mutate(r.invoice_id)}>
                {viewing ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
                         : <><Receipt className="h-4 w-4 mr-1.5" aria-hidden />{bl.viewInvoice}</>}
              </Button>
            ) : (
              <Button size="sm" disabled={busy} onClick={() => collect.mutate(r.appointment_id)}>
                {busy ? <><Loader2 className="h-4 w-4 mr-1.5 animate-spin" aria-hidden />{bl.collecting}</>
                      : <><Wallet className="h-4 w-4 mr-1.5" aria-hidden />{bl.collect}</>}
              </Button>
            )}
          </div>
        </CardContent>
      </Card>
    );
  }

  return (
    <div className="space-y-6 max-w-3xl">
      <FrontDeskPageHeader title={bl.title} subtitle={bl.subtitle} />

      {/* Filter + method */}
      <div className="flex flex-col sm:flex-row gap-3">
        <div className="relative flex-1">
          <Search className="h-4 w-4 text-muted-foreground absolute left-3 top-1/2 -translate-y-1/2" aria-hidden />
          <Input className="pl-9" placeholder={bl.searchPlaceholder} value={filter} onChange={(e) => setFilter(e.target.value)} />
        </div>
        <div className="inline-flex items-center gap-2">
          <span className="text-xs text-muted-foreground whitespace-nowrap">{bl.method}:</span>
          <div className="inline-flex rounded-lg border bg-muted/40 p-1">
            {METHODS.map((m) => (
              <button
                key={m}
                type="button"
                onClick={() => setMethod(m)}
                className={
                  "px-3 py-1 rounded-md text-sm font-medium transition-colors " +
                  (method === m ? "bg-background shadow-sm text-foreground" : "text-muted-foreground hover:text-foreground")
                }
                aria-pressed={method === m}
              >
                {methodLabel[m]}
              </button>
            ))}
          </div>
        </div>
      </div>

      {isLoading ? (
        <div className="space-y-2">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-16 rounded-xl" />)}</div>
      ) : (data?.rows.length ?? 0) === 0 ? (
        <Card><CardContent className="p-8 text-center text-sm text-muted-foreground">{bl.empty}</CardContent></Card>
      ) : (
        <div className="space-y-6">
          <div>
            <h2 className="flex items-center gap-2 text-sm font-bold tracking-wider text-muted-foreground uppercase mb-3">
              <IndianRupee className="h-4 w-4" aria-hidden /> {bl.unpaid}
              <Badge variant="secondary" className="tabular-nums">{unpaid.length}</Badge>
            </h2>
            {unpaid.length === 0 ? (
              <p className="text-sm text-muted-foreground flex items-center gap-1.5 py-2">
                <CheckCircle2 className="h-4 w-4 text-emerald-600" aria-hidden /> {bl.allPaid}
              </p>
            ) : (
              <div className="space-y-2">{unpaid.map((r) => <Row key={r.appointment_id} r={r} />)}</div>
            )}
          </div>

          {paid.length > 0 && (
            <div>
              <h2 className="flex items-center gap-2 text-sm font-bold tracking-wider text-muted-foreground uppercase mb-3">
                <CheckCircle2 className="h-4 w-4" aria-hidden /> {bl.paid}
                <Badge variant="secondary" className="tabular-nums">{paid.length}</Badge>
              </h2>
              <div className="space-y-2 opacity-80">{paid.map((r) => <Row key={r.appointment_id} r={r} />)}</div>
            </div>
          )}
        </div>
      )}

      {invoice && <InvoiceOverlay invoice={invoice} onClose={() => setInvoice(null)} />}
    </div>
  );
}

function InvoiceOverlay({ invoice, onClose }: { invoice: InvoiceDetail; onClose: () => void }) {
  const { t } = useI18n();
  const bl = t.frontDesk.billing;
  const methodName = invoice.method
    ? { cash: bl.methodCash, card: bl.methodCard, upi: bl.methodUpi }[invoice.method] ?? invoice.method
    : "";

  return (
    <div className="fixed inset-0 z-50 flex items-start justify-center overflow-y-auto bg-black/50 p-4 print:bg-white print:p-0">
      {/* Scoped print stylesheet: only the invoice prints. */}
      <style>{`@media print { body * { visibility: hidden; } #fd-invoice-print, #fd-invoice-print * { visibility: visible; } #fd-invoice-print { position: absolute; inset: 0; margin: 0; box-shadow: none; } .fd-no-print { display: none !important; } }`}</style>

      <div className="my-8 w-full max-w-md">
        <div className="flex justify-end gap-2 mb-2 fd-no-print">
          <Button size="sm" variant="secondary" onClick={() => window.print()}>
            <Printer className="h-4 w-4 mr-1.5" aria-hidden />{bl.print}
          </Button>
          <Button size="sm" variant="ghost" className="bg-white/90" onClick={onClose}>
            <X className="h-4 w-4 mr-1.5" aria-hidden />{bl.close}
          </Button>
        </div>

        <div id="fd-invoice-print" className="rounded-xl bg-white p-6 shadow-xl text-sm text-slate-800">
          {/* Header */}
          <div className="flex items-start justify-between border-b pb-3 mb-3">
            <div>
              <p className="text-lg font-bold text-slate-900">{invoice.hospital_name ?? "Regency Healthcare"}</p>
              <p className="text-xs text-slate-500">{bl.invoiceTitle}</p>
            </div>
            <Badge className="bg-emerald-600">{bl.statusPaid}</Badge>
          </div>

          {/* Meta */}
          <div className="grid grid-cols-2 gap-y-1 text-xs mb-4">
            <span className="text-slate-500">{bl.invoiceNo}</span>
            <span className="text-right font-medium">{invoice.invoice_number ?? "—"}</span>
            <span className="text-slate-500">{bl.date}</span>
            <span className="text-right font-medium">{invoice.invoice_date}</span>
            <span className="text-slate-500">{bl.patient}</span>
            <span className="text-right font-medium">{invoice.patient_name}</span>
            {invoice.doctor_name && (<>
              <span className="text-slate-500">{bl.doctor}</span>
              <span className="text-right font-medium">{invoice.doctor_name}</span>
            </>)}
          </div>

          {/* Line items */}
          <table className="w-full text-xs mb-3">
            <thead>
              <tr className="border-b text-slate-500">
                <th className="text-left font-medium py-1">{bl.description}</th>
                <th className="text-center font-medium py-1">{bl.qty}</th>
                <th className="text-right font-medium py-1">{bl.amount}</th>
              </tr>
            </thead>
            <tbody>
              {invoice.line_items.map((li, i) => (
                <tr key={i} className="border-b border-dashed">
                  <td className="py-1.5">{li.description}</td>
                  <td className="py-1.5 text-center tabular-nums">{li.quantity}</td>
                  <td className="py-1.5 text-right tabular-nums">{rupee(li.total)}</td>
                </tr>
              ))}
            </tbody>
          </table>

          {/* Totals */}
          <div className="ml-auto w-1/2 text-xs space-y-1">
            <div className="flex justify-between"><span className="text-slate-500">{bl.subtotal}</span><span className="tabular-nums">{rupee(invoice.subtotal)}</span></div>
            {invoice.discount > 0 && <div className="flex justify-between"><span className="text-slate-500">{bl.discount}</span><span className="tabular-nums">−{rupee(invoice.discount)}</span></div>}
            {invoice.tax > 0 && <div className="flex justify-between"><span className="text-slate-500">{bl.tax}</span><span className="tabular-nums">{rupee(invoice.tax)}</span></div>}
            <div className="flex justify-between border-t pt-1 font-bold text-sm"><span>{bl.total}</span><span className="tabular-nums">{rupee(invoice.total)}</span></div>
          </div>

          {/* Footer */}
          <div className="mt-4 border-t pt-3 flex items-center justify-between text-xs">
            <span className="text-slate-500">
              {methodName && tmpl(bl.paidVia, { method: methodName })}
              {invoice.receipt_no && ` · ${bl.receiptNo} ${invoice.receipt_no}`}
            </span>
          </div>
          <p className="mt-3 text-center text-[11px] text-slate-400">{bl.thankYou}</p>
        </div>
      </div>
    </div>
  );
}
