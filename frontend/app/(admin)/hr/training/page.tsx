"use client";

/**
 * Training / L&D — /hr/training (HR programme Phase 2).
 *
 * Gated to hr_manager / admin. Three tabs:
 *   • Catalogue — courses (mandatory flag + recurrence).
 *   • Sessions  — scheduled offerings of a course.
 *   • Roster    — nominate staff to a session and mark completion.
 *
 * Completed non-expired mandatory training feeds the NABH HRM.TRAINING
 * evidence element (A3). No AI here, so no HITL gate.
 */

import { useState } from "react";
import Link from "next/link";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Plus, BookOpen, CalendarDays, Users, Check, Loader2, CheckCircle2 } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { trainingApi, hrApi, ApiError } from "@/lib/api";
import type { TrainingRecordInfo } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { cn } from "@/lib/utils";

type Tab = "catalog" | "sessions" | "roster";
const CATEGORIES = ["induction", "clinical", "safety", "compliance", "soft_skills"] as const;

function TrainingInner() {
  const { t } = useI18n();
  const c = t.training;
  const [tab, setTab] = useState<Tab>("catalog");
  const [error, setError] = useState<string | null>(null);
  const onErr = (e: unknown) => setError(e instanceof ApiError ? e.message : String(e));

  const tabs: { key: Tab; label: string; icon: typeof BookOpen }[] = [
    { key: "catalog", label: c.catalog, icon: BookOpen },
    { key: "sessions", label: c.sessions, icon: CalendarDays },
    { key: "roster", label: c.roster, icon: Users },
  ];

  return (
    <div className="max-w-5xl">
      <Link href="/hr" className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-primary mb-4">
        <ArrowLeft className="h-4 w-4" aria-hidden /> {c.back}
      </Link>
      <div className="mb-5">
        <p className="text-[11px] font-bold tracking-[0.2em] text-primary mb-2">{c.eyebrow}</p>
        <h1 className="text-2xl font-bold tracking-tight">{c.title}</h1>
        <p className="text-sm text-muted-foreground mt-1 max-w-2xl">{c.subtitle}</p>
      </div>

      {error && (
        <div className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-sm text-destructive mb-4">{error}</div>
      )}

      <div className="flex gap-1 border-b mb-5">
        {tabs.map(({ key, label, icon: Icon }) => (
          <button key={key} onClick={() => setTab(key)}
            className={cn("inline-flex items-center gap-1.5 px-4 py-2 text-sm font-medium border-b-2 -mb-px transition-colors",
              tab === key ? "border-primary text-primary" : "border-transparent text-muted-foreground hover:text-foreground")}>
            <Icon className="h-4 w-4" aria-hidden /> {label}
          </button>
        ))}
      </div>

      {tab === "catalog" && <CatalogTab onError={onErr} />}
      {tab === "sessions" && <SessionsTab onError={onErr} />}
      {tab === "roster" && <RosterTab onError={onErr} />}
    </div>
  );
}

// ── Catalogue ──────────────────────────────────────────────────────────
function CatalogTab({ onError }: { onError: (e: unknown) => void }) {
  const { t } = useI18n();
  const c = t.training;
  const qc = useQueryClient();
  const [show, setShow] = useState(false);
  const [title, setTitle] = useState("");
  const [category, setCategory] = useState<string>("clinical");
  const [mandatory, setMandatory] = useState(false);
  const [validity, setValidity] = useState("");

  const courses = useQuery({ queryKey: ["hr", "training", "courses"], queryFn: () => trainingApi.listCourses() });
  const create = useMutation({
    mutationFn: () => trainingApi.createCourse({
      title, category, is_mandatory: mandatory, validity_days: validity ? Number(validity) : null,
    }),
    onError,
    onSuccess: () => { setShow(false); setTitle(""); setValidity(""); setMandatory(false); qc.invalidateQueries({ queryKey: ["hr", "training", "courses"] }); },
  });

  return (
    <div className="space-y-3">
      <div className="flex justify-end">
        <Button size="sm" variant="outline" onClick={() => setShow((v) => !v)}>
          <Plus className="h-4 w-4 mr-1" aria-hidden /> {c.newCourse}
        </Button>
      </div>
      {show && (
        <Card><CardContent className="grid gap-2 p-3 sm:grid-cols-2">
          <Input placeholder={c.courseTitle} value={title} onChange={(e) => setTitle(e.target.value)} className="sm:col-span-2" />
          <select value={category} onChange={(e) => setCategory(e.target.value)} aria-label={c.category}
            className="rounded-md border bg-background px-3 py-2 text-sm">
            {CATEGORIES.map((cat) => <option key={cat} value={cat}>{(c.categories as Record<string, string>)[cat]}</option>)}
          </select>
          <Input type="number" min={1} placeholder={c.validityDays} value={validity} onChange={(e) => setValidity(e.target.value)} />
          <label className="inline-flex items-center gap-2 text-sm sm:col-span-2">
            <input type="checkbox" checked={mandatory} onChange={(e) => setMandatory(e.target.checked)} /> {c.mandatory}
          </label>
          <Button size="sm" disabled={!title || create.isPending} onClick={() => create.mutate()} className="sm:col-span-2 w-fit">
            {create.isPending ? c.creating : c.create}
          </Button>
        </CardContent></Card>
      )}
      {courses.isLoading ? <Skeleton className="h-40 w-full rounded-xl" />
        : !courses.data?.length ? <p className="text-sm text-muted-foreground py-4">{c.noCourses}</p>
        : (
          <div className="space-y-2">
            {courses.data.map((course) => (
              <div key={course.id} className="flex items-center justify-between rounded-lg border px-3 py-2.5">
                <div>
                  <p className="font-medium text-sm">{course.title}</p>
                  <p className="text-xs text-muted-foreground">
                    {(c.categories as Record<string, string>)[course.category] ?? course.category}
                    {course.validity_days ? ` · ${course.validity_days}d` : ` · ${c.noExpiry}`}
                  </p>
                </div>
                {course.is_mandatory && <Badge>{c.mandatory}</Badge>}
              </div>
            ))}
          </div>
        )}
    </div>
  );
}

// ── Sessions ───────────────────────────────────────────────────────────
function SessionsTab({ onError }: { onError: (e: unknown) => void }) {
  const { t } = useI18n();
  const c = t.training;
  const qc = useQueryClient();
  const [show, setShow] = useState(false);
  const [courseId, setCourseId] = useState("");
  const [date, setDate] = useState("");
  const [faculty, setFaculty] = useState("");
  const [venue, setVenue] = useState("");
  const [capacity, setCapacity] = useState("");

  const courses = useQuery({ queryKey: ["hr", "training", "courses"], queryFn: () => trainingApi.listCourses() });
  const sessions = useQuery({ queryKey: ["hr", "training", "sessions"], queryFn: () => trainingApi.listSessions() });
  const create = useMutation({
    mutationFn: () => trainingApi.scheduleSession({
      course_id: courseId, scheduled_on: date || null, faculty: faculty || null,
      venue: venue || null, capacity: capacity ? Number(capacity) : null,
    }),
    onError,
    onSuccess: () => { setShow(false); qc.invalidateQueries({ queryKey: ["hr", "training", "sessions"] }); },
  });

  return (
    <div className="space-y-3">
      <div className="flex justify-end">
        <Button size="sm" variant="outline" onClick={() => setShow((v) => !v)}>
          <Plus className="h-4 w-4 mr-1" aria-hidden /> {c.scheduleSession}
        </Button>
      </div>
      {show && (
        <Card><CardContent className="grid gap-2 p-3 sm:grid-cols-2">
          <select value={courseId} onChange={(e) => setCourseId(e.target.value)} aria-label={c.course}
            className="rounded-md border bg-background px-3 py-2 text-sm sm:col-span-2">
            <option value="">{c.course}</option>
            {courses.data?.map((co) => <option key={co.id} value={co.id}>{co.title}</option>)}
          </select>
          <Input type="date" value={date} onChange={(e) => setDate(e.target.value)} aria-label={c.date} />
          <Input placeholder={c.faculty} value={faculty} onChange={(e) => setFaculty(e.target.value)} />
          <Input placeholder={c.venue} value={venue} onChange={(e) => setVenue(e.target.value)} />
          <Input type="number" min={1} placeholder={c.capacity} value={capacity} onChange={(e) => setCapacity(e.target.value)} />
          <Button size="sm" disabled={!courseId || create.isPending} onClick={() => create.mutate()} className="sm:col-span-2 w-fit">
            {create.isPending ? c.creating : c.schedule}
          </Button>
        </CardContent></Card>
      )}
      {sessions.isLoading ? <Skeleton className="h-40 w-full rounded-xl" />
        : !sessions.data?.length ? <p className="text-sm text-muted-foreground py-4">{c.noSessions}</p>
        : (
          <div className="space-y-2">
            {sessions.data.map((s) => (
              <div key={s.id} className="flex items-center justify-between rounded-lg border px-3 py-2.5">
                <div>
                  <p className="font-medium text-sm">{s.course_title}</p>
                  <p className="text-xs text-muted-foreground">
                    {s.scheduled_on ?? "—"}{s.faculty ? ` · ${s.faculty}` : ""}{s.venue ? ` · ${s.venue}` : ""}
                  </p>
                </div>
                <Badge variant="secondary">{(t.training.status as Record<string, string>)[s.status] ?? s.status}</Badge>
              </div>
            ))}
          </div>
        )}
    </div>
  );
}

// ── Roster ─────────────────────────────────────────────────────────────
function RosterTab({ onError }: { onError: (e: unknown) => void }) {
  const { t } = useI18n();
  const c = t.training;
  const qc = useQueryClient();
  const [sessionId, setSessionId] = useState("");
  const [empId, setEmpId] = useState("");

  const sessions = useQuery({ queryKey: ["hr", "training", "sessions"], queryFn: () => trainingApi.listSessions() });
  const employees = useQuery({ queryKey: ["hr", "employees", "lnd"], queryFn: () => hrApi.listEmployees({ size: 100 }) });
  const records = useQuery({
    queryKey: ["hr", "training", "records", sessionId],
    queryFn: () => trainingApi.listRecords({ session_id: sessionId }),
    enabled: !!sessionId,
  });
  const invalidate = () => qc.invalidateQueries({ queryKey: ["hr", "training", "records", sessionId] });

  const nominate = useMutation({
    mutationFn: () => trainingApi.nominate({ session_id: sessionId, employee_ids: [empId] }),
    onError, onSuccess: () => { setEmpId(""); invalidate(); },
  });
  const complete = useMutation({
    mutationFn: (recordId: string) => trainingApi.complete(recordId, { completed_on: null, score: null }),
    onError, onSuccess: invalidate,
  });

  return (
    <div className="space-y-3">
      <select value={sessionId} onChange={(e) => setSessionId(e.target.value)} aria-label={c.sessions}
        className="w-full rounded-md border bg-background px-3 py-2 text-sm">
        <option value="">{c.selectSession}</option>
        {sessions.data?.map((s) => <option key={s.id} value={s.id}>{s.course_title} · {s.scheduled_on ?? "—"}</option>)}
      </select>

      {sessionId && (
        <>
          <div className="flex flex-wrap items-end gap-2">
            <select value={empId} onChange={(e) => setEmpId(e.target.value)} aria-label={c.nominate}
              className="flex-1 min-w-48 rounded-md border bg-background px-3 py-2 text-sm">
              <option value="">{c.nominate}</option>
              {employees.data?.items.map((e) => <option key={e.id} value={e.id}>{e.full_name}</option>)}
            </select>
            <Button size="sm" disabled={!empId || nominate.isPending} onClick={() => nominate.mutate()}>
              <Plus className="h-4 w-4 mr-1" aria-hidden /> {c.nominateBtn}
            </Button>
          </div>

          {records.isLoading ? <Skeleton className="h-32 w-full rounded-xl" />
            : !records.data?.length ? <p className="text-sm text-muted-foreground py-4">{c.noRecords}</p>
            : (
              <div className="space-y-2">
                {records.data.map((r) => <RosterRow key={r.id} r={r} onComplete={() => complete.mutate(r.id)} pending={complete.isPending} />)}
              </div>
            )}
        </>
      )}
    </div>
  );
}

function RosterRow({ r, onComplete, pending }: { r: TrainingRecordInfo; onComplete: () => void; pending: boolean }) {
  const { t } = useI18n();
  const c = t.training;
  return (
    <div className="flex items-center justify-between rounded-lg border px-3 py-2.5">
      <div>
        <p className="font-medium text-sm">{r.employee_name}</p>
        <p className="text-xs text-muted-foreground">
          {(c.status as Record<string, string>)[r.status] ?? r.status}
          {r.completed_on ? ` · ${c.completedOn} ${r.completed_on}` : ""}
          {r.expires_on ? ` · ${c.expicon} ${r.expires_on}` : ""}
        </p>
      </div>
      {r.status === "completed" ? (
        <Badge className="bg-emerald-100 text-emerald-700 hover:bg-emerald-100"><CheckCircle2 className="h-3.5 w-3.5 mr-1" aria-hidden />{c.status.completed}</Badge>
      ) : (
        <Button size="sm" variant="outline" disabled={pending} onClick={onComplete}>
          {pending ? <Loader2 className="h-4 w-4 mr-1 animate-spin" aria-hidden /> : <Check className="h-4 w-4 mr-1" aria-hidden />}
          {c.markComplete}
        </Button>
      )}
    </div>
  );
}

export default function HRTrainingPage() {
  return (
    <AdminGuard allow={["hr_manager", "admin"]} portal="employee">
      <TrainingInner />
    </AdminGuard>
  );
}
