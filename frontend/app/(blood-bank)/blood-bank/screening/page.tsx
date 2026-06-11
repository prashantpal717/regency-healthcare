"use client";

/**
 * Screening review queue — the officer HITL release gate (Phase 1).
 *
 * Lists donations whose TTI results are entered and awaiting sign-off. Each
 * card shows the confirmatory ABO + the five markers; the officer accepts
 * (releases every quarantined unit to stock) or rejects (discards them). A
 * reactive marker disables Accept — it can only be rejected. Mirrors the lab's
 * pathologist sign-out gate. Polls every 5 s.
 */

import { useState } from "react";
import Link from "next/link";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { ShieldCheck, AlertTriangle } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Input } from "@/components/ui/input";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/lib/hooks/useI18n";
import { bloodBankApi, type ApiError, type BloodDonationListItem } from "@/lib/api";
import { toast } from "@/lib/hooks/useToast";
import { markerVariant } from "@/lib/blood-bank/bloodBankStatus";

const MARKERS = ["hiv", "hbsag", "hcv", "syphilis", "malaria"] as const;

export default function ScreeningReviewPage() {
  const { t } = useI18n();
  const tb = t.bloodBank;

  const queue = useQuery({
    queryKey: ["blood-bank", "screening-queue"],
    queryFn: () => bloodBankApi.listDonations({ screening_status: "entered", size: 100 }),
    refetchInterval: 5000,
  });

  return (
    <div className="space-y-6 max-w-3xl">
      <div>
        <h1 className="text-2xl font-bold text-foreground">{tb.screening.review}</h1>
        <p className="text-sm text-muted-foreground mt-1">{tb.screening.reviewSubtitle}</p>
      </div>

      {queue.isLoading ? (
        <div className="space-y-3">{[0, 1].map((i) => <Skeleton key={i} className="h-40 w-full" />)}</div>
      ) : queue.isError ? (
        <p className="text-sm text-destructive">{tb.common.error}</p>
      ) : !queue.data || queue.data.length === 0 ? (
        <Card>
          <CardContent className="py-10 text-center text-sm text-muted-foreground">
            <ShieldCheck className="mx-auto mb-2 h-8 w-8 text-muted-foreground/50" aria-hidden />
            {tb.screening.queue}: 0
          </CardContent>
        </Card>
      ) : (
        queue.data.map((d) => <ReviewCard key={d.id} donation={d} />)
      )}
    </div>
  );
}

function ReviewCard({ donation }: { donation: BloodDonationListItem }) {
  const { t } = useI18n();
  const tb = t.bloodBank;
  const qc = useQueryClient();
  const [remarks, setRemarks] = useState("");

  const detail = useQuery({
    queryKey: ["blood-bank", "donation", donation.id],
    queryFn: () => bloodBankApi.getDonation(donation.id),
  });

  const invalidate = () => {
    qc.invalidateQueries({ queryKey: ["blood-bank", "screening-queue"] });
    qc.invalidateQueries({ queryKey: ["blood-bank", "donation", donation.id] });
    qc.invalidateQueries({ queryKey: ["blood-bank", "metrics"] });
    qc.invalidateQueries({ queryKey: ["blood-bank", "donations"] });
  };

  const review = useMutation({
    mutationFn: (action: "accept" | "reject") =>
      bloodBankApi.reviewScreening(donation.id, { action, remarks: remarks.trim() || undefined }),
    onSuccess: (_data, action) => {
      toast({ title: action === "accept" ? tb.screening.accepted : tb.screening.rejected });
      invalidate();
    },
    onError: (e: unknown) =>
      toast({ title: tb.common.error, description: (e as ApiError)?.message, variant: "destructive" }),
  });

  const s = detail.data?.screening;
  const hasReactive = s ? MARKERS.some((mk) => s[mk] === "reactive") : false;
  const markerLabel = (mk: string) => (tb.screening as Record<string, string>)[mk] ?? mk;
  const resultLabel = (r: string) => (tb.markers as Record<string, string>)[r] ?? r;

  return (
    <Card className={hasReactive ? "border-rose-500/40" : undefined}>
      <CardHeader>
        <CardTitle className="flex items-center justify-between gap-2 text-base">
          <Link href={`/blood-bank/donations/${donation.id}`} className="hover:underline">
            {donation.donation_code}
          </Link>
          <span className="flex items-center gap-2 text-sm font-normal text-muted-foreground">
            {donation.donor_name}
            {donation.blood_group && <Badge variant="destructive">{donation.blood_group}</Badge>}
          </span>
        </CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        {detail.isLoading || !s ? (
          <Skeleton className="h-16 w-full" />
        ) : (
          <>
            <div className="flex flex-wrap gap-2">
              {s.abo_group && (
                <Badge variant="outline">{tb.screening.abo}: {s.abo_group}</Badge>
              )}
              {MARKERS.map((mk) => (
                <Badge key={mk} variant={markerVariant(s[mk])}>
                  {markerLabel(mk)}: {resultLabel(s[mk])}
                </Badge>
              ))}
            </div>

            {hasReactive && (
              <p className="flex items-center gap-2 rounded-md bg-rose-500/10 px-3 py-2 text-xs font-medium text-rose-600">
                <AlertTriangle className="h-4 w-4 shrink-0" aria-hidden />
                {tb.screening.reactiveWarning}
              </p>
            )}

            <Input
              value={remarks}
              onChange={(e) => setRemarks(e.target.value)}
              placeholder={tb.screening.remarks}
            />

            <div className="flex justify-end gap-2">
              <Button
                variant="destructive"
                disabled={review.isPending}
                onClick={() => review.mutate("reject")}
              >
                {tb.screening.reject}
              </Button>
              <Button
                disabled={hasReactive || review.isPending}
                onClick={() => review.mutate("accept")}
              >
                {tb.screening.accept}
              </Button>
            </div>
          </>
        )}
      </CardContent>
    </Card>
  );
}
