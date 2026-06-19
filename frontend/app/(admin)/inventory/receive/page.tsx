"use client";

/**
 * Inventory portal — Goods Receipt / GRN (Phase 2).
 *
 * Receive a delivery into a store: pick hospital + store (+ optional vendor),
 * add lines either by scanning a GS1 barcode (auto-fills item / batch /
 * expiry) or manually, then submit. Submitting creates the GRN and tops up
 * stock — the dashboard reflects it immediately. Recent receipts list below.
 */

import { useMemo, useState } from "react";
import Link from "next/link";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, ScanLine, Plus, Trash2, Loader2, PackageCheck } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import {
  hospitalsApi,
  inventoryPortalApi,
  ApiError,
  type InventoryGrnLineInput,
} from "@/lib/api";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { formatINR } from "@/lib/utils/format";

interface DraftLine extends InventoryGrnLineInput {
  _key: string;
  item_label?: string;
}

function newLine(over: Partial<DraftLine> = {}): DraftLine {
  return { _key: `${Date.now()}-${Math.random().toString(36).slice(2, 7)}`, item_id: "", batch_number: "", quantity: 1, ...over };
}

function ReceiveInner() {
  const { t } = useI18n();
  const queryClient = useQueryClient();

  const { data: hospitals } = useQuery({ queryKey: ["hospitals", "list"], queryFn: () => hospitalsApi.list(), staleTime: 300_000 });
  const [hospitalId, setHospitalId] = useState<string>("");
  const effectiveHospital = hospitalId || hospitals?.[0]?.id || "";

  const { data: stores } = useQuery({
    queryKey: ["inventory", "stores", effectiveHospital],
    queryFn: () => inventoryPortalApi.listStores(effectiveHospital),
    enabled: !!effectiveHospital,
  });
  const { data: vendors } = useQuery({
    queryKey: ["inventory", "vendors", { active: true }],
    queryFn: () => inventoryPortalApi.listVendors({ active_only: true }),
  });
  const { data: items } = useQuery({
    queryKey: ["inventory", "items", { all: true }],
    queryFn: () => inventoryPortalApi.listItems(),
  });
  const { data: history } = useQuery({
    queryKey: ["inventory", "goods-receipts", effectiveHospital],
    queryFn: () => inventoryPortalApi.listGoodsReceipts({ hospital_id: effectiveHospital }),
    enabled: !!effectiveHospital,
  });

  const [storeId, setStoreId] = useState<string>("");
  const [vendorId, setVendorId] = useState<string>("");
  const [invoiceNumber, setInvoiceNumber] = useState<string>("");
  const [scan, setScan] = useState<string>("");
  const [scanMsg, setScanMsg] = useState<string | null>(null);
  const [lines, setLines] = useState<DraftLine[]>([newLine()]);
  const [error, setError] = useState<string | null>(null);

  const itemsById = useMemo(() => new Map((items ?? []).map((i) => [i.id, i])), [items]);

  const total = lines.reduce((sum, l) => sum + (l.quantity || 0) * (l.cost_price_paise || 0), 0);

  const updateLine = (key: string, patch: Partial<DraftLine>) =>
    setLines((ls) => ls.map((l) => (l._key === key ? { ...l, ...patch } : l)));
  const removeLine = (key: string) => setLines((ls) => ls.filter((l) => l._key !== key));

  const scanMutation = useMutation({
    mutationFn: () => inventoryPortalApi.parseGs1(scan.trim()),
    onSuccess: (res) => {
      setLines((ls) => [
        ...ls.filter((l) => l.item_id || l.batch_number),
        newLine({
          item_id: res.item_id ?? "",
          item_label: res.item_name_en ?? undefined,
          batch_number: res.batch_number ?? "",
          expiry_date: res.expiry_date ?? undefined,
          mfg_date: res.mfg_date ?? undefined,
        }),
      ]);
      setScan("");
      setScanMsg(res.item_name_en ? t.inventory.receiving.scanned.replace("{item}", res.item_name_en) : t.inventory.receiving.notMatched);
    },
    onError: () => setScanMsg(t.inventory.common.error),
  });

  const submit = useMutation({
    mutationFn: () => {
      const payload = {
        hospital_id: effectiveHospital,
        store_id: storeId,
        vendor_id: vendorId || undefined,
        invoice_number: invoiceNumber || undefined,
        lines: lines
          .filter((l) => l.item_id && l.batch_number && l.quantity > 0)
          .map(({ _key, item_label, ...rest }) => rest),
      };
      return inventoryPortalApi.createGoodsReceipt(payload);
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["inventory"] });
      setLines([newLine()]);
      setInvoiceNumber("");
      setScanMsg(null);
      setError(null);
    },
    onError: (e) =>
      setError(e instanceof ApiError ? e.message : t.inventory.common.error),
  });

  const validLines = lines.filter((l) => l.item_id && l.batch_number && l.quantity > 0);
  const canSubmit = !!storeId && validLines.length > 0 && !submit.isPending;

  return (
    <div className="mx-auto max-w-6xl space-y-5 p-4 sm:p-6">
      <Link href="/inventory" className="inline-flex items-center gap-1 text-sm text-gray-500 hover:text-gray-900">
        <ArrowLeft className="h-4 w-4" />{t.inventory.nav.dashboard}
      </Link>
      <div>
        <h1 className="text-2xl font-semibold text-gray-900">{t.inventory.receiving.title}</h1>
        <p className="text-sm text-gray-500">{t.inventory.receiving.subtitle}</p>
      </div>

      <Card>
        <CardContent className="space-y-4 p-5">
          {/* Header selectors */}
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-4">
            <label className="text-sm">{t.inventory.allHospitals}
              <select className="mt-1 h-9 w-full rounded-md border border-gray-300 bg-white px-2 text-sm"
                value={effectiveHospital} onChange={(e) => { setHospitalId(e.target.value); setStoreId(""); }}>
                {(hospitals ?? []).map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}
              </select>
            </label>
            <label className="text-sm">{t.inventory.receiving.store}
              <select className="mt-1 h-9 w-full rounded-md border border-gray-300 bg-white px-2 text-sm"
                value={storeId} onChange={(e) => setStoreId(e.target.value)}>
                <option value="">{t.inventory.receiving.selectStore}</option>
                {(stores ?? []).map((s) => <option key={s.id} value={s.id}>{s.name_en}</option>)}
              </select>
            </label>
            <label className="text-sm">{t.inventory.receiving.vendor}
              <select className="mt-1 h-9 w-full rounded-md border border-gray-300 bg-white px-2 text-sm"
                value={vendorId} onChange={(e) => setVendorId(e.target.value)}>
                <option value="">{t.inventory.receiving.selectVendor}</option>
                {(vendors ?? []).map((v) => <option key={v.id} value={v.id}>{v.name_en}</option>)}
              </select>
            </label>
            <label className="text-sm">{t.inventory.receiving.invoiceNumber}
              <Input value={invoiceNumber} onChange={(e) => setInvoiceNumber(e.target.value)} />
            </label>
          </div>

          {/* Scan-to-fill */}
          <div className="rounded-md bg-sky-50 p-3">
            <div className="flex items-center gap-2">
              <ScanLine className="h-4 w-4 text-sky-600" />
              <Input className="bg-white" placeholder={t.inventory.receiving.scan} value={scan}
                onChange={(e) => setScan(e.target.value)}
                onKeyDown={(e) => { if (e.key === "Enter" && scan.trim()) scanMutation.mutate(); }} />
              <Button variant="outline" onClick={() => scanMutation.mutate()} disabled={!scan.trim() || scanMutation.isPending}>
                {scanMutation.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : t.inventory.receiving.scan.split(" ")[0]}
              </Button>
            </div>
            <p className="mt-1 pl-6 text-xs text-sky-700">{scanMsg ?? t.inventory.receiving.scanHint}</p>
          </div>

          {/* Lines editor */}
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="text-left text-xs uppercase text-gray-500">
                <tr>
                  <th className="px-2 py-1">{t.inventory.receiving.item}</th>
                  <th className="px-2 py-1">{t.inventory.receiving.batch}</th>
                  <th className="px-2 py-1 w-20">{t.inventory.receiving.qty}</th>
                  <th className="px-2 py-1 w-40">{t.inventory.receiving.expiry}</th>
                  <th className="px-2 py-1 w-28">{t.inventory.receiving.cost}</th>
                  <th className="px-2 py-1 w-8"></th>
                </tr>
              </thead>
              <tbody>
                {lines.map((l) => {
                  const item = l.item_id ? itemsById.get(l.item_id) : undefined;
                  const needsExpiry = item?.track_expiry && !l.expiry_date;
                  return (
                    <tr key={l._key}>
                      <td className="px-2 py-1">
                        <select className="h-9 w-full rounded-md border border-gray-300 bg-white px-2 text-sm"
                          value={l.item_id} onChange={(e) => updateLine(l._key, { item_id: e.target.value })}>
                          <option value="">{t.inventory.receiving.pickItem}</option>
                          {(items ?? []).map((it) => <option key={it.id} value={it.id}>{it.name_en} ({it.item_code})</option>)}
                        </select>
                      </td>
                      <td className="px-2 py-1"><Input value={l.batch_number} onChange={(e) => updateLine(l._key, { batch_number: e.target.value })} /></td>
                      <td className="px-2 py-1"><Input type="number" min={1} value={l.quantity} onChange={(e) => updateLine(l._key, { quantity: Number(e.target.value) })} /></td>
                      <td className="px-2 py-1">
                        <Input type="date" value={l.expiry_date ?? ""} onChange={(e) => updateLine(l._key, { expiry_date: e.target.value || undefined })}
                          className={needsExpiry ? "border-red-400" : ""} />
                      </td>
                      <td className="px-2 py-1">
                        <Input type="number" min={0} step="0.01"
                          value={l.cost_price_paise != null ? l.cost_price_paise / 100 : ""}
                          onChange={(e) => updateLine(l._key, { cost_price_paise: e.target.value ? Math.round(Number(e.target.value) * 100) : undefined })} />
                      </td>
                      <td className="px-2 py-1 text-center">
                        <button onClick={() => removeLine(l._key)} className="text-gray-400 hover:text-red-600" aria-label={t.inventory.receiving.remove}>
                          <Trash2 className="h-4 w-4" />
                        </button>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>

          <div className="flex items-center justify-between">
            <Button variant="outline" size="sm" onClick={() => setLines((ls) => [...ls, newLine()])}>
              <Plus className="mr-1.5 h-4 w-4" />{t.inventory.receiving.addLine}
            </Button>
            <div className="text-sm text-gray-600">
              {t.inventory.receiving.total}: <span className="font-semibold text-gray-900">{formatINR(total)}</span>
            </div>
          </div>

          {error && <p className="text-sm text-red-600">{error}</p>}
          {validLines.length === 0 && <p className="text-xs text-gray-400">{t.inventory.receiving.noLines}</p>}

          <div className="flex justify-end">
            <Button onClick={() => submit.mutate()} disabled={!canSubmit}>
              {submit.isPending ? <><Loader2 className="mr-1.5 h-4 w-4 animate-spin" />{t.inventory.receiving.submitting}</>
                : <><PackageCheck className="mr-1.5 h-4 w-4" />{t.inventory.receiving.submit}</>}
            </Button>
          </div>
        </CardContent>
      </Card>

      {/* Receiving history */}
      <div>
        <h2 className="mb-2 text-sm font-semibold text-gray-900">{t.inventory.receiving.history}</h2>
        <Card>
          <CardContent className="p-0">
            {!history ? (
              <div className="space-y-2 p-4">{Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-9 w-full" />)}</div>
            ) : history.length === 0 ? (
              <p className="p-6 text-center text-sm text-gray-400">{t.inventory.receiving.none}</p>
            ) : (
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="border-b bg-gray-50 text-left text-xs uppercase text-gray-500">
                    <tr>
                      <th className="px-4 py-2">{t.inventory.receiving.grnNumber}</th>
                      <th className="px-4 py-2">{t.inventory.receiving.store}</th>
                      <th className="px-4 py-2">{t.inventory.receiving.vendor}</th>
                      <th className="px-4 py-2 text-right">{t.inventory.receiving.lines}</th>
                      <th className="px-4 py-2 text-right">{t.inventory.receiving.total}</th>
                      <th className="px-4 py-2">{t.inventory.receiving.receivedAt}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-gray-50">
                    {history.map((g) => (
                      <tr key={g.id} className="hover:bg-gray-50">
                        <td className="px-4 py-2 font-mono text-xs text-gray-700">{g.grn_number}</td>
                        <td className="px-4 py-2 text-gray-600">{g.store_name_en}</td>
                        <td className="px-4 py-2 text-gray-600">{g.vendor_name_en ?? "—"}</td>
                        <td className="px-4 py-2 text-right tabular-nums">{g.line_count}</td>
                        <td className="px-4 py-2 text-right tabular-nums">{formatINR(g.total_value_paise)}</td>
                        <td className="px-4 py-2 text-gray-500">{new Date(g.received_at).toLocaleDateString()}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  );
}

export default function ReceivePage() {
  return (
    <AdminGuard allow={["inventory_manager", "store_keeper", "procurement_officer", "admin"]} portal="inventory">
      <ReceiveInner />
    </AdminGuard>
  );
}
