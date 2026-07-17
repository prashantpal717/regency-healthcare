"use client";

/**
 * ESS dashboard feedback cards — feedback ecosystem Phase 3.
 *
 * Two side-by-side cards on the employee dashboard:
 * - **My surveys** — pending pulse / cross-department scorecard
 *   invitations, deep-linking into the same public token wizard patients
 *   use (`/feedback/[token]`). Self-hides when nothing is pending.
 * - **Recognition** — the identified org-wide high-five feed plus a
 *   send form (colleague picker + short message). Always visible: the
 *   positive channel should never look "empty by default".
 *
 * Anonymity note: pulse answers are aggregated k-anonymously server-side;
 * nothing here (or in any ESS API) exposes an individual's answers.
 */

import { useState } from "react";
import Link from "next/link";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ArrowRight, ClipboardList, HandHeart, PartyPopper, Send } from "lucide-react";

import { feedbackEmployeeApi } from "@/lib/api";
import { useI18n } from "@/lib/hooks/useI18n";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import {
  Select, SelectContent, SelectItem, SelectTrigger, SelectValue,
} from "@/components/ui/select";
import { useToast } from "@/lib/hooks/useToast";
import { formatDateTime } from "@/lib/utils/format";
import { cn } from "@/lib/utils";

function MySurveysCard() {
  const { t, isHindi } = useI18n();
  const L = t.employee.feedback;

  const { data = [] } = useQuery({
    queryKey: ["ess", "feedback-invites"],
    queryFn: feedbackEmployeeApi.myInvitations,
    staleTime: 60_000,
  });

  if (data.length === 0) return null;

  return (
    <Card className="border-blue-500/20 bg-gradient-to-r from-blue-500/5 to-transparent">
      <CardHeader className="pb-3">
        <CardTitle className="text-base flex items-center gap-2">
          <ClipboardList className="h-4 w-4 text-blue-600" aria-hidden />
          {L.surveysTitle}
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-2">
        {data.map((inv) => (
          <div
            key={inv.token}
            className="flex items-center gap-3 rounded-xl bg-background/70 border p-3"
          >
            <div className="flex-1 min-w-0">
              <p className={cn("text-sm font-medium truncate", isHindi && "font-hindi")}>
                {isHindi && inv.template_name_hi ? inv.template_name_hi : inv.template_name_en}
              </p>
              <p className="text-xs text-muted-foreground mt-0.5">
                {inv.question_count} {L.questions} · {L.anonymousNote}
              </p>
            </div>
            <Button asChild size="sm" className="rounded-full shrink-0">
              <Link href={`/feedback/${inv.token}`}>
                {L.answer}
                <ArrowRight className="h-3.5 w-3.5 ml-1" aria-hidden />
              </Link>
            </Button>
          </div>
        ))}
      </CardContent>
    </Card>
  );
}

function RecognitionCard() {
  const { t, isHindi } = useI18n();
  const { toast } = useToast();
  const qc = useQueryClient();
  const L = t.employee.feedback;

  const { data: feed = [] } = useQuery({
    queryKey: ["ess", "recognitions"],
    queryFn: feedbackEmployeeApi.recognitions,
    staleTime: 30_000,
  });
  const { data: colleagues = [] } = useQuery({
    queryKey: ["ess", "colleagues"],
    queryFn: feedbackEmployeeApi.colleagues,
    staleTime: 300_000,
  });

  const [toId, setToId] = useState("");
  const [message, setMessage] = useState("");

  const sendMutation = useMutation({
    mutationFn: () =>
      feedbackEmployeeApi.sendRecognition({ to_employee_id: toId, message }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ["ess", "recognitions"] });
      setToId("");
      setMessage("");
      toast({ title: L.sent });
    },
    onError: (error) =>
      toast({
        title: error instanceof Error && error.message ? error.message : t.errors.generic,
        variant: "destructive",
      }),
  });

  return (
    <Card>
      <CardHeader className="pb-3">
        <CardTitle className="text-base flex items-center gap-2">
          <HandHeart className="h-4 w-4 text-rose-500" aria-hidden />
          {L.recognitionTitle}
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        {/* Send form */}
        <div className="flex flex-wrap items-center gap-2">
          <Select value={toId} onValueChange={setToId}>
            <SelectTrigger className="h-9 w-48 text-xs">
              <SelectValue placeholder={L.pickColleague} />
            </SelectTrigger>
            <SelectContent>
              {colleagues.map((c) => (
                <SelectItem key={c.id} value={c.id} className="text-xs">
                  {c.full_name}
                  {c.department_name ? ` · ${c.department_name}` : ""}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
          <Input
            value={message}
            onChange={(e) => setMessage(e.target.value)}
            placeholder={L.messagePlaceholder}
            maxLength={280}
            className="h-9 flex-1 min-w-40 text-sm"
          />
          <Button
            size="sm"
            className="rounded-full"
            onClick={() => sendMutation.mutate()}
            disabled={!toId || message.trim().length < 3 || sendMutation.isPending}
          >
            <Send className="h-3.5 w-3.5 mr-1.5" aria-hidden />
            {L.send}
          </Button>
        </div>

        {/* Feed */}
        {feed.length === 0 ? (
          <p className={cn("text-sm text-muted-foreground py-3 text-center", isHindi && "font-hindi")}>
            {L.feedEmpty}
          </p>
        ) : (
          <div className="space-y-2">
            {feed.slice(0, 5).map((item) => (
              <div key={item.id} className="flex items-start gap-2.5 rounded-xl bg-muted/40 p-3">
                <PartyPopper className="h-4 w-4 mt-0.5 shrink-0 text-amber-500" aria-hidden />
                <div className="min-w-0">
                  <p className="text-sm leading-snug">
                    <span className="font-semibold">{item.from_name}</span>
                    {" → "}
                    <span className="font-semibold">{item.to_name}</span>
                    {": "}
                    {item.message}
                  </p>
                  <p className="text-[11px] text-muted-foreground mt-0.5">
                    {formatDateTime(item.created_at)}
                  </p>
                </div>
              </div>
            ))}
          </div>
        )}
      </CardContent>
    </Card>
  );
}

function My360Card() {
  const { t, isHindi } = useI18n();
  const L = t.employee.feedback;

  const { data = [] } = useQuery({
    queryKey: ["ess", "my-360"],
    queryFn: feedbackEmployeeApi.my360,
    staleTime: 300_000,
  });

  if (data.length === 0) return null;
  const latest = data[0];
  type RelKey = keyof typeof L.relations;

  return (
    <Card className="lg:col-span-2">
      <CardHeader className="pb-3">
        <CardTitle className="text-base flex items-center gap-2">
          <ClipboardList className="h-4 w-4 text-violet-600" aria-hidden />
          {L.my360Title}
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        <p className={cn("text-xs text-muted-foreground", isHindi && "font-hindi")}>
          {L.my360Note}
        </p>
        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-5">
          {latest.relations.map((rel) => (
            <div key={rel.relation} className="rounded-xl bg-muted/40 p-3 text-center">
              <p className="text-[11px] text-muted-foreground">
                {L.relations[rel.relation as RelKey] ?? rel.relation}
              </p>
              {/* Anonymity floors (peer n≥3, upward n≥5) render as
                  "awaiting more" — never a partial number. */}
              {rel.suppressed ? (
                <p className="text-[11px] text-muted-foreground mt-1.5 italic">
                  {L.awaitingMore}
                </p>
              ) : (
                <p className="text-xl font-bold tabular-nums mt-0.5">
                  {rel.avg_score ?? "—"}
                  <span className="text-[11px] font-normal text-muted-foreground">/5</span>
                </p>
              )}
              <p className="text-[10px] text-muted-foreground mt-0.5">
                {rel.responses} {L.responses}
              </p>
            </div>
          ))}
        </div>
        {latest.synthesis && (
          <div className="rounded-xl border bg-violet-50/50 p-3">
            <p className="text-[11px] font-semibold text-violet-800 mb-1">
              {L.my360Synthesis}
            </p>
            <p className="text-sm whitespace-pre-wrap leading-relaxed">{latest.synthesis}</p>
          </div>
        )}
      </CardContent>
    </Card>
  );
}

export function EssFeedbackCards() {
  return (
    <div className="mb-6 grid gap-4 lg:grid-cols-2 items-start">
      <MySurveysCard />
      <RecognitionCard />
      <My360Card />
    </div>
  );
}
