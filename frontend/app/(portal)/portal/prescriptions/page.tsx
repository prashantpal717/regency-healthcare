"use client";

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import {
  patientPrescriptionsApi,
  type PrescriptionListItem,
  type PrescriptionDetail,
  type PrescriptionItemDetail,
  type FulfillmentSummary,
  type RefillRequestSummary,
} from "@/lib/api";
import { useAppStore } from "@/lib/store";
import { useRequireAuth } from "@/lib/hooks/useRequireAuth";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Pill,
  ChevronRight,
  ArrowLeft,
  Calendar,
  User,
  Building2,
  RefreshCw,
  Package,
  Clock,
  CheckCircle2,
  XCircle,
  AlertCircle,
  Loader2,
  Printer,
  Search,
  X,
} from "lucide-react";
import { useState } from "react";

import { useToast } from "@/lib/hooks/useToast";
import { useI18n } from "@/lib/hooks/useI18n";
import { PortalEmptyState } from "@/components/patient/PortalEmptyState";
import { PortalPageHero } from "@/components/patient/PortalPageHero";
import { cn } from "@/lib/utils";

function formatDate(d: string) {
  return new Date(d).toLocaleDateString("en-IN", {
    day: "numeric",
    month: "short",
    year: "numeric",
  });
}

function prescriptionStatusConfig(status: string) {
  switch (status) {
    case "active":
      return { variant: "default" as const, label: "Active", color: "text-green-600" };
    case "expired":
      return { variant: "secondary" as const, label: "Expired", color: "text-gray-500" };
    case "cancelled":
      return { variant: "destructive" as const, label: "Cancelled", color: "text-red-600" };
    default:
      return { variant: "outline" as const, label: "Draft", color: "text-amber-600" };
  }
}

function fulfillmentStatusConfig(status: string | null) {
  switch (status) {
    case "pending":
      return { label: "Pending Pickup", color: "bg-amber-100 text-amber-700", icon: Clock };
    case "dispensing":
      return { label: "Being Prepared", color: "bg-blue-100 text-blue-700", icon: Package };
    case "ready":
      return { label: "Ready to Collect", color: "bg-green-100 text-green-700", icon: CheckCircle2 };
    case "collected":
      return { label: "Collected", color: "bg-gray-100 text-gray-700", icon: CheckCircle2 };
    default:
      return null;
  }
}

function refillStatusConfig(status: string) {
  switch (status) {
    case "approved":
      return { label: "Approved", variant: "default" as const, icon: CheckCircle2 };
    case "rejected":
      return { label: "Rejected", variant: "destructive" as const, icon: XCircle };
    default:
      return { label: "Pending", variant: "secondary" as const, icon: Clock };
  }
}

export default function PrescriptionsPage() {
  useRequireAuth();
  // Prefer the dependent context when a caregiver has switched profiles —
  // otherwise this endpoint (which embeds patient_id in the URL rather
  // than reading the JWT) would still hit the caregiver's own records.
  // Falls back to the signed-in user's patientId in self-mode.
  const selfPatientId = useAppStore((s) => s.patientId);
  const acting        = useAppStore((s) => s.activeDependentId);
  const patientId     = acting ?? selfPatientId;
  const queryClient = useQueryClient();
  const [selectedPrescription, setSelectedPrescription] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState<string>("all");
  const [search, setSearch] = useState("");

  const { data: prescriptions, isLoading } = useQuery({
    queryKey: ["prescriptions", patientId],
    queryFn: () => patientPrescriptionsApi.list(patientId!),
    enabled: !!patientId,
    // Poll so new prescriptions written by the doctor appear within 60 s.
    refetchInterval: 60_000,
    refetchOnWindowFocus: true,
  });

  const { data: detail, isLoading: detailLoading } = useQuery({
    queryKey: ["prescription-detail", selectedPrescription],
    queryFn: () => patientPrescriptionsApi.detail(selectedPrescription!),
    enabled: !!selectedPrescription,
  });

  const { toast } = useToast();
  const { t } = useI18n();
  const refillMutation = useMutation({
    mutationFn: (prescriptionId: string) =>
      patientPrescriptionsApi.requestRefill(prescriptionId, patientId!),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["prescription-detail"] });
      queryClient.invalidateQueries({ queryKey: ["prescriptions"] });
      toast({
        title: t.portal.toasts.refillRequested,
        description: t.portal.toasts.refillRequestedDesc,
      });
    },
    onError: () => {
      toast({
        title: t.portal.toasts.refillFailed,
        description: t.portal.toasts.tryAgain,
        variant: "destructive",
      });
    },
  });

  if (selectedPrescription && detail) {
    const sc = prescriptionStatusConfig(detail.status);
    const fc = fulfillmentStatusConfig(detail.fulfillment_status);
    return (
      <div className="space-y-6">
        <div className="flex items-center justify-between gap-2 print:hidden">
          <Button variant="ghost" onClick={() => setSelectedPrescription(null)} className="gap-2">
            <ArrowLeft className="h-4 w-4" /> Back to Prescriptions
          </Button>
          {/* `window.print()` triggers the browser's native print dialog;
              the `print:hidden` utilities on chrome elements + the existing
              global @media print rules make the printout letterhead-clean. */}
          <Button variant="outline" size="sm" onClick={() => window.print()}>
            <Printer className="h-4 w-4 mr-1.5" aria-hidden />
            Print
          </Button>
        </div>

        <Card>
          <CardHeader>
            <div className="flex items-center justify-between">
              <div>
                <CardTitle className="text-xl">Prescription</CardTitle>
                <p className="text-sm text-muted-foreground mt-1">
                  <Calendar className="inline h-3.5 w-3.5 mr-1" />
                  {formatDate(detail.prescribed_at)}
                  {detail.doctor_name && (
                    <span className="ml-3">
                      <User className="inline h-3.5 w-3.5 mr-1" />
                      Dr. {detail.doctor_name}
                    </span>
                  )}
                  {detail.hospital_name && (
                    <span className="ml-3">
                      <Building2 className="inline h-3.5 w-3.5 mr-1" />
                      {detail.hospital_name}
                    </span>
                  )}
                </p>
              </div>
              <div className="flex items-center gap-2">
                <Badge variant={sc.variant}>{sc.label}</Badge>
                {fc && (
                  <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium ${fc.color}`}>
                    <fc.icon className="h-3 w-3" />
                    {fc.label}
                  </span>
                )}
              </div>
            </div>
          </CardHeader>
          <CardContent className="space-y-6">
            {detail.notes && (
              <Card className="bg-muted/50">
                <CardContent className="pt-4">
                  <p className="text-sm font-medium mb-1">Diagnosis / Notes</p>
                  <p className="text-sm text-muted-foreground">{detail.notes}</p>
                </CardContent>
              </Card>
            )}

            <div className="border rounded-lg overflow-hidden">
              <table className="w-full text-sm">
                <thead className="bg-muted">
                  <tr>
                    <th className="px-4 py-3 text-left font-medium">Medication</th>
                    <th className="px-4 py-3 text-left font-medium">Dosage</th>
                    <th className="px-4 py-3 text-left font-medium">Frequency</th>
                    <th className="px-4 py-3 text-center font-medium">Duration</th>
                    <th className="px-4 py-3 text-left font-medium">Instructions</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {detail.items.map((item: PrescriptionItemDetail) => (
                    <tr key={item.id}>
                      <td className="px-4 py-3">
                        <div className="font-medium">{item.drug_name}</div>
                        {item.generic_name && (
                          <div className="text-xs text-muted-foreground">{item.generic_name}</div>
                        )}
                      </td>
                      <td className="px-4 py-3">{item.dosage}</td>
                      <td className="px-4 py-3">{item.frequency}</td>
                      <td className="px-4 py-3 text-center">
                        {item.duration_days ? `${item.duration_days} days` : "—"}
                      </td>
                      <td className="px-4 py-3 text-muted-foreground">
                        <div className="flex flex-wrap gap-1">
                          {item.with_food && (
                            <Badge variant="outline" className="text-xs">With food</Badge>
                          )}
                          {item.route && (
                            <Badge variant="outline" className="text-xs capitalize">{item.route}</Badge>
                          )}
                        </div>
                        {item.instructions_en && (
                          <p className="text-xs mt-1">{item.instructions_en}</p>
                        )}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            <div className="flex items-center justify-between">
              <div className="text-sm text-muted-foreground">
                {detail.valid_until && (
                  <span>Valid until: {formatDate(detail.valid_until)}</span>
                )}
                <span className="ml-4">Refills remaining: {detail.refills_remaining}</span>
              </div>
              {detail.status === "active" && detail.refills_remaining > 0 && (
                <Button
                  size="sm"
                  className="gap-2"
                  onClick={() => refillMutation.mutate(detail.id)}
                  disabled={refillMutation.isPending}
                >
                  {refillMutation.isPending ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <RefreshCw className="h-4 w-4" />
                  )}
                  Request Refill
                </Button>
              )}
            </div>

            {detail.fulfillments.length > 0 && (
              <div>
                <h3 className="font-semibold mb-3">Pharmacy Status</h3>
                <div className="space-y-2">
                  {detail.fulfillments.map((f: FulfillmentSummary) => {
                    const fsc = fulfillmentStatusConfig(f.status);
                    return (
                      <div key={f.id} className="flex items-center justify-between p-3 bg-muted/50 rounded-lg">
                        <div className="flex items-center gap-3">
                          <Package className="h-4 w-4 text-muted-foreground" />
                          <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium ${fsc?.color ?? ""}`}>
                            {fsc && <fsc.icon className="h-3 w-3" />}
                            {fsc?.label ?? f.status}
                          </span>
                        </div>
                        <div className="text-sm text-muted-foreground">
                          {f.dispensed_at && <span>Dispensed: {formatDate(f.dispensed_at)}</span>}
                          {f.collected_at && <span className="ml-3">Collected: {formatDate(f.collected_at)}</span>}
                        </div>
                      </div>
                    );
                  })}
                </div>
              </div>
            )}

            {detail.refill_requests.length > 0 && (
              <div>
                <h3 className="font-semibold mb-3">Refill History</h3>
                <div className="space-y-2">
                  {detail.refill_requests.map((r: RefillRequestSummary) => {
                    const rsc = refillStatusConfig(r.status);
                    return (
                      <div key={r.id} className="flex items-center justify-between p-3 bg-muted/50 rounded-lg">
                        <div className="flex items-center gap-3">
                          <RefreshCw className="h-4 w-4 text-muted-foreground" />
                          <div>
                            <Badge variant={rsc.variant} className="gap-1">
                              <rsc.icon className="h-3 w-3" />
                              {rsc.label}
                            </Badge>
                            <span className="text-sm text-muted-foreground ml-2">
                              {formatDate(r.requested_at)}
                            </span>
                          </div>
                        </div>
                        {r.rejection_reason && (
                          <p className="text-sm text-red-600">{r.rejection_reason}</p>
                        )}
                      </div>
                    );
                  })}
                </div>
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    );
  }

  // Status tab + free-text search across doctor name and notes.
  const q = search.trim().toLowerCase();
  const filtered = (prescriptions ?? [])
    .filter((rx) => statusFilter === "all" || rx.status === statusFilter)
    .filter((rx) => {
      if (!q) return true;
      return (
        (rx.doctor_name ?? "").toLowerCase().includes(q) ||
        (rx.notes ?? "").toLowerCase().includes(q) ||
        (rx.hospital_name ?? "").toLowerCase().includes(q)
      );
    });

  const statusTabs = [
    { key: "all", label: "All" },
    { key: "active", label: "Active" },
    { key: "expired", label: "Expired" },
  ];

  return (
    <div className="space-y-6">
      <PortalPageHero
        title="Prescriptions"
        subtitle="View your prescriptions, medications, and request refills"
        live
      />

      <div className="flex flex-wrap items-center gap-3">
        <div className="flex gap-1 p-1 rounded-lg bg-muted w-fit">
          {statusTabs.map(({ key, label }) => (
            <button
              key={key}
              onClick={() => setStatusFilter(key)}
              className={`px-4 py-1.5 rounded-md text-sm font-medium transition-colors ${
                statusFilter === key
                  ? "bg-background shadow-sm text-foreground"
                  : "text-muted-foreground hover:text-foreground"
              }`}
            >
              {label}
            </button>
          ))}
        </div>

        {/* Free-text filter — matches against doctor name, hospital, notes. */}
        <div className="relative flex-1 min-w-[14rem] max-w-md">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground" aria-hidden />
          <Input
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search by doctor or notes…"
            className="pl-9 h-9"
            aria-label="Search prescriptions"
          />
          {search && (
            <button
              type="button"
              onClick={() => setSearch("")}
              className="absolute right-3 top-1/2 -translate-y-1/2 text-muted-foreground hover:text-foreground"
              aria-label="Clear search"
            >
              <X className="h-3.5 w-3.5" aria-hidden />
            </button>
          )}
        </div>
      </div>

      {isLoading ? (
        <div className="space-y-3">
          {[1, 2, 3].map((i) => <Skeleton key={i} className="h-24 rounded-lg" />)}
        </div>
      ) : filtered.length === 0 ? (
        <PortalEmptyState
          icon={Pill}
          title={t.portal.empty.prescriptionsTitle}
          description={t.portal.empty.prescriptionsDesc}
          action={{ label: t.portal.bookAppointment, href: "/portal/appointments/new", icon: Calendar }}
        />
      ) : (
        <div className="space-y-3">
          {filtered.map((rx: PrescriptionListItem, idx: number) => {
            const sc = prescriptionStatusConfig(rx.status);
            const fc = fulfillmentStatusConfig(rx.fulfillment_status);
            return (
              <Card
                key={rx.id}
                className={cn(
                  "cursor-pointer transition-all duration-300",
                  "hover:-translate-y-0.5 hover:shadow-lg hover:shadow-blue-500/5 hover:border-blue-500/30",
                  "animate-in fade-in slide-in-from-bottom-3 duration-500",
                )}
                style={{ animationDelay: `${50 * idx}ms` }}
                onClick={() => setSelectedPrescription(rx.id)}
              >
                <CardContent className="py-4">
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-3">
                      <div className={`rounded-full p-2.5 ${rx.status === "active" ? "bg-green-100" : "bg-gray-100"}`}>
                        <Pill className={`h-5 w-5 ${rx.status === "active" ? "text-green-600" : "text-gray-500"}`} />
                      </div>
                      <div>
                        <h3 className="font-semibold">
                          {rx.item_count} medication{rx.item_count !== 1 ? "s" : ""}
                          {rx.doctor_name && <span className="font-normal text-muted-foreground"> — Dr. {rx.doctor_name}</span>}
                        </h3>
                        <div className="flex items-center gap-3 text-sm text-muted-foreground mt-0.5">
                          <span>{formatDate(rx.prescribed_at)}</span>
                          {rx.hospital_name && <span>{rx.hospital_name}</span>}
                          {rx.refills_remaining > 0 && (
                            <span className="flex items-center gap-1">
                              <RefreshCw className="h-3 w-3" />
                              {rx.refills_remaining} refill{rx.refills_remaining !== 1 ? "s" : ""} left
                            </span>
                          )}
                        </div>
                      </div>
                    </div>
                    <div className="flex items-center gap-3">
                      {fc && (
                        <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium ${fc.color}`}>
                          <fc.icon className="h-3 w-3" />
                          {fc.label}
                        </span>
                      )}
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
