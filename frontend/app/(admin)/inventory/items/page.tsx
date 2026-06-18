"use client";

/**
 * Inventory portal — Item Master (Phase 1).
 *
 * Searchable, faceted list of every non-drug SKU with its live stock
 * roll-up, plus a create-item form. Pre-fills the search box from the
 * ?search= query param so the dashboard's at-risk rows deep-link here.
 *
 * RBAC via <AdminGuard>; create is gated server-side to inventory roles.
 */

import { useMemo, useState } from "react";
import { useSearchParams } from "next/navigation";
import Link from "next/link";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Plus, Search, Loader2, Snowflake, Lock } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import {
  inventoryPortalApi,
  ApiError,
  type InventoryCategory,
  type InventoryItemRow,
  type InventoryItemCreateInput,
} from "@/lib/api";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { formatINR } from "@/lib/utils/format";

const CATEGORIES: InventoryCategory[] = [
  "consumable", "surgical", "equipment", "reagent", "linen",
  "ppe", "instrument", "implant", "stationery", "other",
];

function StockBadge({ status }: { status: InventoryItemRow["stock_status"] }) {
  const { t } = useI18n();
  const map = {
    ok: { label: t.inventory.stock.ok, variant: "success" as const },
    low: { label: t.inventory.stock.low, variant: "warning" as const },
    out: { label: t.inventory.stock.out, variant: "destructive" as const },
  };
  const { label, variant } = map[status];
  return <Badge variant={variant} className="text-[11px]">{label}</Badge>;
}

function CreateItemForm({ onDone }: { onDone: () => void }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [form, setForm] = useState<InventoryItemCreateInput>({
    item_code: "",
    name_en: "",
    name_hi: "",
    category: "consumable",
    uom: "piece",
    pack_size: 1,
    gst_rate: 12,
    reorder_point: 0,
    is_cold_chain: false,
    is_controlled: false,
  });
  const [error, setError] = useState<string | null>(null);

  const mutation = useMutation({
    mutationFn: () => inventoryPortalApi.createItem(form),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["inventory", "items"] });
      queryClient.invalidateQueries({ queryKey: ["inventory", "summary"] });
      onDone();
    },
    onError: (e) => {
      setError(e instanceof ApiError && e.status === 400 ? t.inventory.form.duplicate : t.inventory.common.error);
    },
  });

  const set = <K extends keyof InventoryItemCreateInput>(k: K, v: InventoryItemCreateInput[K]) =>
    setForm((f) => ({ ...f, [k]: v }));

  const valid = form.item_code.trim().length >= 2 && form.name_en.trim().length >= 2;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4">
      <Card className="w-full max-w-lg">
        <CardContent className="space-y-3 p-5">
          <h2 className="text-lg font-semibold">{t.inventory.items.add}</h2>
          <div className="grid grid-cols-2 gap-3">
            <label className="text-sm">
              {t.inventory.form.itemCode}
              <Input value={form.item_code} onChange={(e) => set("item_code", e.target.value)} />
            </label>
            <label className="text-sm">
              {t.inventory.form.category}
              <select
                className="mt-1 h-9 w-full rounded-md border border-gray-300 bg-white px-2 text-sm"
                value={form.category}
                onChange={(e) => set("category", e.target.value as InventoryCategory)}
              >
                {CATEGORIES.map((c) => (
                  <option key={c} value={c}>{t.inventory.category[c]}</option>
                ))}
              </select>
            </label>
            <label className="text-sm">
              {t.inventory.form.nameEn}
              <Input value={form.name_en} onChange={(e) => set("name_en", e.target.value)} />
            </label>
            <label className="text-sm">
              {t.inventory.form.nameHi}
              <Input value={form.name_hi ?? ""} onChange={(e) => set("name_hi", e.target.value)} />
            </label>
            <label className="text-sm">
              {t.inventory.form.packSize}
              <Input type="number" min={1} value={form.pack_size} onChange={(e) => set("pack_size", Number(e.target.value))} />
            </label>
            <label className="text-sm">
              {t.inventory.form.reorderPoint}
              <Input type="number" min={0} value={form.reorder_point} onChange={(e) => set("reorder_point", Number(e.target.value))} />
            </label>
            <label className="text-sm">
              {t.inventory.form.gstRate}
              <Input type="number" min={0} max={28} value={form.gst_rate} onChange={(e) => set("gst_rate", Number(e.target.value))} />
            </label>
          </div>
          <div className="flex gap-4 pt-1">
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={form.is_cold_chain} onChange={(e) => set("is_cold_chain", e.target.checked)} />
              {t.inventory.form.coldChain}
            </label>
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={form.is_controlled} onChange={(e) => set("is_controlled", e.target.checked)} />
              {t.inventory.form.controlled}
            </label>
          </div>
          {error && <p className="text-sm text-red-600">{error}</p>}
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="outline" onClick={onDone} disabled={mutation.isPending}>
              {t.inventory.common.cancel}
            </Button>
            <Button onClick={() => { setError(null); mutation.mutate(); }} disabled={!valid || mutation.isPending}>
              {mutation.isPending ? (
                <><Loader2 className="mr-1.5 h-4 w-4 animate-spin" />{t.inventory.form.creating}</>
              ) : (
                t.inventory.form.create
              )}
            </Button>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}

function ItemMasterInner() {
  const { t } = useI18n();
  const params = useSearchParams();
  const [search, setSearch] = useState(params.get("search") ?? "");
  const [category, setCategory] = useState<string>("");
  const [stockStatus, setStockStatus] = useState<string>("");
  const [showCreate, setShowCreate] = useState(false);

  const queryParams = useMemo(
    () => ({
      search: search.trim() || undefined,
      category: category || undefined,
      stock_status: stockStatus || undefined,
    }),
    [search, category, stockStatus],
  );

  const { data: items, isLoading } = useQuery({
    queryKey: ["inventory", "items", queryParams],
    queryFn: () => inventoryPortalApi.listItems(queryParams),
  });

  return (
    <div className="mx-auto max-w-7xl space-y-4 p-4 sm:p-6">
      <div className="flex items-center gap-2 text-sm text-gray-500">
        <Link href="/inventory" className="inline-flex items-center gap-1 hover:text-gray-900">
          <ArrowLeft className="h-4 w-4" />
          {t.inventory.nav.dashboard}
        </Link>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold text-gray-900">{t.inventory.items.title}</h1>
        <Button onClick={() => setShowCreate(true)}>
          <Plus className="mr-1.5 h-4 w-4" />
          {t.inventory.items.add}
        </Button>
      </div>

      {/* Faceted filters */}
      <div className="flex flex-wrap items-center gap-2">
        <div className="relative flex-1 min-w-[220px]">
          <Search className="absolute left-2.5 top-2.5 h-4 w-4 text-gray-400" />
          <Input
            className="pl-8"
            placeholder={t.inventory.items.search}
            value={search}
            onChange={(e) => setSearch(e.target.value)}
          />
        </div>
        <select
          className="h-9 rounded-md border border-gray-300 bg-white px-3 text-sm"
          value={category}
          onChange={(e) => setCategory(e.target.value)}
        >
          <option value="">{t.inventory.items.allCategories}</option>
          {CATEGORIES.map((c) => (
            <option key={c} value={c}>{t.inventory.category[c]}</option>
          ))}
        </select>
        <select
          className="h-9 rounded-md border border-gray-300 bg-white px-3 text-sm"
          value={stockStatus}
          onChange={(e) => setStockStatus(e.target.value)}
        >
          <option value="">{t.inventory.items.allStock}</option>
          <option value="ok">{t.inventory.stock.ok}</option>
          <option value="low">{t.inventory.stock.low}</option>
          <option value="out">{t.inventory.stock.out}</option>
        </select>
      </div>

      {/* Table */}
      <Card>
        <CardContent className="p-0">
          {isLoading ? (
            <div className="space-y-2 p-4">
              {Array.from({ length: 6 }).map((_, i) => <Skeleton key={i} className="h-10 w-full" />)}
            </div>
          ) : !items || items.length === 0 ? (
            <p className="p-8 text-center text-sm text-gray-400">{t.inventory.items.none}</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="border-b bg-gray-50 text-left text-xs uppercase text-gray-500">
                  <tr>
                    <th className="px-4 py-2">{t.inventory.items.code}</th>
                    <th className="px-4 py-2">{t.inventory.items.name}</th>
                    <th className="px-4 py-2">{t.inventory.items.category}</th>
                    <th className="px-4 py-2 text-right">{t.inventory.items.onHand}</th>
                    <th className="px-4 py-2 text-right">{t.inventory.items.reorderPoint}</th>
                    <th className="px-4 py-2 text-right">{t.inventory.items.value}</th>
                    <th className="px-4 py-2">{t.inventory.items.stockStatus}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-50">
                  {items.map((item) => (
                    <tr key={item.id} className="hover:bg-gray-50">
                      <td className="px-4 py-2 font-mono text-xs text-gray-600">{item.item_code}</td>
                      <td className="px-4 py-2">
                        <div className="flex items-center gap-1.5 font-medium text-gray-900">
                          {item.name_en}
                          {item.is_cold_chain && <Snowflake className="h-3.5 w-3.5 text-sky-500" />}
                          {item.is_controlled && <Lock className="h-3.5 w-3.5 text-amber-500" />}
                        </div>
                      </td>
                      <td className="px-4 py-2 text-gray-600">{t.inventory.category[item.category]}</td>
                      <td className="px-4 py-2 text-right tabular-nums">{item.total_on_hand} {item.uom}</td>
                      <td className="px-4 py-2 text-right tabular-nums text-gray-500">{item.reorder_point}</td>
                      <td className="px-4 py-2 text-right tabular-nums">{formatINR(item.stock_value_paise)}</td>
                      <td className="px-4 py-2"><StockBadge status={item.stock_status} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      {showCreate && <CreateItemForm onDone={() => setShowCreate(false)} />}
    </div>
  );
}

export default function ItemMasterPage() {
  return (
    <AdminGuard allow={["inventory_manager", "store_keeper", "procurement_officer", "admin"]} portal="inventory">
      <ItemMasterInner />
    </AdminGuard>
  );
}
