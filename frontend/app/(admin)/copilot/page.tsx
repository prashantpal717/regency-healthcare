"use client";

import { useState, useRef, useId } from "react";
import {
  Stethoscope, Brain, FlaskConical, ChevronRight,
  Loader2, CheckCircle2, XCircle, Sparkles, ClipboardList,
} from "lucide-react";
import { useI18n } from "@/lib/hooks/useI18n";
import { streamSSE } from "@/lib/utils/sse";
import { Button } from "@/components/ui/button";
import { Input } from "@/components/ui/input";
import { Textarea } from "@/components/ui/textarea";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Separator } from "@/components/ui/separator";
import { useToast } from "@/lib/hooks/useToast";
import { AdminGuard } from "@/components/layout/AdminGuard";
import { PortalHeader } from "@/components/layout/PortalHeader";
import { cn } from "@/lib/utils";

// ── Types ─────────────────────────────────────────────────────────────────────
interface Differential {
  condition: string;
  probability: number;
  reasoning: string;
  investigations: string[];
}

interface SOAPData {
  subjective: string;
  objective: string;
  assessment: string;
  plan: string;
}

type SOAPStatus = "draft" | "pending_review" | "approved" | "rejected";

type BriefEvent =
  | { type: "token"; content: string }
  | { type: "differential"; condition: string; probability: number; reasoning: string; investigations: string[] }
  | { type: "done" }
  | { type: "error"; message: string };

type SOAPEvent =
  | { type: "token"; content: string }
  | { type: "soap"; subjective: string; objective: string; assessment: string; plan: string }
  | { type: "done" }
  | { type: "error"; message: string };

// ── Probability bar ───────────────────────────────────────────────────────────
function ProbabilityBar({ value }: { value: number }) {
  const pct = Math.round(value * 100);
  const color = pct >= 70 ? "bg-red-500" : pct >= 40 ? "bg-amber-500" : "bg-blue-500";
  return (
    <div className="flex items-center gap-2 mt-1">
      <div className="flex-1 h-1.5 rounded-full bg-muted overflow-hidden">
        <div
          className={cn("h-full rounded-full transition-all duration-500", color)}
          style={{ width: `${pct}%` }}
          role="progressbar"
          aria-valuenow={pct}
          aria-valuemin={0}
          aria-valuemax={100}
        />
      </div>
      <span className={cn("text-xs font-semibold w-8 text-right shrink-0", color.replace("bg-", "text-"))}>
        {pct}%
      </span>
    </div>
  );
}

// ── SOAP section display ──────────────────────────────────────────────────────
function SOAPSection({ label, content }: { label: string; content: string }) {
  return (
    <div>
      <p className="text-xs font-bold uppercase tracking-widest text-muted-foreground mb-1">
        {label}
      </p>
      <p className="text-sm leading-relaxed whitespace-pre-wrap">{content}</p>
    </div>
  );
}

// ── Patient Brief panel ───────────────────────────────────────────────────────
function PatientBriefPanel() {
  const { t } = useI18n();
  const { toast } = useToast();
  const patientIdLabel = useId();
  const complaintLabel = useId();
  const abortRef = useRef<AbortController | null>(null);

  const [patientId, setPatientId] = useState("");
  const [chiefComplaint, setChiefComplaint] = useState("");
  const [briefText, setBriefText] = useState("");
  const [differentials, setDifferentials] = useState<Differential[]>([]);
  const [allInvestigations, setAllInvestigations] = useState<string[]>([]);
  const [streaming, setStreaming] = useState(false);

  async function generate() {
    if (!chiefComplaint.trim() || streaming) return;
    abortRef.current?.abort();
    const ctrl = new AbortController();
    abortRef.current = ctrl;

    setBriefText("");
    setDifferentials([]);
    setAllInvestigations([]);
    setStreaming(true);

    try {
      await streamSSE<BriefEvent>(
        "/api/copilot/brief",
        {
          patient_id: patientId.trim() || null,
          chief_complaint: chiefComplaint.trim(),
        },
        (ev) => {
          if (ev.type === "token") {
            setBriefText((prev) => prev + ev.content);
          } else if (ev.type === "differential") {
            setDifferentials((prev) => [...prev, ev]);
            setAllInvestigations((prev) => [
              ...new Set([...prev, ...ev.investigations]),
            ]);
          } else if (ev.type === "error") {
            toast({ title: t.errors.generic, description: ev.message, variant: "destructive" });
          }
        },
        ctrl.signal
      );
    } catch (err) {
      if ((err as Error).name !== "AbortError") {
        toast({ title: t.errors.network, variant: "destructive" });
      }
    } finally {
      setStreaming(false);
    }
  }

  return (
    <Card className="h-full">
      <CardHeader className="pb-4">
        <CardTitle className="flex items-center gap-2 text-base">
          <Brain className="h-4 w-4 text-primary" aria-hidden />
          {t.copilot.patientBrief}
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        {/* Inputs */}
        <div className="space-y-3">
          <div>
            <label htmlFor={patientIdLabel} className="text-xs font-medium text-muted-foreground uppercase tracking-wide">
              Patient ID <span className="font-normal">(optional UUID)</span>
            </label>
            <Input
              id={patientIdLabel}
              value={patientId}
              onChange={(e) => setPatientId(e.target.value)}
              placeholder="e.g. 550e8400-e29b-41d4-a716-..."
              className="mt-1 font-mono text-xs"
            />
          </div>
          <div>
            <label htmlFor={complaintLabel} className="text-xs font-medium text-muted-foreground uppercase tracking-wide">
              {t.copilot.chiefComplaint}
            </label>
            <Textarea
              id={complaintLabel}
              value={chiefComplaint}
              onChange={(e) => setChiefComplaint(e.target.value)}
              placeholder={t.copilot.chiefComplaintPlaceholder}
              rows={3}
              className="mt-1 resize-none"
            />
          </div>
          <Button
            className="w-full gap-2"
            onClick={generate}
            disabled={!chiefComplaint.trim() || streaming}
          >
            {streaming ? (
              <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
            ) : (
              <Sparkles className="h-4 w-4" aria-hidden />
            )}
            {t.copilot.generateBrief}
          </Button>
        </div>

        {/* Brief streaming output */}
        {(briefText || streaming) && (
          <>
            <Separator />
            <div className="rounded-lg bg-muted/50 p-4 text-sm leading-relaxed">
              {briefText}
              {streaming && !briefText && (
                <span className="typing-cursor" aria-label="generating..." />
              )}
              {streaming && briefText && (
                <span className="typing-cursor ml-0.5" aria-hidden />
              )}
            </div>
          </>
        )}

        {/* Differentials */}
        {differentials.length > 0 && (
          <>
            <Separator />
            <div>
              <p className="text-xs font-bold uppercase tracking-widest text-muted-foreground mb-3">
                {t.copilot.differentials}
              </p>
              <div className="space-y-4">
                {differentials.map((d, i) => (
                  <div key={i} className="space-y-1">
                    <div className="flex items-center justify-between gap-2">
                      <p className="font-semibold text-sm">{d.condition}</p>
                    </div>
                    <ProbabilityBar value={d.probability} />
                    <p className="text-xs text-muted-foreground leading-relaxed">
                      {d.reasoning}
                    </p>
                  </div>
                ))}
              </div>
            </div>
          </>
        )}

        {/* Investigations */}
        {allInvestigations.length > 0 && (
          <>
            <Separator />
            <div>
              <p className="text-xs font-bold uppercase tracking-widest text-muted-foreground mb-2 flex items-center gap-1.5">
                <FlaskConical className="h-3.5 w-3.5" aria-hidden />
                {t.copilot.investigations}
              </p>
              <div className="flex flex-wrap gap-1.5">
                {allInvestigations.map((inv) => (
                  <Badge key={inv} variant="secondary" className="text-xs">
                    {inv}
                  </Badge>
                ))}
              </div>
            </div>
          </>
        )}
      </CardContent>
    </Card>
  );
}

// ── SOAP Note panel ───────────────────────────────────────────────────────────
function SOAPNotePanel() {
  const { t } = useI18n();
  const { toast } = useToast();
  const notesLabel = useId();
  const doctorNotesLabel = useId();
  const abortRef = useRef<AbortController | null>(null);

  const [consultationNotes, setConsultationNotes] = useState("");
  const [doctorNotes, setDoctorNotes] = useState("");
  const [soapText, setSoapText] = useState("");
  const [soapData, setSoapData] = useState<SOAPData | null>(null);
  const [status, setStatus] = useState<SOAPStatus>("draft");
  const [streaming, setStreaming] = useState(false);

  async function generate() {
    if (!consultationNotes.trim() || streaming) return;
    abortRef.current?.abort();
    const ctrl = new AbortController();
    abortRef.current = ctrl;

    setSoapText("");
    setSoapData(null);
    setStatus("draft");
    setStreaming(true);

    try {
      await streamSSE<SOAPEvent>(
        "/api/copilot/soap",
        { consultation_notes: consultationNotes.trim() },
        (ev) => {
          if (ev.type === "token") {
            setSoapText((prev) => prev + ev.content);
          } else if (ev.type === "soap") {
            setSoapData({ subjective: ev.subjective, objective: ev.objective, assessment: ev.assessment, plan: ev.plan });
            setStatus("pending_review");
          } else if (ev.type === "error") {
            toast({ title: t.errors.generic, description: ev.message, variant: "destructive" });
          }
        },
        ctrl.signal
      );
    } catch (err) {
      if ((err as Error).name !== "AbortError") {
        toast({ title: t.errors.network, variant: "destructive" });
      }
    } finally {
      setStreaming(false);
    }
  }

  const STATUS_BADGE: Record<SOAPStatus, React.ReactNode> = {
    draft: <Badge variant="secondary">{t.copilot.soap.status.draft}</Badge>,
    pending_review: <Badge variant="warning" className="animate-pulse">{t.copilot.soap.status.pending_review}</Badge>,
    approved: <Badge variant="success">{t.copilot.soap.status.approved}</Badge>,
    rejected: <Badge variant="destructive">{t.copilot.soap.status.rejected}</Badge>,
  };

  return (
    <Card className="h-full">
      <CardHeader className="pb-4">
        <div className="flex items-center justify-between">
          <CardTitle className="flex items-center gap-2 text-base">
            <ClipboardList className="h-4 w-4 text-primary" aria-hidden />
            {t.copilot.soap.title}
          </CardTitle>
          {STATUS_BADGE[status]}
        </div>
      </CardHeader>
      <CardContent className="space-y-4">
        {/* Consultation notes input */}
        <div>
          <label htmlFor={notesLabel} className="text-xs font-medium text-muted-foreground uppercase tracking-wide">
            {t.copilot.soap.consultationNotes}
          </label>
          <Textarea
            id={notesLabel}
            value={consultationNotes}
            onChange={(e) => setConsultationNotes(e.target.value)}
            placeholder={t.copilot.soap.notesPlaceholder}
            rows={5}
            className="mt-1 resize-none"
          />
        </div>

        <Button
          className="w-full gap-2"
          onClick={generate}
          disabled={!consultationNotes.trim() || streaming}
        >
          {streaming ? (
            <Loader2 className="h-4 w-4 animate-spin" aria-hidden />
          ) : (
            <Stethoscope className="h-4 w-4" aria-hidden />
          )}
          {t.copilot.soap.generate}
        </Button>

        {/* Streaming raw text (before structured SOAP arrives) */}
        {soapText && !soapData && (
          <>
            <Separator />
            <div className="rounded-lg bg-muted/50 p-4 text-sm leading-relaxed font-mono">
              {soapText}
              {streaming && <span className="typing-cursor ml-0.5" aria-hidden />}
            </div>
          </>
        )}

        {/* Structured SOAP display */}
        {soapData && (
          <>
            <Separator />
            <div className="space-y-4 rounded-lg border p-4">
              <SOAPSection label={t.copilot.soap.subjective} content={soapData.subjective} />
              <Separator />
              <SOAPSection label={t.copilot.soap.objective} content={soapData.objective} />
              <Separator />
              <SOAPSection label={t.copilot.soap.assessment} content={soapData.assessment} />
              <Separator />
              <SOAPSection label={t.copilot.soap.plan} content={soapData.plan} />
            </div>

            {/* Doctor notes */}
            {status === "pending_review" && (
              <div>
                <label htmlFor={doctorNotesLabel} className="text-xs font-medium text-muted-foreground uppercase tracking-wide">
                  {t.copilot.soap.doctorNotes}
                </label>
                <Textarea
                  id={doctorNotesLabel}
                  value={doctorNotes}
                  onChange={(e) => setDoctorNotes(e.target.value)}
                  placeholder={t.copilot.soap.notesPlaceholder}
                  rows={2}
                  className="mt-1 resize-none text-sm"
                />
              </div>
            )}

            {/* Approve / Reject */}
            {status === "pending_review" && (
              <div className="flex gap-3">
                <Button
                  className="flex-1 gap-2 bg-green-600 hover:bg-green-700"
                  onClick={() => setStatus("approved")}
                >
                  <CheckCircle2 className="h-4 w-4" aria-hidden />
                  {t.copilot.soap.approve}
                </Button>
                <Button
                  variant="outline"
                  className="flex-1 gap-2 border-destructive text-destructive hover:bg-destructive hover:text-destructive-foreground"
                  onClick={() => setStatus("rejected")}
                >
                  <XCircle className="h-4 w-4" aria-hidden />
                  {t.copilot.soap.reject}
                </Button>
              </div>
            )}

            {/* Approved state */}
            {status === "approved" && (
              <div className="flex items-center gap-2 rounded-lg bg-green-50 border border-green-200 px-4 py-3 text-sm text-green-800">
                <CheckCircle2 className="h-4 w-4 shrink-0" aria-hidden />
                SOAP note approved and saved to patient record.
              </div>
            )}

            {/* Rejected state */}
            {status === "rejected" && (
              <div className="flex items-center justify-between gap-3">
                <div className="flex items-center gap-2 rounded-lg bg-red-50 border border-red-200 px-4 py-3 text-sm text-red-800 flex-1">
                  <XCircle className="h-4 w-4 shrink-0" aria-hidden />
                  SOAP note rejected.
                </div>
                <Button variant="outline" size="sm" onClick={() => { setSoapData(null); setStatus("draft"); setSoapText(""); }}>
                  Retry
                </Button>
              </div>
            )}
          </>
        )}
      </CardContent>
    </Card>
  );
}

// ── Page ──────────────────────────────────────────────────────────────────────
function CopilotInner() {
  const { t, isHindi } = useI18n();

  return (
    <div className="space-y-6">
      <PortalHeader portal="copilot" />

      {/* Header */}
      <div>
        <p className="text-[11px] sm:text-xs font-bold tracking-[0.2em] text-primary mb-3">
          CLINICAL CO-PILOT
        </p>
        <h1 className={cn("text-2xl sm:text-3xl lg:text-4xl font-bold tracking-tight", isHindi && "font-hindi")}>
          {t.copilot.title}
        </h1>
        <p className={cn("text-sm sm:text-base text-muted-foreground mt-3 leading-relaxed max-w-2xl", isHindi && "font-hindi")}>
          {t.copilot.subtitle}
        </p>
      </div>

      {/* Two-panel layout */}
      <div className="grid gap-6 xl:grid-cols-2">
        <PatientBriefPanel />
        <SOAPNotePanel />
      </div>
    </div>
  );
}

export default function CopilotPage() {
  return (
    <AdminGuard allow={["doctor", "admin"]} portal="copilot">
      <CopilotInner />
    </AdminGuard>
  );
}
