"use client";

import { useQuery } from "@tanstack/react-query";
import {
  billingApi,
  type InvoiceListItem,
  type InvoiceDetail,
  type BillingSummary,
} from "@/lib/api";
import { useAppStore } from "@/lib/store";
import { useRequireAuth } from "@/lib/hooks/useRequireAuth";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Receipt,
  IndianRupee,
  ChevronRight,
  ArrowLeft,
  Calendar,
  Building2,
  CreditCard,
  Banknote,
  Smartphone,
  Shield,
  AlertCircle,
  CheckCircle2,
  Clock,
} from "lucide-react";
import { useState } from "react";

function formatDate(d: string) {
  return new Date(d).toLocaleDateString("en-IN", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

function formatCurrency(amount: number) {
  return new Intl.NumberFormat("en-IN", {
    style: "currency",
    currency: "INR",
    maximumFractionDigits: 0,
  }).format(amount);
}

function statusConfig(status: string) {
  switch (status) {
    case "paid": return { variant: "default" as const, label: "Paid", icon: CheckCircle2, color: "text-green-600" };
    case "partial": return { variant: "secondary" as const, label: "Partial", icon: Clock, color: "text-amber-600" };
    default: return { variant: "destructive" as const, label: "Unpaid", icon: AlertCircle, color: "text-red-600" };
  }
}

function paymentMethodIcon(method: string) {
  switch (method) {
    case "card": return <CreditCard className="h-4 w-4" />;
    case "upi": return <Smartphone className="h-4 w-4" />;
    case "insurance": return <Shield className="h-4 w-4" />;
    default: return <Banknote className="h-4 w-4" />;
  }
}

function categoryColor(cat: string) {
  const map: Record<string, string> = {
    consultation: "bg-blue-100 text-blue-700",
    lab: "bg-purple-100 text-purple-700",
    pharmacy: "bg-green-100 text-green-700",
    procedure: "bg-orange-100 text-orange-700",
    room: "bg-pink-100 text-pink-700",
  };
  return map[cat] ?? "bg-gray-100 text-gray-700";
}

export default function BillingPage() {
  useRequireAuth();
  const patientId = useAppStore((s) => s.patientId);
  const [selectedInvoice, setSelectedInvoice] = useState<string | null>(null);

  const { data: summary, isLoading: summaryLoading } = useQuery({
    queryKey: ["billing-summary", patientId],
    queryFn: () => billingApi.summary(patientId!),
    enabled: !!patientId,
  });

  const { data: invoices, isLoading } = useQuery({
    queryKey: ["invoices", patientId],
    queryFn: () => billingApi.list(patientId!),
    enabled: !!patientId,
  });

  const { data: detail } = useQuery({
    queryKey: ["invoice-detail", selectedInvoice],
    queryFn: () => billingApi.detail(selectedInvoice!),
    enabled: !!selectedInvoice,
  });

  if (selectedInvoice && detail) {
    const sc = statusConfig(detail.status);
    return (
      <div className="space-y-6">
        <Button variant="ghost" onClick={() => setSelectedInvoice(null)} className="gap-2">
          <ArrowLeft className="h-4 w-4" /> Back to Billing
        </Button>

        <Card>
          <CardHeader>
            <div className="flex items-center justify-between">
              <div>
                <CardTitle className="text-xl">
                  Invoice {detail.invoice_number || `#${detail.id.slice(0, 8)}`}
                </CardTitle>
                <p className="text-sm text-muted-foreground mt-1">
                  <Calendar className="inline h-3.5 w-3.5 mr-1" />
                  {formatDate(detail.invoice_date)}
                  {detail.hospital_name && (
                    <span className="ml-3">
                      <Building2 className="inline h-3.5 w-3.5 mr-1" />
                      {detail.hospital_name}
                    </span>
                  )}
                </p>
              </div>
              <Badge variant={sc.variant}>{sc.label}</Badge>
            </div>
          </CardHeader>
          <CardContent className="space-y-6">
            <div className="border rounded-lg overflow-hidden">
              <table className="w-full text-sm">
                <thead className="bg-muted">
                  <tr>
                    <th className="px-4 py-3 text-left font-medium">Description</th>
                    <th className="px-4 py-3 text-center font-medium">Category</th>
                    <th className="px-4 py-3 text-right font-medium">Qty</th>
                    <th className="px-4 py-3 text-right font-medium">Price</th>
                    <th className="px-4 py-3 text-right font-medium">Total</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {detail.line_items.map((item) => (
                    <tr key={item.id}>
                      <td className="px-4 py-3 font-medium">{item.description}</td>
                      <td className="px-4 py-3 text-center">
                        <span className={`inline-block px-2 py-0.5 rounded-full text-xs font-medium capitalize ${categoryColor(item.category)}`}>
                          {item.category}
                        </span>
                      </td>
                      <td className="px-4 py-3 text-right">{item.quantity}</td>
                      <td className="px-4 py-3 text-right">{formatCurrency(item.unit_price)}</td>
                      <td className="px-4 py-3 text-right font-medium">{formatCurrency(item.total)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="flex justify-end">
              <div className="w-72 space-y-2 text-sm">
                <div className="flex justify-between"><span>Subtotal</span><span>{formatCurrency(detail.subtotal)}</span></div>
                {detail.discount > 0 && (
                  <div className="flex justify-between text-green-600"><span>Discount</span><span>-{formatCurrency(detail.discount)}</span></div>
                )}
                <div className="flex justify-between"><span>Tax (GST)</span><span>{formatCurrency(detail.tax)}</span></div>
                <div className="flex justify-between font-bold text-base border-t pt-2">
                  <span>Total</span><span>{formatCurrency(detail.total)}</span>
                </div>
                <div className="flex justify-between text-green-600">
                  <span>Paid</span><span>{formatCurrency(detail.amount_paid)}</span>
                </div>
                {detail.total - detail.amount_paid > 0 && (
                  <div className="flex justify-between text-red-600 font-medium">
                    <span>Outstanding</span><span>{formatCurrency(detail.total - detail.amount_paid)}</span>
                  </div>
                )}
              </div>
            </div>

            {detail.payments.length > 0 && (
              <div>
                <h3 className="font-semibold mb-3">Payment History</h3>
                <div className="space-y-2">
                  {detail.payments.map((p) => (
                    <div key={p.id} className="flex items-center justify-between p-3 bg-muted/50 rounded-lg">
                      <div className="flex items-center gap-3">
                        {paymentMethodIcon(p.method)}
                        <div>
                          <span className="font-medium capitalize">{p.method}</span>
                          {p.reference_no && <span className="text-sm text-muted-foreground ml-2">Ref: {p.reference_no}</span>}
                        </div>
                      </div>
                      <div className="text-right">
                        <div className="font-medium">{formatCurrency(p.amount)}</div>
                        <div className="text-xs text-muted-foreground">{formatDate(p.paid_at)}</div>
                      </div>
                    </div>
                  ))}
                </div>
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    );
  }

  return (
    <div className="space-y-6">
      <div>
        <p className="text-[11px] font-semibold tracking-[0.15em] uppercase text-blue-600/80 mb-1">
          PATIENT PORTAL
        </p>
        <h1 className="text-2xl sm:text-3xl font-bold tracking-tight">Billing & Payments</h1>
        <p className="text-sm text-muted-foreground mt-1">View your invoices, payments, and billing history</p>
      </div>

      {summaryLoading ? (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          {[1, 2, 3, 4].map((i) => <Skeleton key={i} className="h-24 rounded-lg" />)}
        </div>
      ) : summary && (
        <div className="grid grid-cols-2 md:grid-cols-4 gap-4">
          <Card>
            <CardContent className="pt-4 pb-4">
              <div className="flex items-center gap-2 mb-2">
                <div className="h-8 w-8 rounded-full bg-blue-500/10 flex items-center justify-center shrink-0">
                  <IndianRupee className="h-4 w-4 text-blue-600" aria-hidden />
                </div>
                <p className="text-xs text-muted-foreground font-medium">Total Billed</p>
              </div>
              <p className="text-xl font-bold tracking-tight">{formatCurrency(summary.total_billed)}</p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="pt-4 pb-4">
              <div className="flex items-center gap-2 mb-2">
                <div className="h-8 w-8 rounded-full bg-green-500/10 flex items-center justify-center shrink-0">
                  <CheckCircle2 className="h-4 w-4 text-green-600" aria-hidden />
                </div>
                <p className="text-xs text-muted-foreground font-medium">Total Paid</p>
              </div>
              <p className="text-xl font-bold tracking-tight text-green-600">{formatCurrency(summary.total_paid)}</p>
            </CardContent>
          </Card>
          <Card className={summary.outstanding > 0 ? "ring-1 ring-red-200" : ""}>
            <CardContent className="pt-4 pb-4">
              <div className="flex items-center gap-2 mb-2">
                <div className={`h-8 w-8 rounded-full flex items-center justify-center shrink-0 ${summary.outstanding > 0 ? "bg-red-500/10" : "bg-green-500/10"}`}>
                  <AlertCircle className={`h-4 w-4 ${summary.outstanding > 0 ? "text-red-600" : "text-green-600"}`} aria-hidden />
                </div>
                <p className="text-xs text-muted-foreground font-medium">Outstanding</p>
              </div>
              <p className={`text-xl font-bold tracking-tight ${summary.outstanding > 0 ? "text-red-600" : "text-green-600"}`}>
                {formatCurrency(summary.outstanding)}
              </p>
            </CardContent>
          </Card>
          <Card>
            <CardContent className="pt-4 pb-4">
              <div className="flex items-center gap-2 mb-2">
                <div className="h-8 w-8 rounded-full bg-amber-500/10 flex items-center justify-center shrink-0">
                  <Clock className="h-4 w-4 text-amber-600" aria-hidden />
                </div>
                <p className="text-xs text-muted-foreground font-medium">Unpaid Invoices</p>
              </div>
              <p className="text-xl font-bold tracking-tight">{summary.unpaid_count}</p>
            </CardContent>
          </Card>
        </div>
      )}

      {isLoading ? (
        <div className="space-y-3">
          {[1, 2, 3].map((i) => <Skeleton key={i} className="h-20 rounded-lg" />)}
        </div>
      ) : !invoices?.length ? (
        <Card>
          <CardContent className="py-12 text-center">
            <Receipt className="h-12 w-12 mx-auto text-muted-foreground/50 mb-3" />
            <p className="text-muted-foreground">No invoices available yet</p>
          </CardContent>
        </Card>
      ) : (
        <div className="space-y-3">
          {invoices.map((inv: InvoiceListItem) => {
            const sc = statusConfig(inv.status);
            return (
              <Card key={inv.id} className="cursor-pointer hover:shadow-md transition-shadow" onClick={() => setSelectedInvoice(inv.id)}>
                <CardContent className="py-4">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-3">
                      <div className={`rounded-full p-2.5 ${inv.status === "paid" ? "bg-green-100" : "bg-red-100"}`}>
                        <IndianRupee className={`h-5 w-5 ${inv.status === "paid" ? "text-green-600" : "text-red-600"}`} />
                      </div>
                      <div>
                        <h3 className="font-semibold">
                          {inv.invoice_number || `Invoice #${inv.id.slice(0, 8)}`}
                        </h3>
                        <div className="flex items-center gap-3 text-sm text-muted-foreground mt-0.5">
                          <span>{formatDate(inv.invoice_date)}</span>
                          {inv.hospital_name && <span>{inv.hospital_name}</span>}
                        </div>
                      </div>
                    </div>
                    <div className="flex items-center gap-4">
                      <div className="text-right">
                        <p className="font-bold">{formatCurrency(inv.total)}</p>
                        {inv.amount_paid > 0 && inv.status !== "paid" && (
                          <p className="text-xs text-green-600">Paid: {formatCurrency(inv.amount_paid)}</p>
                        )}
                      </div>
                      <Badge variant={sc.variant}>{sc.label}</Badge>
                      <ChevronRight className="h-5 w-5 text-muted-foreground" />
                    </div>
                  </div>
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}
