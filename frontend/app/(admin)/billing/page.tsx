"use client";

/**
 * Billing Configuration — /billing  (Epic E2)
 *
 * Admin/finance-gated catalogue management: the tariff master, rate plans,
 * and payers that are the single source of truth for prices across the
 * Billing & Payments programme. Money is integer paise end-to-end (E1);
 * the forms accept rupees and convert at the edge.
 */

import { useEffect, useMemo, useState } from "react";
import { useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { Plus, Pencil, Receipt, Users, Layers, Loader2 } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { useAppStore } from "@/lib/store";
import { useToast } from "@/lib/hooks/useToast";
import {
  billingConfigApi,
  ApiError,
  type Tariff,
  type TariffInput,
  type TariffCategory,
  type Payer,
  type PayerInput,
  type PayerType,
  type RatePlan,
} from "@/lib/api";
import { formatINR } from "@/lib/utils/format";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { BillingNav } from "@/components/billing/BillingNav";
import { BillingHero } from "@/components/billing/kit";
import { Settings2 } from "lucide-react";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import {
  Dialog, DialogContent, DialogFooter, DialogHeader, DialogTitle,
} from "@/components/ui/dialog";

const CATEGORIES: TariffCategory[] = [
  "consultation", "procedure", "lab", "investigation", "radiology",
  "bed", "ot", "nursing", "consumable", "package", "pharmacy", "service", "other",
];
const PAYER_TYPES: PayerType[] = ["self_pay", "tpa", "insurer", "corporate", "government"];

type Tab = "tariffs" | "ratePlans" | "payers";

function rupeesToPaise(rupees: string | number): number {
  return Math.round(Number(rupees) * 100);
}
function paiseToRupees(paise: number): string {
  return (paise / 100).toFixed(2);
}
function apiError(err: unknown, fallback: string): string {
  const e = err as ApiError;
  try {
    const body = JSON.parse(e?.message ?? "");
    if (body?.detail) return String(body.detail);
  } catch { /* not JSON */ }
  return fallback;
}

export default function BillingConfigPage() {
  // All billing-portal roles are allowed *into* the route (so a valid billing
  // user is never bounced to the login screen — which previously caused a
  // login ⇄ /billing redirect blink for billing_exec / cashier). Config
  // itself stays admin/finance-only: non-config roles are forwarded to the
  // billing dashboard, the landing every billing role can use.
  return (
    <AdminGuard allow={["admin", "finance", "billing_exec", "cashier"]} portal="billing">
      <BillingConfigGate />
    </AdminGuard>
  );
}

function BillingConfigGate() {
  const router = useRouter();
  const role = useAppStore((s) => s.role);
  const canConfigure = role === "admin" || role === "finance";

  useEffect(() => {
    if (!canConfigure) router.replace("/billing/dashboard");
  }, [canConfigure, router]);

  if (!canConfigure) return null;
  return <BillingConfigInner />;
}

function BillingConfigInner() {
  const { t } = useI18n();
  const bc = t.billingConfig;
  const [tab, setTab] = useState<Tab>("tariffs");

  const TABS: { key: Tab; label: string; icon: typeof Receipt }[] = [
    { key: "tariffs", label: bc.tabs.tariffs, icon: Receipt },
    { key: "ratePlans", label: bc.tabs.ratePlans, icon: Layers },
    { key: "payers", label: bc.tabs.payers, icon: Users },
  ];

  return (
    <div className="max-w-5xl mx-auto px-4 py-6 space-y-5">
      <BillingHero icon={Settings2} title={bc.title} subtitle={bc.subtitle} />
      <BillingNav />

      <div className="inline-flex rounded-xl border border-border bg-card p-1 shadow-sm">
        {TABS.map(({ key, label, icon: Icon }) => (
          <button
            key={key}
            type="button"
            onClick={() => setTab(key)}
            className={
              "px-3.5 py-1.5 rounded-lg text-sm font-medium transition-all inline-flex items-center gap-1.5 " +
              (tab === key
                ? "bg-emerald-500/15 text-emerald-700 dark:text-emerald-300"
                : "text-muted-foreground hover:text-foreground")
            }
            aria-pressed={tab === key}
          >
            <Icon className="h-4 w-4" aria-hidden /> {label}
          </button>
        ))}
      </div>

      {tab === "tariffs" && <TariffsTab />}
      {tab === "ratePlans" && <RatePlansTab />}
      {tab === "payers" && <PayersTab />}
    </div>
  );
}

/* ───────────────────────── Tariffs ───────────────────────── */

function TariffsTab() {
  const { t } = useI18n();
  const bc = t.billingConfig;
  const { toast } = useToast();
  const qc = useQueryClient();
  const [search, setSearch] = useState("");
  const [category, setCategory] = useState<string>("all");
  const [editing, setEditing] = useState<Tariff | null>(null);
  const [creating, setCreating] = useState(false);

  const { data, isLoading } = useQuery({
    queryKey: ["billing-config", "tariffs"],
    queryFn: () => billingConfigApi.listTariffs(),
  });

  const toggleActive = useMutation({
    mutationFn: (tariff: Tariff) =>
      billingConfigApi.updateTariff(tariff.id, { is_active: !tariff.is_active }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["billing-config", "tariffs"] });
      toast({ title: bc.tariff.updated });
    },
    onError: (e) => toast({ title: apiError(e, bc.error), variant: "destructive" }),
  });

  const rows = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (data ?? []).filter(
      (r) =>
        (category === "all" || r.category === category) &&
        (!q || r.name_en.toLowerCase().includes(q) || r.code.toLowerCase().includes(q)),
    );
  }, [data, search, category]);

  return (
    <div className="space-y-4">
      <div className="flex flex-col sm:flex-row gap-3">
        <Input
          className="flex-1"
          placeholder={bc.search}
          value={search}
          onChange={(e) => setSearch(e.target.value)}
        />
        <Select value={category} onValueChange={setCategory}>
          <SelectTrigger className="sm:w-48"><SelectValue /></SelectTrigger>
          <SelectContent>
            <SelectItem value="all">{bc.allCategories}</SelectItem>
            {CATEGORIES.map((c) => (
              <SelectItem key={c} value={c} className="capitalize">{c}</SelectItem>
            ))}
          </SelectContent>
        </Select>
        <Button onClick={() => setCreating(true)}>
          <Plus className="h-4 w-4 mr-1.5" aria-hidden />{bc.tariff.add}
        </Button>
      </div>

      {isLoading ? (
        <div className="space-y-2">{Array.from({ length: 5 }).map((_, i) => <Skeleton key={i} className="h-12 rounded-lg" />)}</div>
      ) : rows.length === 0 ? (
        <Card><CardContent className="p-8 text-center text-sm text-muted-foreground">{bc.tariff.empty}</CardContent></Card>
      ) : (
        <Card>
          <CardContent className="p-0 overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-muted text-muted-foreground">
                <tr>
                  <th className="text-left font-medium px-4 py-2.5">{bc.tariff.columns.code}</th>
                  <th className="text-left font-medium px-4 py-2.5">{bc.tariff.columns.name}</th>
                  <th className="text-left font-medium px-4 py-2.5">{bc.tariff.columns.category}</th>
                  <th className="text-right font-medium px-4 py-2.5">{bc.tariff.columns.price}</th>
                  <th className="text-right font-medium px-4 py-2.5">{bc.tariff.columns.gst}</th>
                  <th className="text-center font-medium px-4 py-2.5">{bc.tariff.columns.status}</th>
                  <th className="px-4 py-2.5" />
                </tr>
              </thead>
              <tbody className="divide-y">
                {rows.map((r) => (
                  <tr key={r.id} className={r.is_active ? "" : "opacity-50"}>
                    <td className="px-4 py-2.5 font-mono text-xs">{r.code}</td>
                    <td className="px-4 py-2.5 font-medium">{r.name_en}</td>
                    <td className="px-4 py-2.5 capitalize text-muted-foreground">{r.category}</td>
                    <td className="px-4 py-2.5 text-right tabular-nums">{formatINR(r.base_price_paise)}</td>
                    <td className="px-4 py-2.5 text-right tabular-nums text-muted-foreground">
                      {r.is_taxable ? `${r.gst_rate}%` : "—"}
                    </td>
                    <td className="px-4 py-2.5 text-center">
                      <Badge variant={r.is_active ? "success" : "outline"}>
                        {r.is_active ? bc.active : bc.inactive}
                      </Badge>
                    </td>
                    <td className="px-4 py-2.5 text-right whitespace-nowrap">
                      <Button size="sm" variant="ghost" onClick={() => setEditing(r)}>
                        <Pencil className="h-3.5 w-3.5" aria-hidden />
                      </Button>
                      <Button
                        size="sm"
                        variant="ghost"
                        disabled={toggleActive.isPending}
                        onClick={() => toggleActive.mutate(r)}
                      >
                        {r.is_active ? bc.deactivate : bc.activate}
                      </Button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CardContent>
        </Card>
      )}

      {(creating || editing) && (
        <TariffDialog
          tariff={editing}
          onClose={() => { setCreating(false); setEditing(null); }}
        />
      )}
    </div>
  );
}

function TariffDialog({ tariff, onClose }: { tariff: Tariff | null; onClose: () => void }) {
  const { t } = useI18n();
  const bc = t.billingConfig;
  const { toast } = useToast();
  const qc = useQueryClient();
  const isEdit = !!tariff;

  const [form, setForm] = useState({
    code: tariff?.code ?? "",
    name_en: tariff?.name_en ?? "",
    name_hi: tariff?.name_hi ?? "",
    category: (tariff?.category ?? "consultation") as TariffCategory,
    base_price_rupees: tariff ? paiseToRupees(tariff.base_price_paise) : "0",
    hsn_sac: tariff?.hsn_sac ?? "",
    gst_rate: String(tariff?.gst_rate ?? 0),
    is_taxable: tariff?.is_taxable ?? false,
  });

  const save = useMutation({
    mutationFn: () => {
      const payload: TariffInput = {
        code: form.code.trim(),
        name_en: form.name_en.trim(),
        name_hi: form.name_hi.trim() || null,
        category: form.category,
        base_price_paise: rupeesToPaise(form.base_price_rupees),
        hsn_sac: form.hsn_sac.trim() || null,
        gst_rate: Number(form.gst_rate) || 0,
        is_taxable: form.is_taxable,
      };
      return isEdit
        ? billingConfigApi.updateTariff(tariff!.id, payload)
        : billingConfigApi.createTariff(payload);
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["billing-config", "tariffs"] });
      toast({ title: isEdit ? bc.tariff.updated : bc.tariff.created });
      onClose();
    },
    onError: (e) => toast({ title: apiError(e, bc.error), variant: "destructive" }),
  });

  const valid = form.code.trim().length >= 2 && form.name_en.trim().length >= 2;

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>{isEdit ? bc.tariff.editTitle : bc.tariff.addTitle}</DialogTitle>
        </DialogHeader>
        <div className="space-y-3">
          <Field label={bc.tariff.code}>
            <Input
              value={form.code}
              disabled={isEdit}
              onChange={(e) => setForm({ ...form, code: e.target.value })}
            />
          </Field>
          <Field label={bc.tariff.nameEn}>
            <Input value={form.name_en} onChange={(e) => setForm({ ...form, name_en: e.target.value })} />
          </Field>
          <Field label={bc.tariff.nameHi}>
            <Input value={form.name_hi} onChange={(e) => setForm({ ...form, name_hi: e.target.value })} />
          </Field>
          <Field label={bc.tariff.category}>
            <Select value={form.category} onValueChange={(v) => setForm({ ...form, category: v as TariffCategory })}>
              <SelectTrigger><SelectValue /></SelectTrigger>
              <SelectContent>
                {CATEGORIES.map((c) => <SelectItem key={c} value={c} className="capitalize">{c}</SelectItem>)}
              </SelectContent>
            </Select>
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label={bc.tariff.basePrice}>
              <Input
                type="number" min={0} step="0.01"
                value={form.base_price_rupees}
                onChange={(e) => setForm({ ...form, base_price_rupees: e.target.value })}
              />
            </Field>
            <Field label={bc.tariff.gstRate}>
              <Input
                type="number" min={0} max={100} step="0.01"
                value={form.gst_rate}
                onChange={(e) => setForm({ ...form, gst_rate: e.target.value })}
              />
            </Field>
          </div>
          <div className="grid grid-cols-2 gap-3 items-end">
            <Field label={bc.tariff.hsnSac}>
              <Input value={form.hsn_sac} onChange={(e) => setForm({ ...form, hsn_sac: e.target.value })} />
            </Field>
            <label className="flex items-center gap-2 text-sm pb-2">
              <input
                type="checkbox"
                checked={form.is_taxable}
                onChange={(e) => setForm({ ...form, is_taxable: e.target.checked })}
              />
              {bc.tariff.taxable}
            </label>
          </div>
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>{bc.cancel}</Button>
          <Button disabled={!valid || save.isPending} onClick={() => save.mutate()}>
            {save.isPending && <Loader2 className="h-4 w-4 mr-1.5 animate-spin" aria-hidden />}
            {isEdit ? bc.save : bc.create}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/* ───────────────────────── Payers ───────────────────────── */

function PayersTab() {
  const { t } = useI18n();
  const bc = t.billingConfig;
  const [creating, setCreating] = useState(false);
  const { data, isLoading } = useQuery({
    queryKey: ["billing-config", "payers"],
    queryFn: () => billingConfigApi.listPayers(),
  });

  return (
    <div className="space-y-4">
      <div className="flex justify-end">
        <Button onClick={() => setCreating(true)}>
          <Plus className="h-4 w-4 mr-1.5" aria-hidden />{bc.payer.add}
        </Button>
      </div>
      {isLoading ? (
        <div className="space-y-2">{Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-12 rounded-lg" />)}</div>
      ) : (data?.length ?? 0) === 0 ? (
        <Card><CardContent className="p-8 text-center text-sm text-muted-foreground">{bc.payer.empty}</CardContent></Card>
      ) : (
        <Card>
          <CardContent className="p-0 overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-muted text-muted-foreground">
                <tr>
                  <th className="text-left font-medium px-4 py-2.5">{bc.payer.columns.code}</th>
                  <th className="text-left font-medium px-4 py-2.5">{bc.payer.columns.name}</th>
                  <th className="text-left font-medium px-4 py-2.5">{bc.payer.columns.type}</th>
                  <th className="text-right font-medium px-4 py-2.5">{bc.payer.columns.credit}</th>
                  <th className="text-center font-medium px-4 py-2.5">{bc.payer.columns.status}</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {(data ?? []).map((p) => (
                  <tr key={p.id} className={p.is_active ? "" : "opacity-50"}>
                    <td className="px-4 py-2.5 font-mono text-xs">{p.code}</td>
                    <td className="px-4 py-2.5 font-medium">{p.name}</td>
                    <td className="px-4 py-2.5">
                      <Badge variant="secondary">{bc.payer.types[p.type]}</Badge>
                    </td>
                    <td className="px-4 py-2.5 text-right tabular-nums text-muted-foreground">
                      {p.credit_terms_days != null ? `${p.credit_terms_days}d` : "—"}
                    </td>
                    <td className="px-4 py-2.5 text-center">
                      <Badge variant={p.is_active ? "success" : "outline"}>
                        {p.is_active ? bc.active : bc.inactive}
                      </Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CardContent>
        </Card>
      )}
      {creating && <PayerDialog onClose={() => setCreating(false)} />}
    </div>
  );
}

function PayerDialog({ onClose }: { onClose: () => void }) {
  const { t } = useI18n();
  const bc = t.billingConfig;
  const { toast } = useToast();
  const qc = useQueryClient();

  const { data: plans } = useQuery({
    queryKey: ["billing-config", "rate-plans"],
    queryFn: () => billingConfigApi.listRatePlans(),
  });

  const [form, setForm] = useState({
    code: "", name: "", type: "tpa" as PayerType, rate_plan_id: "none",
    credit_terms_days: "", contact_person: "", contact_phone: "", contact_email: "",
  });

  const save = useMutation({
    mutationFn: () => {
      const payload: PayerInput = {
        code: form.code.trim(),
        name: form.name.trim(),
        type: form.type,
        rate_plan_id: form.rate_plan_id === "none" ? null : form.rate_plan_id,
        credit_terms_days: form.credit_terms_days ? Number(form.credit_terms_days) : null,
        contact_person: form.contact_person.trim() || null,
        contact_phone: form.contact_phone.trim() || null,
        contact_email: form.contact_email.trim() || null,
      };
      return billingConfigApi.createPayer(payload);
    },
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["billing-config", "payers"] });
      toast({ title: bc.payer.created });
      onClose();
    },
    onError: (e) => toast({ title: apiError(e, bc.error), variant: "destructive" }),
  });

  const valid = form.code.trim().length >= 2 && form.name.trim().length >= 2;

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader><DialogTitle>{bc.payer.addTitle}</DialogTitle></DialogHeader>
        <div className="space-y-3">
          <div className="grid grid-cols-2 gap-3">
            <Field label={bc.payer.code}>
              <Input value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} />
            </Field>
            <Field label={bc.payer.type}>
              <Select value={form.type} onValueChange={(v) => setForm({ ...form, type: v as PayerType })}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>
                  {PAYER_TYPES.map((ty) => <SelectItem key={ty} value={ty}>{bc.payer.types[ty]}</SelectItem>)}
                </SelectContent>
              </Select>
            </Field>
          </div>
          <Field label={bc.payer.name}>
            <Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label={bc.payer.ratePlan}>
              <Select value={form.rate_plan_id} onValueChange={(v) => setForm({ ...form, rate_plan_id: v })}>
                <SelectTrigger><SelectValue /></SelectTrigger>
                <SelectContent>
                  <SelectItem value="none">{bc.payer.none}</SelectItem>
                  {(plans ?? []).map((p: RatePlan) => <SelectItem key={p.id} value={p.id}>{p.name}</SelectItem>)}
                </SelectContent>
              </Select>
            </Field>
            <Field label={bc.payer.creditTerms}>
              <Input
                type="number" min={0}
                value={form.credit_terms_days}
                onChange={(e) => setForm({ ...form, credit_terms_days: e.target.value })}
              />
            </Field>
          </div>
          <Field label={bc.payer.contactPerson}>
            <Input value={form.contact_person} onChange={(e) => setForm({ ...form, contact_person: e.target.value })} />
          </Field>
          <div className="grid grid-cols-2 gap-3">
            <Field label={bc.payer.contactPhone}>
              <Input value={form.contact_phone} onChange={(e) => setForm({ ...form, contact_phone: e.target.value })} />
            </Field>
            <Field label={bc.payer.contactEmail}>
              <Input value={form.contact_email} onChange={(e) => setForm({ ...form, contact_email: e.target.value })} />
            </Field>
          </div>
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>{bc.cancel}</Button>
          <Button disabled={!valid || save.isPending} onClick={() => save.mutate()}>
            {save.isPending && <Loader2 className="h-4 w-4 mr-1.5 animate-spin" aria-hidden />}
            {bc.create}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/* ───────────────────────── Rate plans ───────────────────────── */

function RatePlansTab() {
  const { t } = useI18n();
  const bc = t.billingConfig;
  const [creating, setCreating] = useState(false);
  const { data, isLoading } = useQuery({
    queryKey: ["billing-config", "rate-plans"],
    queryFn: () => billingConfigApi.listRatePlans(),
  });

  return (
    <div className="space-y-4">
      <div className="flex items-center justify-between gap-3">
        <p className="text-xs text-muted-foreground">{bc.ratePlan.ratesNote}</p>
        <Button onClick={() => setCreating(true)} className="shrink-0">
          <Plus className="h-4 w-4 mr-1.5" aria-hidden />{bc.ratePlan.add}
        </Button>
      </div>
      {isLoading ? (
        <div className="space-y-2">{Array.from({ length: 3 }).map((_, i) => <Skeleton key={i} className="h-12 rounded-lg" />)}</div>
      ) : (data?.length ?? 0) === 0 ? (
        <Card><CardContent className="p-8 text-center text-sm text-muted-foreground">{bc.ratePlan.empty}</CardContent></Card>
      ) : (
        <Card>
          <CardContent className="p-0 overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-muted text-muted-foreground">
                <tr>
                  <th className="text-left font-medium px-4 py-2.5">{bc.ratePlan.columns.code}</th>
                  <th className="text-left font-medium px-4 py-2.5">{bc.ratePlan.columns.name}</th>
                  <th className="text-center font-medium px-4 py-2.5">{bc.ratePlan.columns.default}</th>
                  <th className="text-center font-medium px-4 py-2.5">{bc.ratePlan.columns.status}</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {(data ?? []).map((p) => (
                  <tr key={p.id} className={p.is_active ? "" : "opacity-50"}>
                    <td className="px-4 py-2.5 font-mono text-xs">{p.code}</td>
                    <td className="px-4 py-2.5 font-medium">{p.name}</td>
                    <td className="px-4 py-2.5 text-center">
                      {p.is_default && <Badge>{bc.ratePlan.default}</Badge>}
                    </td>
                    <td className="px-4 py-2.5 text-center">
                      <Badge variant={p.is_active ? "success" : "outline"}>
                        {p.is_active ? bc.active : bc.inactive}
                      </Badge>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </CardContent>
        </Card>
      )}
      {creating && <RatePlanDialog onClose={() => setCreating(false)} />}
    </div>
  );
}

function RatePlanDialog({ onClose }: { onClose: () => void }) {
  const { t } = useI18n();
  const bc = t.billingConfig;
  const { toast } = useToast();
  const qc = useQueryClient();
  const [form, setForm] = useState({ code: "", name: "", description: "", is_default: false });

  const save = useMutation({
    mutationFn: () =>
      billingConfigApi.createRatePlan({
        code: form.code.trim(),
        name: form.name.trim(),
        description: form.description.trim() || null,
        is_default: form.is_default,
      }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["billing-config", "rate-plans"] });
      toast({ title: bc.ratePlan.created });
      onClose();
    },
    onError: (e) => toast({ title: apiError(e, bc.error), variant: "destructive" }),
  });

  const valid = form.code.trim().length >= 2 && form.name.trim().length >= 2;

  return (
    <Dialog open onOpenChange={(o) => !o && onClose()}>
      <DialogContent>
        <DialogHeader><DialogTitle>{bc.ratePlan.addTitle}</DialogTitle></DialogHeader>
        <div className="space-y-3">
          <Field label={bc.ratePlan.code}>
            <Input value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} />
          </Field>
          <Field label={bc.ratePlan.name}>
            <Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} />
          </Field>
          <Field label={bc.ratePlan.description}>
            <Input value={form.description} onChange={(e) => setForm({ ...form, description: e.target.value })} />
          </Field>
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={form.is_default}
              onChange={(e) => setForm({ ...form, is_default: e.target.checked })}
            />
            {bc.ratePlan.isDefault}
          </label>
        </div>
        <DialogFooter>
          <Button variant="ghost" onClick={onClose}>{bc.cancel}</Button>
          <Button disabled={!valid || save.isPending} onClick={() => save.mutate()}>
            {save.isPending && <Loader2 className="h-4 w-4 mr-1.5 animate-spin" aria-hidden />}
            {bc.create}
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  );
}

/* ───────────────────────── shared ───────────────────────── */

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <label className="block space-y-1">
      <span className="text-xs font-medium text-muted-foreground">{label}</span>
      {children}
    </label>
  );
}
