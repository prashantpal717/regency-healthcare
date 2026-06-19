"use client";

/**
 * Inventory portal — Vendors (Phase 2).
 *
 * Supplier master: searchable list + a create form. Vendors populate the
 * receiving (GRN) dropdown and, in later phases, purchase orders.
 */

import { useMemo, useState } from "react";
import Link from "next/link";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Plus, Search, Loader2 } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import {
  inventoryPortalApi,
  ApiError,
  type InventoryVendorCreateInput,
} from "@/lib/api";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";

function CreateVendorForm({ onDone }: { onDone: () => void }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [form, setForm] = useState<InventoryVendorCreateInput>({ code: "", name_en: "" });
  const [error, setError] = useState<string | null>(null);

  const mutation = useMutation({
    mutationFn: () => inventoryPortalApi.createVendor(form),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["inventory", "vendors"] });
      onDone();
    },
    onError: (e) =>
      setError(e instanceof ApiError && e.status === 400 ? t.inventory.vendors.duplicate : t.inventory.common.error),
  });

  const set = <K extends keyof InventoryVendorCreateInput>(k: K, v: InventoryVendorCreateInput[K]) =>
    setForm((f) => ({ ...f, [k]: v }));
  const valid = form.code.trim().length >= 1 && form.name_en.trim().length >= 2;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4">
      <Card className="w-full max-w-lg">
        <CardContent className="space-y-3 p-5">
          <h2 className="text-lg font-semibold">{t.inventory.vendors.add}</h2>
          <div className="grid grid-cols-2 gap-3">
            <label className="text-sm">{t.inventory.vendors.code}
              <Input value={form.code} onChange={(e) => set("code", e.target.value)} />
            </label>
            <label className="text-sm">{t.inventory.vendors.name}
              <Input value={form.name_en} onChange={(e) => set("name_en", e.target.value)} />
            </label>
            <label className="text-sm">{t.inventory.vendors.gstin}
              <Input value={form.gstin ?? ""} onChange={(e) => set("gstin", e.target.value)} />
            </label>
            <label className="text-sm">{t.inventory.vendors.license}
              <Input value={form.drug_license_no ?? ""} onChange={(e) => set("drug_license_no", e.target.value)} />
            </label>
            <label className="text-sm">{t.inventory.vendors.contact}
              <Input value={form.contact_person ?? ""} onChange={(e) => set("contact_person", e.target.value)} />
            </label>
            <label className="text-sm">{t.inventory.vendors.phone}
              <Input value={form.phone ?? ""} onChange={(e) => set("phone", e.target.value)} />
            </label>
            <label className="text-sm">{t.inventory.vendors.leadTime}
              <Input type="number" min={0} value={form.lead_time_days ?? ""} onChange={(e) => set("lead_time_days", e.target.value ? Number(e.target.value) : undefined)} />
            </label>
            <label className="text-sm">{t.inventory.vendors.gln}
              <Input value={form.gln ?? ""} onChange={(e) => set("gln", e.target.value)} />
            </label>
          </div>
          {error && <p className="text-sm text-red-600">{error}</p>}
          <div className="flex justify-end gap-2 pt-2">
            <Button variant="outline" onClick={onDone} disabled={mutation.isPending}>{t.inventory.common.cancel}</Button>
            <Button onClick={() => { setError(null); mutation.mutate(); }} disabled={!valid || mutation.isPending}>
              {mutation.isPending ? <><Loader2 className="mr-1.5 h-4 w-4 animate-spin" />{t.inventory.vendors.creating}</> : t.inventory.vendors.create}
            </Button>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}

function VendorsInner() {
  const { t } = useI18n();
  const [search, setSearch] = useState("");
  const [showCreate, setShowCreate] = useState(false);
  const params = useMemo(() => ({ search: search.trim() || undefined }), [search]);

  const { data: vendors, isLoading } = useQuery({
    queryKey: ["inventory", "vendors", params],
    queryFn: () => inventoryPortalApi.listVendors(params),
  });

  return (
    <div className="mx-auto max-w-6xl space-y-4 p-4 sm:p-6">
      <Link href="/inventory" className="inline-flex items-center gap-1 text-sm text-gray-500 hover:text-gray-900">
        <ArrowLeft className="h-4 w-4" />{t.inventory.nav.dashboard}
      </Link>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <h1 className="text-2xl font-semibold text-gray-900">{t.inventory.vendors.title}</h1>
        <Button onClick={() => setShowCreate(true)}><Plus className="mr-1.5 h-4 w-4" />{t.inventory.vendors.add}</Button>
      </div>

      <div className="relative max-w-sm">
        <Search className="absolute left-2.5 top-2.5 h-4 w-4 text-gray-400" />
        <Input className="pl-8" placeholder={t.inventory.vendors.search} value={search} onChange={(e) => setSearch(e.target.value)} />
      </div>

      <Card>
        <CardContent className="p-0">
          {isLoading ? (
            <div className="space-y-2 p-4">{Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-10 w-full" />)}</div>
          ) : !vendors || vendors.length === 0 ? (
            <p className="p-8 text-center text-sm text-gray-400">{t.inventory.vendors.none}</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="border-b bg-gray-50 text-left text-xs uppercase text-gray-500">
                  <tr>
                    <th className="px-4 py-2">{t.inventory.vendors.code}</th>
                    <th className="px-4 py-2">{t.inventory.vendors.name}</th>
                    <th className="px-4 py-2">{t.inventory.vendors.gstin}</th>
                    <th className="px-4 py-2">{t.inventory.vendors.contact}</th>
                    <th className="px-4 py-2 text-right">{t.inventory.vendors.leadTime}</th>
                    <th className="px-4 py-2">{t.inventory.vendors.status}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-50">
                  {vendors.map((v) => (
                    <tr key={v.id} className="hover:bg-gray-50">
                      <td className="px-4 py-2 font-mono text-xs text-gray-600">{v.code}</td>
                      <td className="px-4 py-2 font-medium text-gray-900">{v.name_en}</td>
                      <td className="px-4 py-2 text-gray-600">{v.gstin ?? "—"}</td>
                      <td className="px-4 py-2 text-gray-600">{v.contact_person ?? "—"}{v.phone ? ` · ${v.phone}` : ""}</td>
                      <td className="px-4 py-2 text-right tabular-nums text-gray-500">{v.lead_time_days ?? "—"}</td>
                      <td className="px-4 py-2">
                        <Badge variant={v.is_active ? "success" : "secondary"} className="text-[11px]">
                          {v.is_active ? t.inventory.vendors.active : t.inventory.vendors.inactive}
                        </Badge>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      {showCreate && <CreateVendorForm onDone={() => setShowCreate(false)} />}
    </div>
  );
}

export default function VendorsPage() {
  return (
    <AdminGuard allow={["inventory_manager", "store_keeper", "procurement_officer", "admin"]} portal="inventory">
      <VendorsInner />
    </AdminGuard>
  );
}
