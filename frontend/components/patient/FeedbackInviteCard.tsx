"use client";

/**
 * "How was your visit?" banner — feedback ecosystem Phase 1.
 *
 * Self-hiding dashboard card: fetches the patient's pending survey
 * invitations and renders nothing when there are none, so the dashboard
 * never shows an empty feedback slot. Deep-links into the public wizard
 * at /feedback/[token] (the token is the auth there — no session handoff
 * needed).
 *
 * Caregiver context: the query key carries `acting ?? "self"` and the API
 * wrapper injects X-Acting-For, so a caregiver sees — and can answer —
 * the active dependent's pending surveys (rule: caregiver-context.md).
 */

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowRight, Clock, MessageSquareHeart } from "lucide-react";

import { feedbackPortalApi } from "@/lib/api";
import { useAppStore } from "@/lib/store";
import { useI18n } from "@/lib/hooks/useI18n";
import { Button } from "@/components/ui/button";
import { Card, CardContent } from "@/components/ui/card";

export function FeedbackInviteCard() {
  const { t, isHindi } = useI18n();
  const acting = useAppStore((s) => s.activeDependentId);
  const L = t.portal.feedbackCard;

  const { data = [] } = useQuery({
    queryKey: ["portal", "feedback-invites", acting ?? "self"],
    queryFn: feedbackPortalApi.myInvitations,
    staleTime: 60_000,
  });

  if (data.length === 0) return null;
  const first = data[0];
  const surveyName =
    isHindi && first.template_name_hi ? first.template_name_hi : first.template_name_en;

  return (
    <Card className="border-primary/25 bg-gradient-to-r from-primary/10 via-primary/5 to-transparent animate-in fade-in slide-in-from-top-2 duration-300">
      <CardContent className="p-4 sm:p-5 flex items-center gap-4">
        <div className="h-11 w-11 shrink-0 rounded-2xl bg-primary/15 flex items-center justify-center">
          <MessageSquareHeart className="h-5 w-5 text-primary" aria-hidden />
        </div>
        <div className="flex-1 min-w-0">
          <p className="font-semibold leading-tight">{L.title}</p>
          <p className="text-xs text-muted-foreground mt-1 truncate">
            {surveyName} · {first.question_count} {L.questions}
            <span className="inline-flex items-center gap-1 ml-2">
              <Clock className="h-3 w-3" aria-hidden />
              {L.minute}
            </span>
            {data.length > 1 && (
              <span className="ml-2">
                +{data.length - 1} {L.morePending}
              </span>
            )}
          </p>
        </div>
        <Button asChild size="sm" className="rounded-full shrink-0">
          <Link href={`/feedback/${first.token}`}>
            {L.cta}
            <ArrowRight className="h-3.5 w-3.5 ml-1.5" aria-hidden />
          </Link>
        </Button>
      </CardContent>
    </Card>
  );
}
