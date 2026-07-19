"use client";

/**
 * Public survey wizard — feedback ecosystem Phase 1.
 *
 * The tokenised landing page for every patient feedback link (portal card
 * today, WhatsApp deep links when the WABA template lands). No auth — the
 * unguessable single-use token in the URL is the capability, so this page
 * must never import auth hooks (public-site invariant).
 *
 * UX contract (the whole point of this page):
 * - One question per screen, huge tap targets, zero typing unless the
 *   patient wants to type.
 * - Ratings auto-advance ~250ms after a tap — most surveys finish without
 *   ever touching a "Next" button.
 * - Bilingual: chrome via t.feedbackSurvey.*, question text arrives
 *   bilingual from the API (text_en / text_hi).
 * - DPDP: the welcome screen captures consent (checkbox, policy v1.0)
 *   before any answer is taken; the version is sent with the submission.
 * - Dead links (submitted / expired → HTTP 410, unknown → 404) get warm
 *   full-screen states, never an error toast.
 */

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import {
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  Clock,
  HeartHandshake,
  Loader2,
  MessageSquareHeart,
  ShieldCheck,
  ThumbsDown,
  ThumbsUp,
} from "lucide-react";

import {
  feedbackPublicApi,
  type PublicSurvey,
  type PublicSurveyQuestion,
  type SurveyAnswerInput,
} from "@/lib/api";
import { useI18n } from "@/lib/hooks/useI18n";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { Textarea } from "@/components/ui/textarea";
import { cn } from "@/lib/utils";

const CONSENT_POLICY_VERSION = "1.0";
const AUTO_ADVANCE_MS = 250;

const LIKERT_EMOJI = ["😞", "🙁", "😐", "🙂", "😍"];

/** Feedback tags offered on `tags` questions — codes stay English in the
 *  payload (analytics keys); display text is bilingual. */
const TAG_OPTIONS: { code: string; en: string; hi: string }[] = [
  { code: "wait_time", en: "Wait time", hi: "प्रतीक्षा समय" },
  { code: "staff_behaviour", en: "Staff behaviour", hi: "स्टाफ का व्यवहार" },
  { code: "cleanliness", en: "Cleanliness", hi: "स्वच्छता" },
  { code: "communication", en: "Communication", hi: "संवाद" },
  { code: "billing", en: "Billing", hi: "बिलिंग" },
  { code: "facilities", en: "Facilities", hi: "सुविधाएं" },
];

type AnswerValue = { score?: number; text?: string; tags?: string[] };

function questionText(q: PublicSurveyQuestion, isHindi: boolean): string {
  return isHindi && q.text_hi ? q.text_hi : q.text_en;
}

/** Full-viewport shell with the calm gradient backdrop shared by every
 *  wizard state (loading, dead link, questions, thanks). */
function Shell({ children }: { children: React.ReactNode }) {
  return (
    <div className="min-h-[calc(100vh-8rem)] bg-gradient-to-b from-primary/5 via-background to-background flex items-start sm:items-center justify-center px-4 py-8 sm:py-12">
      <div className="w-full max-w-lg">{children}</div>
    </div>
  );
}

function DeadLinkScreen({ title, body }: { title: string; body: string }) {
  const { t } = useI18n();
  return (
    <Shell>
      <div className="text-center bg-card border rounded-3xl shadow-sm p-10 animate-in fade-in zoom-in-95 duration-300">
        <MessageSquareHeart className="h-12 w-12 mx-auto text-primary/40 mb-4" aria-hidden />
        <h1 className="text-xl font-bold tracking-tight">{title}</h1>
        <p className="text-sm text-muted-foreground mt-3 leading-relaxed">{body}</p>
        <Button asChild variant="outline" className="mt-6 rounded-full">
          <Link href="/home">{t.feedbackSurvey.thanks.home}</Link>
        </Button>
      </div>
    </Shell>
  );
}

// ── Question renderers — big targets, minimal chrome ─────────────────────────

function LikertQuestion({
  value,
  onSelect,
}: {
  value: number | undefined;
  onSelect: (score: number) => void;
}) {
  const { t } = useI18n();
  return (
    <div className="grid grid-cols-5 gap-2 sm:gap-3" role="radiogroup">
      {LIKERT_EMOJI.map((emoji, i) => {
        const score = i + 1;
        const selected = value === score;
        return (
          <button
            key={score}
            role="radio"
            aria-checked={selected}
            aria-label={t.feedbackSurvey.scales.likert[i]}
            onClick={() => onSelect(score)}
            className={cn(
              "flex flex-col items-center gap-2 rounded-2xl border-2 py-4 px-1 transition-all duration-150",
              "hover:-translate-y-1 hover:shadow-md active:scale-95",
              selected
                ? "border-primary bg-primary/10 shadow-md -translate-y-1"
                : "border-transparent bg-muted/60"
            )}
          >
            <span className={cn("text-3xl sm:text-4xl transition-transform", selected && "scale-110")}>
              {emoji}
            </span>
            <span className="text-[10px] sm:text-xs font-medium text-muted-foreground leading-tight text-center">
              {t.feedbackSurvey.scales.likert[i]}
            </span>
          </button>
        );
      })}
    </div>
  );
}

function NpsQuestion({
  value,
  onSelect,
}: {
  value: number | undefined;
  onSelect: (score: number) => void;
}) {
  const { t } = useI18n();
  const tone = (n: number) =>
    n <= 6
      ? "bg-rose-50 text-rose-700 border-rose-200 hover:bg-rose-100"
      : n <= 8
        ? "bg-amber-50 text-amber-700 border-amber-200 hover:bg-amber-100"
        : "bg-emerald-50 text-emerald-700 border-emerald-200 hover:bg-emerald-100";
  return (
    <div>
      <div className="grid grid-cols-6 sm:grid-cols-11 gap-2" role="radiogroup">
        {Array.from({ length: 11 }, (_, n) => (
          <button
            key={n}
            role="radio"
            aria-checked={value === n}
            onClick={() => onSelect(n)}
            className={cn(
              "h-12 rounded-xl border-2 text-base font-bold transition-all duration-150 active:scale-95",
              tone(n),
              value === n && "ring-2 ring-primary ring-offset-2 scale-105"
            )}
          >
            {n}
          </button>
        ))}
      </div>
      <div className="flex justify-between mt-3 text-xs text-muted-foreground">
        <span>0 · {t.feedbackSurvey.scales.npsLow}</span>
        <span>10 · {t.feedbackSurvey.scales.npsHigh}</span>
      </div>
    </div>
  );
}

function YesNoQuestion({
  value,
  onSelect,
}: {
  value: number | undefined;
  onSelect: (score: number) => void;
}) {
  const { t } = useI18n();
  return (
    <div className="grid grid-cols-2 gap-3" role="radiogroup">
      <button
        role="radio"
        aria-checked={value === 1}
        onClick={() => onSelect(1)}
        className={cn(
          "flex flex-col items-center gap-2 rounded-2xl border-2 py-6 transition-all duration-150 active:scale-95",
          value === 1
            ? "border-emerald-500 bg-emerald-50 shadow-md"
            : "border-transparent bg-muted/60 hover:bg-emerald-50/60"
        )}
      >
        <ThumbsUp className="h-8 w-8 text-emerald-600" aria-hidden />
        <span className="font-semibold">{t.feedbackSurvey.scales.yes}</span>
      </button>
      <button
        role="radio"
        aria-checked={value === 0}
        onClick={() => onSelect(0)}
        className={cn(
          "flex flex-col items-center gap-2 rounded-2xl border-2 py-6 transition-all duration-150 active:scale-95",
          value === 0
            ? "border-rose-500 bg-rose-50 shadow-md"
            : "border-transparent bg-muted/60 hover:bg-rose-50/60"
        )}
      >
        <ThumbsDown className="h-8 w-8 text-rose-600" aria-hidden />
        <span className="font-semibold">{t.feedbackSurvey.scales.no}</span>
      </button>
    </div>
  );
}

function TagsQuestion({
  value,
  onToggle,
}: {
  value: string[];
  onToggle: (code: string) => void;
}) {
  const { t, isHindi } = useI18n();
  return (
    <div>
      <p className="text-xs text-muted-foreground mb-3">{t.feedbackSurvey.scales.tagsHint}</p>
      <div className="flex flex-wrap gap-2">
        {TAG_OPTIONS.map((tag) => {
          const selected = value.includes(tag.code);
          return (
            <button
              key={tag.code}
              aria-pressed={selected}
              onClick={() => onToggle(tag.code)}
              className={cn(
                "rounded-full border-2 px-4 py-2.5 text-sm font-medium transition-all duration-150 active:scale-95",
                selected
                  ? "border-primary bg-primary text-primary-foreground shadow-sm"
                  : "border-muted-foreground/20 bg-muted/40 hover:border-primary/40"
              )}
            >
              {selected && "✓ "}
              {isHindi ? tag.hi : tag.en}
            </button>
          );
        })}
      </div>
    </div>
  );
}

// ── The wizard ────────────────────────────────────────────────────────────────

/** Adaptive drill-down trigger (Phase 2): a plainly negative rating. */
function isLowScore(q: PublicSurveyQuestion, score: number): boolean {
  if (q.scale_type === "likert5") return score <= 2;
  if (q.scale_type === "nps") return score <= 6;
  if (q.scale_type === "yes_no") return score === 0;
  return false;
}

function SurveyWizard({ survey }: { survey: PublicSurvey }) {
  const { t, lang, isHindi } = useI18n();
  const S = t.feedbackSurvey;
  const queryClient = useQueryClient();

  // Drill-down questions are held out of the normal flow and spliced in
  // right after the first low rating — at most once, so the survey never
  // balloons past its advertised length by more than that one detour.
  const drilldowns = survey.questions.filter((q) => q.module === "drilldown");
  const [steps, setSteps] = useState<PublicSurveyQuestion[]>(() =>
    survey.questions.filter((q) => q.module !== "drilldown"),
  );
  const [drillUsed, setDrillUsed] = useState(false);

  // step -1 = welcome · 0..n-1 = questions · n = thanks
  const [step, setStep] = useState(-1);
  const [consented, setConsented] = useState(false);
  const [answers, setAnswers] = useState<Record<string, AnswerValue>>({});
  const advanceTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  useEffect(() => () => {
    if (advanceTimer.current) clearTimeout(advanceTimer.current);
  }, []);

  const total = steps.length;
  const isThanks = step >= total;
  const question = step >= 0 && step < total ? steps[step] : null;

  const submitMutation = useMutation({
    mutationFn: () => {
      const payload: SurveyAnswerInput[] = [];
      for (const q of survey.questions) {
        const a = answers[q.question_id];
        if (!a) continue;
        if (a.score !== undefined) payload.push({ question_id: q.question_id, score: a.score });
        else if (a.text?.trim()) payload.push({ question_id: q.question_id, value_text: a.text.trim() });
        else if (a.tags?.length) payload.push({ question_id: q.question_id, value_json: a.tags });
      }
      return feedbackPublicApi.submit(survey.token, {
        answers: payload,
        language: lang,
        consent_policy_version: CONSENT_POLICY_VERSION,
      });
    },
    onSuccess: () => {
      setStep(steps.length);
      // Refetch the pending-invites list now, in the background, so the
      // cache is already correct by the time the patient returns to the
      // dashboard. Plain invalidation isn't enough here: the dashboard
      // card is unmounted while this page is open, so it counts as an
      // "inactive" query — invalidateQueries only auto-refetches active
      // ones by default, and the app sets refetchOnMount: false (so a
      // later remount wouldn't fetch either). refetchType: "all" forces
      // the inactive query to refetch too.
      queryClient.invalidateQueries({ queryKey: ["portal", "feedback-invites"], refetchType: "all" });
    },
  });

  /** Advance, or submit when the last question was just answered. */
  const goNext = (fromStep: number, activeSteps: PublicSurveyQuestion[] = steps) => {
    if (fromStep + 1 >= activeSteps.length) submitMutation.mutate();
    else setStep(fromStep + 1);
  };

  /** Ratings record + auto-advance so most surveys are pure tapping.
   *  A first low rating splices the drill-down step(s) in right here, so
   *  the "what went wrong?" follow-up lands with full context. */
  const selectScore = (q: PublicSurveyQuestion, score: number) => {
    setAnswers((prev) => ({ ...prev, [q.question_id]: { score } }));

    let activeSteps = steps;
    if (isLowScore(q, score) && !drillUsed && drilldowns.length > 0) {
      activeSteps = [...steps.slice(0, step + 1), ...drilldowns, ...steps.slice(step + 1)];
      setSteps(activeSteps);
      setDrillUsed(true);
    }

    if (advanceTimer.current) clearTimeout(advanceTimer.current);
    const fromStep = step;
    advanceTimer.current = setTimeout(() => goNext(fromStep, activeSteps), AUTO_ADVANCE_MS);
  };

  // ── Thanks ──
  if (isThanks) {
    return (
      <div className="text-center bg-card border rounded-3xl shadow-sm p-10 animate-in fade-in zoom-in-95 duration-500">
        <div className="h-20 w-20 mx-auto rounded-full bg-emerald-100 flex items-center justify-center mb-5 animate-in zoom-in duration-700">
          <CheckCircle2 className="h-11 w-11 text-emerald-600" aria-hidden />
        </div>
        <h1 className="text-2xl font-bold tracking-tight">{S.thanks.title}</h1>
        <p className="text-sm text-muted-foreground mt-3 leading-relaxed">{S.thanks.body}</p>
        <Button asChild variant="outline" className="mt-6 rounded-full">
          <Link href="/home">{S.thanks.home}</Link>
        </Button>
      </div>
    );
  }

  // ── Welcome ──
  if (step === -1) {
    return (
      <div className="bg-card border rounded-3xl shadow-sm p-8 sm:p-10 animate-in fade-in slide-in-from-bottom-4 duration-300">
        <div className="h-14 w-14 rounded-2xl bg-primary/10 flex items-center justify-center mb-5">
          <HeartHandshake className="h-7 w-7 text-primary" aria-hidden />
        </div>
        <p className="text-[11px] font-bold tracking-[0.2em] text-primary mb-2">{S.welcome.kicker}</p>
        <h1 className="text-2xl sm:text-3xl font-bold tracking-tight leading-tight">
          {isHindi && survey.template_name_hi ? survey.template_name_hi : survey.template_name_en}
        </h1>
        <p className="text-sm text-muted-foreground mt-3 leading-relaxed">{S.welcome.intro}</p>

        <div className="flex items-center gap-4 mt-5 text-xs text-muted-foreground">
          <span className="flex items-center gap-1.5">
            <Clock className="h-3.5 w-3.5" aria-hidden />
            {S.welcome.timeEstimate}
          </span>
          <span>
            {total} {S.welcome.questionsLabel}
          </span>
        </div>

        <label className="flex items-start gap-3 mt-6 p-4 rounded-2xl bg-muted/50 cursor-pointer">
          <input
            type="checkbox"
            checked={consented}
            onChange={(e) => setConsented(e.target.checked)}
            className="mt-0.5 h-4 w-4 accent-[hsl(var(--primary))]"
          />
          <span className="text-xs text-muted-foreground leading-relaxed flex-1">
            <ShieldCheck className="h-3.5 w-3.5 inline mr-1 text-primary" aria-hidden />
            {S.welcome.consent}
          </span>
        </label>

        <Button
          size="lg"
          className="w-full mt-6 rounded-full text-base h-12"
          disabled={!consented}
          onClick={() => setStep(0)}
        >
          {S.welcome.start}
          <ArrowRight className="h-4 w-4 ml-2" aria-hidden />
        </Button>
      </div>
    );
  }

  // ── Question steps ──
  if (!question) return null;
  const current = answers[question.question_id];
  const isScale = ["likert5", "nps", "yes_no"].includes(question.scale_type);
  const canAdvance =
    question.scale_type === "text"
      ? !question.is_required || Boolean(current?.text?.trim())
      : question.scale_type === "tags"
        ? !question.is_required || Boolean(current?.tags?.length)
        : current?.score !== undefined;

  return (
    <div>
      {/* Progress */}
      <div className="flex items-center gap-3 mb-5">
        <div className="flex-1 h-2 rounded-full bg-muted overflow-hidden">
          <div
            className="h-full rounded-full bg-primary transition-all duration-500 ease-out"
            style={{ width: `${((step + 1) / (total + 1)) * 100}%` }}
          />
        </div>
        <span className="text-xs font-medium text-muted-foreground whitespace-nowrap">
          {step + 1} {S.nav.questionOf} {total}
        </span>
      </div>

      <div
        key={question.question_id} // remount per step → entry animation replays
        className="bg-card border rounded-3xl shadow-sm p-6 sm:p-8 animate-in fade-in slide-in-from-right-4 duration-300"
      >
        <h2 className="text-lg sm:text-xl font-bold tracking-tight leading-snug mb-1">
          {questionText(question, isHindi)}
        </h2>
        {!question.is_required && (
          <p className="text-xs text-muted-foreground mb-4">{S.nav.optional}</p>
        )}
        <div className="mt-5">
          {question.scale_type === "likert5" && (
            <LikertQuestion value={current?.score} onSelect={(s) => selectScore(question, s)} />
          )}
          {question.scale_type === "nps" && (
            <NpsQuestion value={current?.score} onSelect={(s) => selectScore(question, s)} />
          )}
          {question.scale_type === "yes_no" && (
            <YesNoQuestion value={current?.score} onSelect={(s) => selectScore(question, s)} />
          )}
          {question.scale_type === "text" && (
            <Textarea
              value={current?.text ?? ""}
              onChange={(e) =>
                setAnswers((prev) => ({
                  ...prev,
                  [question.question_id]: { text: e.target.value },
                }))
              }
              placeholder={S.scales.textPlaceholder}
              rows={4}
              className="rounded-2xl text-base"
            />
          )}
          {question.scale_type === "tags" && (
            <TagsQuestion
              value={current?.tags ?? []}
              onToggle={(code) =>
                setAnswers((prev) => {
                  const tags = prev[question.question_id]?.tags ?? [];
                  return {
                    ...prev,
                    [question.question_id]: {
                      tags: tags.includes(code)
                        ? tags.filter((c) => c !== code)
                        : [...tags, code],
                    },
                  };
                })
              }
            />
          )}
        </div>

        {submitMutation.isError && (
          <p className="text-xs text-destructive mt-4">{S.error}</p>
        )}

        {/* Nav row — ratings auto-advance; text/tags use explicit buttons. */}
        <div className="flex items-center justify-between mt-7">
          <Button
            variant="ghost"
            size="sm"
            className="rounded-full text-muted-foreground"
            onClick={() => setStep(step - 1)}
            disabled={step === 0 || submitMutation.isPending}
          >
            <ArrowLeft className="h-4 w-4 mr-1" aria-hidden />
            {S.nav.back}
          </Button>

          {!isScale && (
            <Button
              size="lg"
              className="rounded-full px-7"
              onClick={() => goNext(step)}
              disabled={!canAdvance || submitMutation.isPending}
            >
              {submitMutation.isPending ? (
                <>
                  <Loader2 className="h-4 w-4 mr-2 animate-spin" aria-hidden />
                  {S.nav.submitting}
                </>
              ) : step + 1 >= total ? (
                S.nav.submit
              ) : (
                <>
                  {S.nav.next}
                  <ArrowRight className="h-4 w-4 ml-2" aria-hidden />
                </>
              )}
            </Button>
          )}
          {isScale && submitMutation.isPending && (
            <span className="flex items-center text-sm text-muted-foreground">
              <Loader2 className="h-4 w-4 mr-2 animate-spin" aria-hidden />
              {S.nav.submitting}
            </span>
          )}
        </div>
      </div>
    </div>
  );
}

export default function PublicFeedbackSurveyPage() {
  const { t } = useI18n();
  const params = useParams<{ token: string }>();
  const token = params?.token ?? "";

  const { data, isLoading, error } = useQuery({
    queryKey: ["public", "feedback-survey", token],
    queryFn: () => feedbackPublicApi.getSurvey(token),
    enabled: Boolean(token),
    retry: false, // 404/410 are terminal — retrying just delays the dead-link screen
    refetchOnWindowFocus: false,
  });

  if (isLoading) {
    return (
      <Shell>
        <Skeleton className="h-80 rounded-3xl" />
      </Shell>
    );
  }

  if (error) {
    const status = (error as { status?: number }).status;
    return status === 410 ? (
      <DeadLinkScreen title={t.feedbackSurvey.gone.title} body={t.feedbackSurvey.gone.body} />
    ) : (
      <DeadLinkScreen title={t.feedbackSurvey.notFound.title} body={t.feedbackSurvey.notFound.body} />
    );
  }

  if (!data) return null;

  return (
    <Shell>
      <SurveyWizard survey={data} />
    </Shell>
  );
}
