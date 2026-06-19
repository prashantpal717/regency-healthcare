"use client";

/**
 * Inventory portal — Indents (Phase 3).
 *
 * Stock requisitions between stores: raise → approve → issue (FEFO transfer
 * source → requesting store). List with per-row lifecycle actions and a
 * create modal. Separation of duties (approver ≠ raiser) is enforced
 * server-side; a 403 there surfaces as an inline error.
 */

import { useMemo, useState } from "react";
import Link from "next/link";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Plus, Trash2, Loader2, Check, Send, X, Ban } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import {
  hospitalsApi,
  inventoryPortalApi,
  ApiError,
  type InventoryIndentRow,
} from "@/lib/api";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Badge } from "@/components/ui/badge";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";

const STATUS_VARIANT: Record<string, "default" | "secondary" | "success" | "warning" | "destructive"> = {
  pending: "warning", approved: "default", issued: "success", cancelled: "secondary", rejected: "destructive",
};

interface DraftLine { _key: string; item_id: string; quantity_requested: number; }
const mkLine = (): DraftLine => ({ _key: Math.random().toString(36).slice(2), item_id: "", quantity_requested: 1 });

function CreateIndentForm({ hospitalId, onDone }: { hospitalId: string; onDone: () => void }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const { data: stores } = useQuery({ queryKey: ["inventory", "stores", hospitalId], queryFn: () => inventoryPortalApi.listStores(hospitalId), enabled: !!hospitalId });
  const { data: items } = useQuery({ queryKey: ["inventory", "items", { all: true }], queryFn: () => inventoryPortalApi.listItems() });

  const [requesting, setRequesting] = useState("");
  const [source, setSource] = useState("");
  const [priority, setPriority] = useState("routine");
  const [lines, setLines] = useState<DraftLine[]>([mkLine()]);
  const [error, setError] = useState<string | null>(null);

  const mutation = useMutation({
    mutationFn: () => inventoryPortalApi.createIndent({
      hospital_id: hospitalId, requesting_store_id: requesting, source_store_id: source, priority,
      lines: lines.filter((l) => l.item_id && l.quantity_requested > 0).map(({ item_id, quantity_requested }) => ({ item_id, quantity_requested })),
    }),
    onSuccess: () => { queryClient.invalidateQueries({ queryKey: ["inventory", "indents"] }); onDone(); },
    onError: (e) => setError(e instanceof ApiError ? e.message : t.inventory.common.error),
  });

  const validLines = lines.filter((l) => l.item_id && l.quantity_requested > 0);
  const valid = requesting && source && requesting !== source && validLines.length > 0;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/30 p-4">
      <Card className="w-full max-w-2xl">
        <CardContent className="space-y-3 p-5">
          <h2 className="text-lg font-semibold">{t.inventory.indents.add}</h2>
          <div className="grid grid-cols-3 gap-3">
            <label className="text-sm">{t.inventory.indents.requesting}
              <select className="mt-1 h-9 w-full rounded-md border border-gray-300 bg-white px-2 text-sm" value={requesting} onChange={(e) => setRequesting(e.target.value)}>
                <option value="">{t.inventory.indents.selectStore}</option>
                {(stores ?? []).map((s) => <option key={s.id} value={s.id}>{s.name_en}</option>)}
              </select>
            </label>
            <label className="text-sm">{t.inventory.indents.source}
              <select className="mt-1 h-9 w-full rounded-md border border-gray-300 bg-white px-2 text-sm" value={source} onChange={(e) => setSource(e.target.value)}>
                <option value="">{t.inventory.indents.selectStore}</option>
                {(stores ?? []).map((s) => <option key={s.id} value={s.id}>{s.name_en}</option>)}
              </select>
            </label>
            <label className="text-sm">{t.inventory.indents.priority}
              <select className="mt-1 h-9 w-full rounded-md border border-gray-300 bg-white px-2 text-sm" value={priority} onChange={(e) => setPriority(e.target.value)}>
                <option value="routine">{t.inventory.indents.routine}</option>
                <option value="urgent">{t.inventory.indents.urgent}</option>
              </select>
            </label>
          </div>
          {requesting && source && requesting === source && <p className="text-xs text-red-600">{t.inventory.indents.sameStore}</p>}

          <div className="space-y-2">
            {lines.map((l) => (
              <div key={l._key} className="flex items-center gap-2">
                <select className="h-9 flex-1 rounded-md border border-gray-300 bg-white px-2 text-sm" value={l.item_id}
                  onChange={(e) => setLines((ls) => ls.map((x) => x._key === l._key ? { ...x, item_id: e.target.value } : x))}>
                  <option value="">{t.inventory.indents.pickItem}</option>
                  {(items ?? []).map((it) => <option key={it.id} value={it.id}>{it.name_en} ({it.item_code})</option>)}
                </select>
                <Input type="number" min={1} className="w-24" value={l.quantity_requested}
                  onChange={(e) => setLines((ls) => ls.map((x) => x._key === l._key ? { ...x, quantity_requested: Number(e.target.value) } : x))} />
                <button onClick={() => setLines((ls) => ls.filter((x) => x._key !== l._key))} className="text-gray-400 hover:text-red-600"><Trash2 className="h-4 w-4" /></button>
              </div>
            ))}
            <Button variant="outline" size="sm" onClick={() => setLines((ls) => [...ls, mkLine()])}><Plus className="mr-1.5 h-4 w-4" />{t.inventory.indents.addLine}</Button>
          </div>

          {error && <p className="text-sm text-red-600">{error}</p>}
          <div className="flex justify-end gap-2 pt-1">
            <Button variant="outline" onClick={onDone} disabled={mutation.isPending}>{t.inventory.common.cancel}</Button>
            <Button onClick={() => { setError(null); mutation.mutate(); }} disabled={!valid || mutation.isPending}>
              {mutation.isPending ? <><Loader2 className="mr-1.5 h-4 w-4 animate-spin" />{t.inventory.indents.creating}</> : t.inventory.indents.create}
            </Button>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}

function ActionButtons({ indent }: { indent: InventoryIndentRow }) {
  const { t } = useI18n();
  const queryClient = useQueryClient();
  const [err, setErr] = useState<string | null>(null);
  const invalidate = () => queryClient.invalidateQueries({ queryKey: ["inventory"] });
  const onErr = (e: unknown) => setErr(e instanceof ApiError ? e.message : t.inventory.common.error);

  const approve = useMutation({ mutationFn: () => inventoryPortalApi.approveIndent(indent.id), onSuccess: invalidate, onError: onErr });
  const issue = useMutation({ mutationFn: () => inventoryPortalApi.issueIndent(indent.id), onSuccess: invalidate, onError: onErr });
  const cancel = useMutation({ mutationFn: () => inventoryPortalApi.cancelIndent(indent.id), onSuccess: invalidate, onError: onErr });
  const reject = useMutation({ mutationFn: () => inventoryPortalApi.rejectIndent(indent.id), onSuccess: invalidate, onError: onErr });
  const busy = approve.isPending || issue.isPending || cancel.isPending || reject.isPending;

  return (
    <div className="flex items-center justify-end gap-1">
      {err && <span className="mr-1 text-xs text-red-600">{err}</span>}
      {indent.status === "pending" && (
        <>
          <Button size="sm" variant="outline" disabled={busy} onClick={() => approve.mutate()}><Check className="mr-1 h-3.5 w-3.5" />{t.inventory.indents.approve}</Button>
          <Button size="sm" variant="ghost" disabled={busy} onClick={() => reject.mutate()}><X className="mr-1 h-3.5 w-3.5" />{t.inventory.indents.reject}</Button>
        </>
      )}
      {indent.status === "approved" && (
        <>
          <Button size="sm" disabled={busy} onClick={() => issue.mutate()}><Send className="mr-1 h-3.5 w-3.5" />{t.inventory.indents.issue}</Button>
          <Button size="sm" variant="ghost" disabled={busy} onClick={() => cancel.mutate()}><Ban className="mr-1 h-3.5 w-3.5" />{t.inventory.indents.cancel}</Button>
        </>
      )}
    </div>
  );
}

function IndentsInner() {
  const { t } = useI18n();
  const { data: hospitals } = useQuery({ queryKey: ["hospitals", "list"], queryFn: () => hospitalsApi.list(), staleTime: 300_000 });
  const [hospitalId, setHospitalId] = useState("");
  const effective = hospitalId || hospitals?.[0]?.id || "";
  const [showCreate, setShowCreate] = useState(false);

  const { data: indents, isLoading } = useQuery({
    queryKey: ["inventory", "indents", effective],
    queryFn: () => inventoryPortalApi.listIndents({ hospital_id: effective }),
    enabled: !!effective,
  });

  const statusLabel = useMemo(() => (s: string) => (t.inventory.indents as Record<string, string>)[`status${s.charAt(0).toUpperCase()}${s.slice(1)}`] ?? s, [t]);

  return (
    <div className="mx-auto max-w-6xl space-y-4 p-4 sm:p-6">
      <Link href="/inventory" className="inline-flex items-center gap-1 text-sm text-gray-500 hover:text-gray-900"><ArrowLeft className="h-4 w-4" />{t.inventory.nav.dashboard}</Link>
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-2xl font-semibold text-gray-900">{t.inventory.indents.title}</h1>
          <p className="text-sm text-gray-500">{t.inventory.indents.subtitle}</p>
        </div>
        <div className="flex items-center gap-2">
          <select className="h-9 rounded-md border border-gray-300 bg-white px-3 text-sm" value={effective} onChange={(e) => setHospitalId(e.target.value)}>
            {(hospitals ?? []).map((h) => <option key={h.id} value={h.id}>{h.name}</option>)}
          </select>
          <Button onClick={() => setShowCreate(true)} disabled={!effective}><Plus className="mr-1.5 h-4 w-4" />{t.inventory.indents.add}</Button>
        </div>
      </div>

      <Card>
        <CardContent className="p-0">
          {isLoading ? (
            <div className="space-y-2 p-4">{Array.from({ length: 4 }).map((_, i) => <Skeleton key={i} className="h-10 w-full" />)}</div>
          ) : !indents || indents.length === 0 ? (
            <p className="p-8 text-center text-sm text-gray-400">{t.inventory.indents.none}</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="border-b bg-gray-50 text-left text-xs uppercase text-gray-500">
                  <tr>
                    <th className="px-4 py-2">{t.inventory.indents.number}</th>
                    <th className="px-4 py-2">{t.inventory.indents.requesting}</th>
                    <th className="px-4 py-2">{t.inventory.indents.source}</th>
                    <th className="px-4 py-2 text-right">{t.inventory.indents.lines}</th>
                    <th className="px-4 py-2">{t.inventory.indents.priority}</th>
                    <th className="px-4 py-2">{t.inventory.indents.status}</th>
                    <th className="px-4 py-2 text-right"></th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-50">
                  {indents.map((ind) => (
                    <tr key={ind.id} className="hover:bg-gray-50">
                      <td className="px-4 py-2 font-mono text-xs text-gray-700">{ind.indent_number}</td>
                      <td className="px-4 py-2 text-gray-700">{ind.requesting_store_name_en}</td>
                      <td className="px-4 py-2 text-gray-600">{ind.source_store_name_en}</td>
                      <td className="px-4 py-2 text-right tabular-nums">{ind.line_count}</td>
                      <td className="px-4 py-2">{ind.priority === "urgent" ? <Badge variant="warning" className="text-[11px]">{t.inventory.indents.urgent}</Badge> : <span className="text-xs text-gray-500">{t.inventory.indents.routine}</span>}</td>
                      <td className="px-4 py-2"><Badge variant={STATUS_VARIANT[ind.status] ?? "secondary"} className="text-[11px]">{statusLabel(ind.status)}</Badge></td>
                      <td className="px-4 py-2"><ActionButtons indent={ind} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      {showCreate && effective && <CreateIndentForm hospitalId={effective} onDone={() => setShowCreate(false)} />}
    </div>
  );
}

export default function IndentsPage() {
  return (
    <AdminGuard allow={["inventory_manager", "store_keeper", "procurement_officer", "admin"]} portal="inventory">
      <IndentsInner />
    </AdminGuard>
  );
}
