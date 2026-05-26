"use client";

/**
 * Dependent profile — shows the dependent's identity, address, blood
 * group, allergies, conditions, emergency contact, plus a permission
 * summary so the caregiver knows what they can do for this person.
 *
 * Editing is gated on ``permissions.can_update_profile`` per the spec.
 * "Open dashboard / vitals / labs as this dependent" buttons live here
 * too — clicking one sets the activeDependent context and routes to
 * the existing patient-portal pages, which already render against
 * ``activeDependentId`` when set.
 */

import { useState } from "react";
import { useRouter } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft, Calendar, Droplets, HeartPulse, Loader2, Mail, MapPin,
  Phone, ShieldCheck, User, Users, X, Save, Edit3, AlertCircle,
} from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { useAppStore } from "@/lib/store";
import { caregiverApi, type DependentDetails, type DependentProfileUpdate } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { useToast } from "@/lib/hooks/useToast";
import { cn } from "@/lib/utils";


export default function DependentProfilePage({
  params,
}: {
  // Next.js 14 passes dynamic-route params as a plain object (no
  // ``use()`` unwrap needed — that's the Next.js 15 API). Reverted from
  // an earlier 15-style ``use(params)`` call that threw at runtime.
  params: { id: string };
}) {
  const router = useRouter();
  const { t } = useI18n();
  const { id } = params;

  const { data: dep, isLoading, error } = useQuery({
    queryKey: ["caregiver", "dependent", id],
    queryFn: () => caregiverApi.getDependent(id),
    staleTime: 60_000,
  });

  if (isLoading) {
    return (
      <div className="py-12 flex justify-center">
        <Loader2 className="h-6 w-6 animate-spin text-muted-foreground" aria-hidden />
      </div>
    );
  }
  if (error || !dep) {
    return (
      <div className="max-w-md mx-auto py-12 text-center space-y-3">
        <AlertCircle className="h-8 w-8 text-rose-500 mx-auto" aria-hidden />
        <p className="text-sm text-muted-foreground">
          We couldn't load this dependent's profile, or you no longer have access.
        </p>
        <Button variant="ghost" onClick={() => router.push("/portal/caregiver/dependents")}>
          <ArrowLeft className="h-4 w-4 mr-1.5" aria-hidden />
          Back to my dependents
        </Button>
      </div>
    );
  }

  return <DependentProfileView dependent={dep} />;
}


function DependentProfileView({ dependent }: { dependent: DependentDetails }) {
  const router = useRouter();
  const { t } = useI18n();
  const [editing, setEditing] = useState(false);

  return (
    <div className="space-y-5">
      {/* Top breadcrumb */}
      <Button variant="ghost" size="sm" onClick={() => router.push("/portal/caregiver/dependents")}>
        <ArrowLeft className="h-4 w-4 mr-1" aria-hidden />
        {t.portal.caregiver.title}
      </Button>

      {/* Hero card */}
      <Card className="bg-gradient-to-br from-cyan-50/60 via-white to-violet-50/60 dark:from-cyan-950/20 dark:to-violet-950/20 border-cyan-200/50">
        <CardContent className="p-5 flex items-center gap-4">
          <div className="h-16 w-16 rounded-2xl bg-gradient-to-br from-amber-500/25 to-orange-500/25 text-amber-800 flex items-center justify-center text-xl font-bold shrink-0 ring-1 ring-amber-500/30">
            {dependent.photo_initials ?? dependent.full_name.charAt(0).toUpperCase()}
          </div>
          <div className="min-w-0 flex-1">
            <h1 className="text-xl font-bold tracking-tight truncate">{dependent.full_name}</h1>
            <div className="flex flex-wrap items-center gap-1.5 text-xs text-muted-foreground mt-0.5">
              {dependent.age != null && <span>Age {dependent.age}</span>}
              {dependent.gender && <>
                <span>·</span><span className="capitalize">{dependent.gender}</span>
              </>}
              {dependent.blood_group && <>
                <span>·</span><span>{dependent.blood_group}</span>
              </>}
            </div>
            <div className="flex items-center gap-1.5 mt-2">
              <Badge variant="secondary" className="gap-1 bg-amber-500/10 text-amber-800 ring-1 ring-amber-500/20 border-0">
                <Users className="h-3 w-3" aria-hidden />
                {t.portal.caregiver.cardManaging} · {t.portal.caregiver.relationship[dependent.relationship_type]}
              </Badge>
              {dependent.consent_method === "otp_dependent_phone" && (
                <Badge variant="secondary" className="gap-1 bg-emerald-500/10 text-emerald-800 ring-1 ring-emerald-500/20 border-0">
                  <ShieldCheck className="h-3 w-3" aria-hidden />
                  Consent verified
                </Badge>
              )}
            </div>
          </div>
          {dependent.permissions.can_update_profile && (
            <Button size="sm" variant="outline" onClick={() => setEditing((v) => !v)}>
              {editing ? <X className="h-4 w-4 mr-1" /> : <Edit3 className="h-4 w-4 mr-1" />}
              {editing ? "Cancel" : "Edit"}
            </Button>
          )}
        </CardContent>
      </Card>

      {/* Two-column body */}
      <div className="grid gap-4 md:grid-cols-2">
        {editing ? (
          <ProfileEditCard dependent={dependent} onDone={() => setEditing(false)} />
        ) : (
          <ProfileViewCard dependent={dependent} />
        )}
        <PermissionsCard dependent={dependent} />
      </div>
    </div>
  );
}


function ProfileViewCard({ dependent: d }: { dependent: DependentDetails }) {
  const addressParts = [d.address_line1, d.address_line2, d.landmark, d.city, d.district, d.state, d.pincode].filter(Boolean);
  return (
    <Card>
      <CardHeader className="pb-3"><CardTitle className="text-base">Profile</CardTitle></CardHeader>
      <CardContent className="space-y-2 text-sm">
        <Row icon={Calendar} label="Date of Birth" value={d.date_of_birth ?? "—"} />
        <Row icon={Droplets} label="Blood group"  value={d.blood_group ?? "—"} />
        <Row icon={HeartPulse} label="Conditions" value={d.conditions.length ? d.conditions.join(", ") : "—"} />
        <Row icon={AlertCircle} label="Allergies"  value={d.allergies.length ? d.allergies.join(", ") : "—"} />
        <Row icon={MapPin} label="Address"        value={addressParts.length ? addressParts.join(", ") : "—"} />
        {d.emergency_contact && (
          <Row icon={Phone} label="Emergency"
            value={`${d.emergency_contact.name ?? "—"} (${d.emergency_contact.relation ?? "—"}) · ${d.emergency_contact.phone ?? "—"}`}
          />
        )}
      </CardContent>
    </Card>
  );
}


function Row({ icon: Icon, label, value }: { icon: React.ElementType; label: string; value: string }) {
  return (
    <div className="flex items-start gap-2.5 py-1.5 border-b last:border-0">
      <Icon className="h-3.5 w-3.5 text-muted-foreground shrink-0 mt-0.5" aria-hidden />
      <div className="min-w-0 flex-1">
        <p className="text-[10px] font-bold uppercase tracking-wider text-muted-foreground">{label}</p>
        <p className="text-sm text-foreground break-words">{value}</p>
      </div>
    </div>
  );
}


function PermissionsCard({ dependent: d }: { dependent: DependentDetails }) {
  const flags: { key: keyof DependentDetails["permissions"]; label: string }[] = [
    { key: "can_view_records",       label: "View health records" },
    { key: "can_book_appointments",  label: "Book appointments"   },
    { key: "can_manage_medications", label: "Manage medications"  },
    { key: "can_download_reports",   label: "Download reports"    },
    { key: "can_update_profile",     label: "Update profile"      },
    { key: "can_manage_devices",     label: "Manage devices"      },
    { key: "can_view_billing",       label: "View billing"        },
    { key: "can_share_records",      label: "Share records"       },
    { key: "can_link_abha",          label: "Link ABHA"           },
  ];
  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle className="text-base flex items-center gap-1.5">
          <ShieldCheck className="h-4 w-4 text-cyan-600" aria-hidden />
          What you can do
        </CardTitle>
      </CardHeader>
      <CardContent>
        <ul className="space-y-1.5 text-sm">
          {flags.map(({ key, label }) => (
            <li key={key} className="flex items-center justify-between py-1.5 border-b last:border-0">
              <span className="text-foreground/85">{label}</span>
              <span className={cn(
                "inline-flex items-center gap-1 rounded-full px-1.5 py-0 text-[9px] font-bold uppercase tracking-wider ring-1",
                d.permissions[key]
                  ? "bg-emerald-500/10 text-emerald-700 ring-emerald-500/20"
                  : "bg-muted text-muted-foreground ring-muted-foreground/20",
              )}>
                {d.permissions[key] ? "Allowed" : "Not allowed"}
              </span>
            </li>
          ))}
        </ul>
      </CardContent>
    </Card>
  );
}


function ProfileEditCard({ dependent: d, onDone }: {
  dependent: DependentDetails; onDone: () => void;
}) {
  const qc = useQueryClient();
  const { toast } = useToast();

  const [fullName, setFullName] = useState(d.full_name);
  const [bg, setBg] = useState(d.blood_group ?? "");
  const [conditions, setConditions] = useState((d.conditions ?? []).join(", "));
  const [allergies, setAllergies] = useState((d.allergies ?? []).join(", "));
  const [addr1, setAddr1] = useState(d.address_line1 ?? "");
  const [city, setCity] = useState(d.city ?? "");
  const [pincode, setPincode] = useState(d.pincode ?? "");
  const ec = d.emergency_contact ?? {};
  const [ecName, setEcName] = useState(ec.name ?? "");
  const [ecPhone, setEcPhone] = useState(ec.phone ?? "");

  const mutation = useMutation({
    mutationFn: (body: DependentProfileUpdate) => caregiverApi.updateDependent(d.patient_id, body),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["caregiver", "dependent", d.patient_id] });
      qc.invalidateQueries({ queryKey: ["caregiver", "dependents"] });
      toast({ title: "Profile saved" });
      onDone();
    },
    onError: () => toast({ title: "Could not save", variant: "destructive" }),
  });

  function save(e: React.FormEvent) {
    e.preventDefault();
    mutation.mutate({
      full_name: fullName,
      blood_group: bg || null,
      conditions: conditions.split(",").map((s) => s.trim()).filter(Boolean),
      allergies:  allergies.split(",").map((s) => s.trim()).filter(Boolean),
      address_line1: addr1 || null,
      city:    city || null,
      pincode: pincode || null,
      emergency_contact: (ecName || ecPhone)
        ? { name: ecName || undefined, phone: ecPhone || undefined }
        : null,
    });
  }

  return (
    <Card>
      <CardHeader className="pb-3"><CardTitle className="text-base">Edit profile</CardTitle></CardHeader>
      <CardContent>
        <form onSubmit={save} className="space-y-3">
          <Input value={fullName} onChange={(e) => setFullName(e.target.value)} placeholder="Full name" />
          <Input value={bg} onChange={(e) => setBg(e.target.value)} placeholder="Blood group" maxLength={5} />
          <Input value={conditions} onChange={(e) => setConditions(e.target.value)} placeholder="Conditions (comma-separated)" />
          <Input value={allergies} onChange={(e) => setAllergies(e.target.value)} placeholder="Allergies (comma-separated)" />
          <Input value={addr1} onChange={(e) => setAddr1(e.target.value)} placeholder="Address line 1" />
          <div className="grid grid-cols-2 gap-2">
            <Input value={city} onChange={(e) => setCity(e.target.value)} placeholder="City" />
            <Input value={pincode} onChange={(e) => setPincode(e.target.value.replace(/\D/g, ""))} inputMode="numeric" maxLength={6} placeholder="PIN code" />
          </div>
          <div className="grid grid-cols-2 gap-2">
            <Input value={ecName} onChange={(e) => setEcName(e.target.value)} placeholder="Emergency contact name" />
            <Input value={ecPhone} onChange={(e) => setEcPhone(e.target.value.replace(/\D/g, ""))} inputMode="numeric" maxLength={10} placeholder="Emergency phone" />
          </div>
          <div className="flex justify-end gap-2 pt-1">
            <Button type="button" variant="ghost" onClick={onDone} disabled={mutation.isPending}>Cancel</Button>
            <Button type="submit" disabled={mutation.isPending} className="bg-gradient-to-br from-cyan-500 to-violet-600 hover:from-cyan-600 hover:to-violet-700">
              {mutation.isPending
                ? <Loader2 className="h-4 w-4 mr-1.5 animate-spin" aria-hidden />
                : <Save className="h-4 w-4 mr-1.5" aria-hidden />}
              Save changes
            </Button>
          </div>
        </form>
      </CardContent>
    </Card>
  );
}
