"use client";

/**
 * Inventory portal — Controlled-substance Register (Phase 5).
 *
 * Read-only compliance view (Schedule H1/X & NDPS oversight): each controlled
 * item with current on-hand and a movement ledger (inbound receipts /
 * outbound returns). Rows expand to show the movements.
 */

import { useState } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Lock, ChevronDown, ChevronRight } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { hospitalsApi, inventoryPortalApi, type InventoryControlledItem } from "@/lib/api";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";

function ItemRow({ item }: { item: InventoryControlledItem }) {
  const { t } = useI18n();
  const [open, setOpen] = useState(false);
  return (
    <>
      <tr className="cursor-pointer hover:bg-gray-50" onClick={() => setOpen((v) => !v)}>
        <td className="px-4 py-2">
          <span className="inline-flex items-center gap-1.5 font-medium text-gray-900">
            {open ? <ChevronDown className="h-4 w-4 text-gray-400" /> : <ChevronRight className="h-4 w-4 text-gray-400" />}
            {item.item_name_en}
          </span>
          <span className="ml-6 block font-mono text-xs text-gray-500">{item.item_code}</span>
        </td>
        <td className="px-4 py-2 text-right tabular-nums">{item.on_hand}</td>
        <td className="px-4 py-2 text-right tabular-nums">{item.batch_count}</td>
        <td className="px-4 py-2 text-right tabular-nums text-gray-500">{item.movements.length}</td>
      </tr>
      {open && (
        <tr>
          <td colSpan={4} className="bg-gray-50 px-4 py-3">
            <h4 className="mb-1 text-xs font-semibold uppercase text-gray-500">{t.inventory.controlled.movements}</h4>
            {item.movements.length === 0 ? (
              <p className="text-xs text-gray-400">{t.inventory.controlled.noMovements}</p>
            ) : (
              <table className="w-full text-sm">
                <thead className="text-left text-xs uppercase text-gray-400">
                  <tr>
                    <th className="py-1 pr-4">{t.inventory.controlled.when}</th>
                    <th className="py-1 pr-4">{t.inventory.controlled.document}</th>
                    <th className="py-1 pr-4">{t.inventory.controlled.store}</th>
                    <th className="py-1 pr-4">{t.inventory.controlled.batch}</th>
                    <th className="py-1 text-right">{t.inventory.controlled.qty}</th>
                  </tr>
                </thead>
                <tbody>
                  {item.movements.map((m, i) => (
                    <tr key={i}>
                      <td className="py-1 pr-4 text-gray-600">{new Date(m.when).toLocaleDateString()}</td>
                      <td className="py-1 pr-4">
                        <Badge variant={m.kind === "receipt" ? "success" : "secondary"} className="mr-1.5 text-[10px]">
                          {m.kind === "receipt" ? t.inventory.controlled.kindReceipt : t.inventory.controlled.kindReturn}
                        </Badge>
                        <span className="font-mono text-xs text-gray-700">{m.document}</span>
                      </td>
                      <td className="py-1 pr-4 text-gray-600">{m.store_name_en}</td>
                      <td className="py-1 pr-4 font-mono text-xs text-gray-500">{m.batch_number}</td>
                      <td className="py-1 text-right tabular-nums">
                        <span className={m.quantity < 0 ? "text-red-600" : "text-emerald-600"}>{m.quantity > 0 ? `+${m.quantity}` : m.quantity}</span>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </td>
        </tr>
      )}
    </>
  );
}

function ControlledInner() {
  const { t } = useI18n();
  const { data: hospitals } = useQuery({ queryKey: ["hospitals", "list"], queryFn: () => hospitalsApi.list(), staleTime: 300_000 });
  const [hospitalId, setHospitalId] = useState<string | undefined>(undefined);
  const { data: items, isLoading } = useQuery({
    queryKey: ["inventory", "controlled-register", hospitalId],
    queryFn: () => inventoryPortalApi.controlledRegister(hospitalId),
  });

  return (
    <div className="mx-auto max-w-5xl space-y-4 p-4 sm:p-6">
      <Link href="/inventory" className="inline-flex items-center gap-1 text-sm text-gray-500 hover:text-gray-900"><ArrowLeft className="h-4 w-4" />{t.inventory.nav.dashboard}</Link>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="flex items-center gap-2 text-2xl font-semibold text-gray-900"><Lock className="h-6 w-6 text-amber-500" />{t.inventory.controlled.title}</h1>
          <p className="text-sm text-gray-500">{t.inventory.controlled.subtitle}</p>
        </div>
        <select className="h-9 rounded-md border border-gray-300 bg-white px-3 text-sm" value={hospitalId ?? ""} onChange={(e) => setHospitalId(e.target.value || undefined)}>
          <option value="">{t.inventory.allHospitals}</option>
          {(hospitals ?? []).map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}
        </select>
      </div>

      <Card>
        <CardContent className="p-0">
          {isLoading ? (
            <div className="space-y-2 p-4">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-10 w-full" />)}</div>
          ) : !items || items.length === 0 ? (
            <p className="p-8 text-center text-sm text-gray-400">{t.inventory.controlled.none}</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="border-b bg-gray-50 text-left text-xs uppercase text-gray-500">
                  <tr>
                    <th className="px-4 py-2">{t.inventory.controlled.item}</th>
                    <th className="px-4 py-2 text-right">{t.inventory.controlled.onHand}</th>
                    <th className="px-4 py-2 text-right">{t.inventory.controlled.batches}</th>
                    <th className="px-4 py-2 text-right">{t.inventory.controlled.movements}</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-50">
                  {items.map((item) => <ItemRow key={item.item_id} item={item} />)}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}

export default function ControlledPage() {
  return (
    <AdminGuard allow={["inventory_manager", "store_keeper", "procurement_officer", "admin"]} portal="inventory">
      <ControlledInner />
    </AdminGuard>
  );
}
