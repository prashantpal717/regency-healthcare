"use client";

/**
 * Recruitment / ATS — /hr/recruitment (HR programme, first AI feature).
 *
 * Gated to hr_manager / admin. Requisitions on the left; selecting one shows
 * its candidate pipeline. The headline feature is **AI resume parsing under a
 * human-in-the-loop gate**: "Parse with AI" stages the LLM extraction as a
 * draft the recruiter must Accept or Reject — nothing is written to the
 * candidate record until acceptance (root CLAUDE.md rule #2). Runs offline in
 * demo mode via the backend DemoClient.
 */

import { useState } from "react";
import Link from "next/link";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { ArrowLeft, Sparkles, Check, X, Loader2, Plus, Users, ChevronRight, Briefcase } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { recruitmentApi, hospitalsApi, ApiError } from "@/lib/api";
import type { CandidateInfo, ParsedResume } from "@/lib/api";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { cn } from "@/lib/utils";

const PIPELINE = ["applied", "screening", "shortlisted", "interview", "offer", "hired", "rejected"] as const;

function RecruitmentInner() {
  const { t } = useI18n();
  const c = t.recruitment;
  const qc = useQueryClient();
  const [selectedReq, setSelectedReq] = useState<string | null>(null);
  const [showReqForm, setShowReqForm] = useState(false);
  const [showCandForm, setShowCandForm] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const requisitions = useQuery({
    queryKey: ["hr", "recruitment", "requisitions"],
    queryFn: () => recruitmentApi.listRequisitions(),
  });
  const { data: hospitals } = useQuery({ queryKey: ["hospitals"], queryFn: () => hospitalsApi.list() });
  const candidates = useQuery({
    queryKey: ["hr", "recruitment", "candidates", selectedReq],
    queryFn: () => recruitmentApi.listCandidates({ requisition_id: selectedReq as string }),
    enabled: !!selectedReq,
  });

  const invalidate = () => qc.invalidateQueries({ queryKey: ["hr", "recruitment"] });
  const onErr = (e: unknown) => setError(e instanceof ApiError ? e.message : String(e));

  return (
    <div className="max-w-5xl">
      <Link href="/hr" className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-primary mb-4">
        <ArrowLeft className="h-4 w-4" aria-hidden />
        {c.back}
      </Link>

      <div className="flex flex-wrap items-start justify-between gap-3 mb-5">
        <div>
          <p className="text-[11px] font-bold tracking-[0.2em] text-primary mb-2">{c.eyebrow}</p>
          <h1 className="text-2xl font-bold tracking-tight">{c.title}</h1>
          <p className="text-sm text-muted-foreground mt-1 max-w-2xl">{c.subtitle}</p>
        </div>
      </div>

      {error && (
        <div className="rounded-md border border-destructive/30 bg-destructive/10 px-3 py-2 text-sm text-destructive mb-4">
          {error}
        </div>
      )}

      <div className="grid gap-5 md:grid-cols-[300px_1fr]">
        {/* ── Requisitions column ── */}
        <div className="space-y-3">
          <div className="flex items-center justify-between">
            <p className="text-sm font-semibold">{c.requisitions}</p>
            <Button size="sm" variant="outline" onClick={() => setShowReqForm((v) => !v)}>
              <Plus className="h-4 w-4 mr-1" aria-hidden /> {c.newRequisition}
            </Button>
          </div>

          {showReqForm && (
            <RequisitionForm
              hospitals={hospitals ?? []}
              onDone={() => { setShowReqForm(false); invalidate(); }}
              onError={onErr}
            />
          )}

          {requisitions.isLoading ? (
            <Skeleton className="h-40 w-full rounded-xl" />
          ) : !requisitions.data || requisitions.data.length === 0 ? (
            <p className="text-sm text-muted-foreground py-6">{c.noRequisitions}</p>
          ) : (
            <div className="space-y-2">
              {requisitions.data.map((r) => (
                <button
                  key={r.id}
                  onClick={() => { setSelectedReq(r.id); setShowCandForm(false); }}
                  className={cn(
                    "w-full rounded-lg border px-3 py-2.5 text-left transition-colors hover:bg-accent/40",
                    selectedReq === r.id && "border-primary bg-accent/50",
                  )}
                >
                  <div className="flex items-center justify-between gap-2">
                    <span className="font-medium text-sm">{r.title}</span>
                    <Badge variant="secondary" className="text-[10px]">{c.reqStatus[r.status as keyof typeof c.reqStatus] ?? r.status}</Badge>
                  </div>
                  <p className="text-xs text-muted-foreground mt-0.5 flex items-center gap-3">
                    <span className="inline-flex items-center gap-1"><Briefcase className="h-3 w-3" aria-hidden />{r.openings} {c.openings.toLowerCase()}</span>
                    <span className="inline-flex items-center gap-1"><Users className="h-3 w-3" aria-hidden />{r.candidate_count ?? 0} {c.candidateCount}</span>
                  </p>
                </button>
              ))}
            </div>
          )}
        </div>

        {/* ── Candidate pipeline ── */}
        <div className="space-y-3">
          {!selectedReq ? (
            <Card>
              <CardContent className="flex flex-col items-center gap-2 py-16 text-muted-foreground">
                <Users className="h-8 w-8" aria-hidden />
                <p className="text-sm">{c.selectRequisition}</p>
              </CardContent>
            </Card>
          ) : (
            <>
              <div className="flex items-center justify-between">
                <p className="text-sm font-semibold">{c.candidates}</p>
                <Button size="sm" variant="outline" onClick={() => setShowCandForm((v) => !v)}>
                  <Plus className="h-4 w-4 mr-1" aria-hidden /> {c.addCandidate}
                </Button>
              </div>

              {showCandForm && (
                <CandidateForm
                  requisitionId={selectedReq}
                  onDone={() => { setShowCandForm(false); invalidate(); }}
                  onError={onErr}
                />
              )}

              {candidates.isLoading ? (
                <Skeleton className="h-48 w-full rounded-xl" />
              ) : !candidates.data || candidates.data.length === 0 ? (
                <p className="text-sm text-muted-foreground py-6">{c.noCandidates}</p>
              ) : (
                <div className="space-y-3">
                  {candidates.data.map((cand) => (
                    <CandidateCard key={cand.id} cand={cand} onChanged={invalidate} onError={onErr} />
                  ))}
                </div>
              )}
            </>
          )}
        </div>
      </div>
    </div>
  );
}

/** Inline requisition create form. */
function RequisitionForm({
  hospitals, onDone, onError,
}: { hospitals: { id: string; name: string }[]; onDone: () => void; onError: (e: unknown) => void }) {
  const { t } = useI18n();
  const c = t.recruitment;
  const [title, setTitle] = useState("");
  const [hospitalId, setHospitalId] = useState(hospitals[0]?.id ?? "");
  const [openings, setOpenings] = useState(1);

  const mut = useMutation({
    mutationFn: () => recruitmentApi.createRequisition({ hospital_id: hospitalId, title, openings }),
    onError,
    onSuccess: onDone,
  });

  return (
    <Card>
      <CardContent className="space-y-2 p-3">
        <Input placeholder={c.reqTitle} value={title} onChange={(e) => setTitle(e.target.value)} />
        <select
          value={hospitalId}
          onChange={(e) => setHospitalId(e.target.value)}
          aria-label={c.branch}
          className="w-full rounded-md border bg-background px-3 py-2 text-sm"
        >
          {hospitals.map((h) => (<option key={h.id} value={h.id}>{h.name}</option>))}
        </select>
        <div className="flex items-center gap-2">
          <Input type="number" min={1} value={openings} onChange={(e) => setOpenings(Number(e.target.value))} className="w-24" aria-label={c.openings} />
          <Button size="sm" disabled={!title || !hospitalId || mut.isPending} onClick={() => mut.mutate()}>
            {mut.isPending ? c.creating : c.create}
          </Button>
        </div>
      </CardContent>
    </Card>
  );
}

/** Inline candidate create form (paste resume text). */
function CandidateForm({
  requisitionId, onDone, onError,
}: { requisitionId: string; onDone: () => void; onError: (e: unknown) => void }) {
  const { t } = useI18n();
  const c = t.recruitment;
  const [fullName, setFullName] = useState("");
  const [resumeText, setResumeText] = useState("");

  const mut = useMutation({
    mutationFn: () => recruitmentApi.createCandidate({ requisition_id: requisitionId, full_name: fullName, resume_text: resumeText }),
    onError,
    onSuccess: onDone,
  });

  return (
    <Card>
      <CardContent className="space-y-2 p-3">
        <Input placeholder={c.fullName} value={fullName} onChange={(e) => setFullName(e.target.value)} />
        <textarea
          placeholder={c.resumePlaceholder}
          value={resumeText}
          onChange={(e) => setResumeText(e.target.value)}
          rows={5}
          className="w-full rounded-md border bg-background px-3 py-2 text-sm focus:outline-none focus:ring-1 focus:ring-primary"
        />
        <Button size="sm" disabled={!fullName || mut.isPending} onClick={() => mut.mutate()}>
          {mut.isPending ? c.creating : c.create}
        </Button>
      </CardContent>
    </Card>
  );
}

/** A candidate row with the AI-parse HITL review gate + pipeline control. */
function CandidateCard({
  cand, onChanged, onError,
}: { cand: CandidateInfo; onChanged: () => void; onError: (e: unknown) => void }) {
  const { t } = useI18n();
  const c = t.recruitment;

  const parse = useMutation({
    mutationFn: () => recruitmentApi.parseResume(cand.id),
    onError, onSuccess: onChanged,
  });
  const decide = useMutation({
    mutationFn: (action: "accept" | "reject") => recruitmentApi.decideParse(cand.id, action),
    onError, onSuccess: onChanged,
  });
  const move = useMutation({
    mutationFn: (status: string) => recruitmentApi.setStatus(cand.id, status),
    onError, onSuccess: onChanged,
  });

  const pending = cand.ai_draft_status === "pending";
  const draft = cand.ai_draft;
  const parsed = cand.parsed_data;

  return (
    <Card>
      <CardContent className="p-4 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <p className="font-medium">{cand.full_name}</p>
              <Badge variant="secondary" className="text-[10px]">
                {c.pipeline[cand.status as keyof typeof c.pipeline] ?? cand.status}
              </Badge>
            </div>
            <p className="text-xs text-muted-foreground mt-0.5">
              {cand.email ?? c.none}{cand.phone ? ` · ${cand.phone}` : ""}{cand.source ? ` · ${cand.source}` : ""}
            </p>
          </div>
          <div className="flex items-center gap-2 shrink-0">
            {/* Pipeline move */}
            <select
              value={cand.status}
              onChange={(e) => move.mutate(e.target.value)}
              aria-label={c.moveTo}
              className="rounded-md border bg-background px-2 py-1.5 text-xs"
            >
              {PIPELINE.map((s) => (
                <option key={s} value={s}>{c.pipeline[s]}</option>
              ))}
            </select>
            {cand.ai_draft_status === "none" || cand.ai_draft_status === "rejected" ? (
              <Button size="sm" disabled={!cand.resume_text || parse.isPending} onClick={() => parse.mutate()}>
                {parse.isPending
                  ? <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
                  : <Sparkles className="h-4 w-4 mr-1" aria-hidden />}
                {parse.isPending ? c.parsing : c.parseResume}
              </Button>
            ) : null}
          </div>
        </div>

        {/* AI draft — HITL review gate */}
        {pending && draft && (
          <div className="rounded-lg border border-primary/30 bg-primary/5 p-3">
            <div className="flex items-center justify-between mb-2">
              <div className="flex items-center gap-2">
                <Sparkles className="h-4 w-4 text-primary" aria-hidden />
                <span className="text-sm font-semibold">{c.aiDraftTitle}</span>
                <Badge className="text-[10px] bg-primary/15 text-primary hover:bg-primary/15">{c.aiBadge}</Badge>
              </div>
              <div className="flex gap-2">
                <Button size="sm" disabled={decide.isPending} onClick={() => decide.mutate("accept")}>
                  <Check className="h-4 w-4 mr-1" aria-hidden /> {c.accept}
                </Button>
                <Button size="sm" variant="outline" disabled={decide.isPending} onClick={() => decide.mutate("reject")}>
                  <X className="h-4 w-4 mr-1" aria-hidden /> {c.reject}
                </Button>
              </div>
            </div>
            <p className="text-xs text-muted-foreground mb-3">{c.reviewNote}</p>
            <ParsedFields data={draft} />
          </div>
        )}

        {/* Accepted profile */}
        {!pending && parsed && (
          <div className="rounded-lg border bg-muted/30 p-3">
            <p className="text-sm font-semibold mb-2">{c.parsedTitle}</p>
            <ParsedFields data={parsed} />
          </div>
        )}
      </CardContent>
    </Card>
  );
}

/** Render the structured parse fields (shared by draft + accepted views). */
function ParsedFields({ data }: { data: ParsedResume }) {
  const { t } = useI18n();
  const c = t.recruitment;
  const chips = (items?: string[]) =>
    (items ?? []).map((s) => (
      <span key={s} className="inline-flex rounded-full bg-background border px-2 py-0.5 text-xs">{s}</span>
    ));
  return (
    <div className="grid gap-2 text-sm sm:grid-cols-2">
      <Field label={c.currentTitle} value={data.current_title ?? c.none} />
      <Field label={c.experience} value={data.experience_years != null ? `${data.experience_years} ${c.years}` : c.none} />
      <div className="sm:col-span-2">
        <p className="text-xs text-muted-foreground">{c.skills}</p>
        <div className="flex flex-wrap gap-1.5 mt-1">{data.skills?.length ? chips(data.skills) : c.none}</div>
      </div>
      <div className="sm:col-span-2">
        <p className="text-xs text-muted-foreground">{c.qualifications}</p>
        <div className="flex flex-wrap gap-1.5 mt-1">{data.qualifications?.length ? chips(data.qualifications) : c.none}</div>
      </div>
      {data.summary && (
        <div className="sm:col-span-2">
          <p className="text-xs text-muted-foreground">{c.summary}</p>
          <p className="text-sm mt-0.5">{data.summary}</p>
        </div>
      )}
    </div>
  );
}

function Field({ label, value }: { label: string; value: string }) {
  return (
    <div>
      <p className="text-xs text-muted-foreground">{label}</p>
      <p className="font-medium">{value}</p>
    </div>
  );
}

export default function HRRecruitmentPage() {
  return (
    <AdminGuard allow={["hr_manager", "admin"]} portal="employee">
      <RecruitmentInner />
    </AdminGuard>
  );
}
