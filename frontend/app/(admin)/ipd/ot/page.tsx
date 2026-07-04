"use client";

/**
 * Slim OT (operation theatre) slate — IPD portal Phase 3 (D8).
 *
 * Books a theatre slot for an admitted patient's surgery and drives it
 * through scheduled → in_progress → completed | cancelled. Deliberately
 * slim (doc §3.1/§9 D8): pre-op checklist, anaesthesia record, and CSSD
 * stay with the future dedicated OT portal.
 */

import { useState } from "react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { CalendarClock, CheckCircle2, PlayCircle, XCircle } from "lucide-react";

import { AdminGuard } from "@/components/layout/AdminGuard";
import {
  ipdPortalApi, otApi, doctorsApi,
  type ApiError, type OtBooking,
} from "@/lib/api";
import { useI18n } from "@/lib/hooks/useI18n";
import { toast } from "@/lib/hooks/useToast";
import { StaffPageHeader, EmptyState } from "@/components/staff/kit";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { formatDate } from "@/lib/utils/format";

const NEXT_STATUS: Record<OtBooking["status"], OtBooking["status"] | null> = {
  scheduled: "in_progress",
  in_progress: "completed",
  completed: null,
  cancelled: null,
};

function OtPage() {
  const { t } = useI18n();
  const o = t.ipd.ot;
  const qc = useQueryClient();

  const [admissionId, setAdmissionId] = useState("");
  const [theatreId, setTheatreId] = useState("");
  const [surgeonId, setSurgeonId] = useState("");
  const [procedureName, setProcedureName] = useState("");
  const [scheduledStart, setScheduledStart] = useState("");
  const [scheduledEnd, setScheduledEnd] = useState("");
  const [notes, setNotes] = useState("");

  const { data: admissions } = useQuery({
    queryKey: ["ipd", "admissions", "admitted"],
    queryFn: () => ipdPortalApi.admissions({ status: "admitted" }),
  });
  const { data: theatres } = useQuery({
    queryKey: ["ot", "theatres"],
    queryFn: () => otApi.theatres(),
  });
  const { data: doctors } = useQuery({
    queryKey: ["doctors", "for-ot"],
    queryFn: () => doctorsApi.list(),
    staleTime: 5 * 60_000,
  });
  const { data: bookings, isLoading: bookingsLoading } = useQuery({
    queryKey: ["ot", "bookings"],
    queryFn: () => otApi.bookings(),
    refetchInterval: 30_000,
  });

  function resetForm() {
    setAdmissionId(""); setTheatreId(""); setSurgeonId("");
    setProcedureName(""); setScheduledStart(""); setScheduledEnd(""); setNotes("");
  }

  const book = useMutation({
    mutationFn: () =>
      otApi.createBooking({
        admission_id: admissionId,
        theatre_id: theatreId,
        surgeon_id: surgeonId,
        procedure_name: procedureName.trim(),
        scheduled_start: new Date(scheduledStart).toISOString(),
        scheduled_end: new Date(scheduledEnd).toISOString(),
        notes: notes.trim() || undefined,
      }),
    onSuccess: () => {
      toast({ title: o.success });
      qc.invalidateQueries({ queryKey: ["ot", "bookings"] });
      resetForm();
    },
    onError: (e: unknown) =>
      toast({ title: t.ipd.common.error, description: (e as ApiError)?.message, variant: "destructive" }),
  });

  const updateStatus = useMutation({
    mutationFn: (vars: { id: string; status: OtBooking["status"] }) =>
      otApi.updateBookingStatus(vars.id, vars.status),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["ot", "bookings"] }),
    onError: (e: unknown) =>
      toast({ title: t.ipd.common.error, description: (e as ApiError)?.message, variant: "destructive" }),
  });

  const canSubmit =
    !!admissionId && !!theatreId && !!surgeonId && procedureName.trim() &&
    !!scheduledStart && !!scheduledEnd;

  const statusColor: Record<OtBooking["status"], string> = {
    scheduled: "bg-blue-100 text-blue-700 border-blue-200",
    in_progress: "bg-amber-100 text-amber-700 border-amber-200",
    completed: "bg-emerald-100 text-emerald-700 border-emerald-200",
    cancelled: "bg-slate-100 text-slate-600 border-slate-200",
  };

  return (
    <>
      <StaffPageHeader eyebrow={t.ipd.eyebrow} title={o.title} subtitle={o.subtitle} accent="fuchsia" />

      <div className="grid gap-4 lg:grid-cols-2">
        <Card>
          <CardContent className="p-4 space-y-3">
            <p className="mb-1 text-sm font-semibold">{o.bookSurgery}</p>
            <div>
              <label className="text-sm font-medium">{o.admission}</label>
              <Select value={admissionId} onValueChange={setAdmissionId}>
                <SelectTrigger><SelectValue placeholder={o.admission} /></SelectTrigger>
                <SelectContent>
                  {(admissions ?? []).map((a) => (
                    <SelectItem key={a.id} value={a.id}>
                      {a.patient_name} · {a.admission_no ?? a.id.slice(0, 8)}
                    </SelectItem>
                  ))}
                </SelectContent>
              </Select>
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="text-sm font-medium">{o.theatre}</label>
                <Select value={theatreId} onValueChange={setTheatreId}>
                  <SelectTrigger><SelectValue placeholder={o.theatre} /></SelectTrigger>
                  <SelectContent>
                    {(theatres ?? []).map((th) => (
                      <SelectItem key={th.id} value={th.id}>{th.name_en}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
              <div>
                <label className="text-sm font-medium">{o.surgeon}</label>
                <Select value={surgeonId} onValueChange={setSurgeonId}>
                  <SelectTrigger><SelectValue placeholder={o.surgeon} /></SelectTrigger>
                  <SelectContent>
                    {(doctors ?? []).map((d) => (
                      <SelectItem key={d.id} value={d.id}>{d.name}</SelectItem>
                    ))}
                  </SelectContent>
                </Select>
              </div>
            </div>
            <div>
              <label className="text-sm font-medium">{o.procedure}</label>
              <Input value={procedureName} onChange={(e) => setProcedureName(e.target.value)} />
            </div>
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="text-sm font-medium">{o.start}</label>
                <Input
                  type="datetime-local" value={scheduledStart}
                  onChange={(e) => setScheduledStart(e.target.value)}
                />
              </div>
              <div>
                <label className="text-sm font-medium">{o.end}</label>
                <Input
                  type="datetime-local" value={scheduledEnd}
                  onChange={(e) => setScheduledEnd(e.target.value)}
                />
              </div>
            </div>
            <div>
              <label className="text-sm font-medium">{o.notes}</label>
              <Textarea value={notes} onChange={(e) => setNotes(e.target.value)} rows={2} />
            </div>
            <Button
              className="w-full" disabled={!canSubmit || book.isPending}
              onClick={() => book.mutate()}
            >
              {book.isPending ? o.booking : o.book}
            </Button>
          </CardContent>
        </Card>

        <Card>
          <CardContent className="p-4">
            <p className="mb-3 text-sm font-semibold">{o.upcoming}</p>
            {bookingsLoading && <Skeleton className="h-32 w-full" />}
            {!bookingsLoading && (!bookings || bookings.length === 0) && (
              <EmptyState icon={CalendarClock} title={o.noBookings} />
            )}
            <div className="max-h-[28rem] space-y-2 overflow-y-auto">
              {bookings?.map((b) => {
                const next = NEXT_STATUS[b.status];
                return (
                  <div key={b.id} className="rounded-md border p-3 space-y-1">
                    <div className="flex items-center justify-between">
                      <p className="text-sm font-medium">{b.patient_name ?? "—"}</p>
                      <Badge variant="outline" className={statusColor[b.status]}>{b.status}</Badge>
                    </div>
                    <p className="text-xs text-muted-foreground">
                      {b.procedure_name} · {b.theatre_name ?? "—"} · {b.surgeon_name ?? "—"}
                    </p>
                    <p className="text-xs text-muted-foreground">
                      {formatDate(b.scheduled_start)} – {formatDate(b.scheduled_end)}
                    </p>
                    {(next || b.status === "scheduled") && (
                      <div className="flex gap-2 pt-1">
                        {next && (
                          <Button
                            size="sm" variant="outline"
                            onClick={() => updateStatus.mutate({ id: b.id, status: next })}
                          >
                            {next === "in_progress"
                              ? <PlayCircle className="h-3.5 w-3.5 mr-1" aria-hidden />
                              : <CheckCircle2 className="h-3.5 w-3.5 mr-1" aria-hidden />}
                            {next === "in_progress" ? o.start : o.complete}
                          </Button>
                        )}
                        {b.status === "scheduled" && (
                          <Button
                            size="sm" variant="ghost"
                            onClick={() => updateStatus.mutate({ id: b.id, status: "cancelled" })}
                          >
                            <XCircle className="h-3.5 w-3.5 mr-1" aria-hidden />
                            {o.cancel}
                          </Button>
                        )}
                      </div>
                    )}
                  </div>
                );
              })}
            </div>
          </CardContent>
        </Card>
      </div>
    </>
  );
}

export default function Page() {
  return (
    <AdminGuard allow={["ipd_coordinator", "admin", "doctor", "nurse", "front_desk"]} portal="ipd">
      <OtPage />
    </AdminGuard>
  );
}
