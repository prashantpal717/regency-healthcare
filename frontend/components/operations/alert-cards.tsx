"use client";

/**
 * Alert cards for the Operations Command Centre.
 *
 * - `<AlertPreviewItem>` — compact, read-only row for the home-page panel.
 * - `<AlertActionCard>` — full action-centre card with the lifecycle
 *   (new → acknowledged → resolved), assignment, and the HITL gate for AI
 *   recommendations.
 *
 * HITL contract:
 * - The AI recommendation block is advisory text only. Nothing is applied
 *   until an operator presses Accept — the card only reports the decision
 *   upward via `onDecide`; persistence happens in the caller's mutation.
 *
 * @module
 */

import { CheckCircle, Sparkles, UserCog } from "lucide-react";
import { useI18n } from "@/lib/hooks/useI18n";
import type { OpsAlertAction, OpsAlertDetail, OpsRecommendationDecision } from "@/lib/api";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";
import { SEVERITY_STYLES } from "./shared";

/** Compact severity-tinted row used on the command-centre home page. */
export function AlertPreviewItem({ alert }: { alert: OpsAlertDetail }) {
  const { t } = useI18n();
  const palette = SEVERITY_STYLES[alert.severity];
  return (
    <div className={cn(
      "rounded-xl border px-4 py-3 transition-all hover:shadow-sm",
      palette.bg, palette.border
    )}>
      <div className="flex gap-3">
        <span className={cn("mt-1.5 h-2 w-2 rounded-full shrink-0", palette.dot)} aria-hidden />
        <div className="min-w-0 flex-1">
          <div className="flex items-center justify-between gap-2">
            {alert.title && (
              <p className={cn("font-semibold text-sm", palette.title)}>{alert.title}</p>
            )}
            {alert.status && alert.status !== "new" && (
              <span className="text-[10px] font-semibold uppercase tracking-wide rounded-full bg-background/70 border px-2 py-0.5 text-muted-foreground shrink-0">
                {t.operations.alertCentre.status[alert.status]}
              </span>
            )}
          </div>
          <p className="text-xs text-muted-foreground leading-relaxed mt-1">
            {alert.message}
          </p>
        </div>
      </div>
    </div>
  );
}

/** Full lifecycle card for `/operations/alerts`. */
export function AlertActionCard({
  alert, busy = false, onAction, onDecide,
}: {
  alert: OpsAlertDetail;
  /** Disables all buttons while a mutation for this alert is in flight. */
  busy?: boolean;
  onAction: (id: string, action: OpsAlertAction) => void;
  onDecide: (id: string, decision: OpsRecommendationDecision) => void;
}) {
  const { t } = useI18n();
  const c = t.operations.alertCentre;
  const palette = SEVERITY_STYLES[alert.severity];
  const status = alert.status ?? "new";
  const resolved = status === "resolved";

  function handleAcknowledge() { onAction(alert.id, "acknowledge"); }
  function handleAssign() { onAction(alert.id, "assign"); }
  function handleResolve() { onAction(alert.id, "resolve"); }
  function handleAccept() { onDecide(alert.id, "accepted"); }
  function handleDismiss() { onDecide(alert.id, "dismissed"); }

  return (
    <div className={cn(
      "rounded-xl border p-4 sm:p-5 transition-all",
      resolved ? "bg-muted/30 border-border opacity-80" : cn(palette.bg, palette.border)
    )}>
      {/* Header row: severity + title + status chip */}
      <div className="flex items-start justify-between gap-3">
        <div className="flex gap-3 min-w-0">
          <span className={cn("mt-1.5 h-2.5 w-2.5 rounded-full shrink-0", palette.dot)} aria-hidden />
          <div className="min-w-0">
            <p className={cn("font-semibold text-sm", resolved ? "text-muted-foreground" : palette.title)}>
              {alert.title}
            </p>
            <p className="text-xs text-muted-foreground leading-relaxed mt-1">{alert.message}</p>
          </div>
        </div>
        <span className={cn(
          "text-[10px] font-semibold uppercase tracking-wide rounded-full px-2.5 py-1 shrink-0",
          resolved ? "bg-emerald-100 text-emerald-700" : "bg-background/70 border text-muted-foreground"
        )}>
          {c.status[status]}
        </span>
      </div>

      {/* Meta chips */}
      <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground pl-5">
        {alert.department && <span>{c.department}: <span className="font-medium text-foreground">{alert.department}</span></span>}
        {alert.assigned_to && (
          <span className="inline-flex items-center gap-1">
            <UserCog className="h-3 w-3" aria-hidden />
            {c.assignedTo}: <span className="font-medium text-foreground">{alert.assigned_to}</span>
          </span>
        )}
        {resolved && alert.resolved_at && (
          <span className="inline-flex items-center gap-1">
            <CheckCircle className="h-3 w-3 text-emerald-600" aria-hidden />
            {c.resolvedAt}: {new Date(alert.resolved_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })}
          </span>
        )}
      </div>

      {alert.action_required && !resolved && (
        <p className="mt-2 pl-5 text-xs">
          <span className="font-semibold">{c.actionRequired}:</span>{" "}
          <span className="text-muted-foreground">{alert.action_required}</span>
        </p>
      )}

      {/* AI recommendation — HITL gated */}
      {alert.recommendation && !resolved && (
        <div className="mt-3 ml-5 rounded-lg border border-primary/20 bg-primary/5 p-3">
          <p className="text-[11px] font-semibold tracking-wider uppercase text-primary flex items-center gap-1.5">
            <Sparkles className="h-3.5 w-3.5" aria-hidden />
            {c.aiRecommendation}
          </p>
          <p className="text-xs text-foreground/90 leading-relaxed mt-1.5">{alert.recommendation}</p>
          <p className="text-[10px] text-muted-foreground mt-1.5">{c.aiDisclaimer}</p>
          <div className="mt-2.5 flex items-center gap-2">
            {alert.recommendation_decision ? (
              <span className={cn(
                "text-xs font-semibold",
                alert.recommendation_decision === "accepted" ? "text-emerald-700" : "text-muted-foreground"
              )}>
                {alert.recommendation_decision === "accepted" ? c.accepted : c.dismissed}
              </span>
            ) : (
              <>
                <Button size="sm" onClick={handleAccept} disabled={busy}>
                  {c.accept}
                </Button>
                <Button size="sm" variant="ghost" onClick={handleDismiss} disabled={busy}>
                  {c.dismiss}
                </Button>
              </>
            )}
          </div>
        </div>
      )}

      {/* Lifecycle actions */}
      {!resolved && (
        <div className="mt-4 pl-5 flex flex-wrap items-center gap-2">
          {status === "new" && (
            <Button size="sm" variant="outline" onClick={handleAcknowledge} disabled={busy}>
              {c.acknowledge}
            </Button>
          )}
          {!alert.assigned_to && (
            <Button size="sm" variant="outline" onClick={handleAssign} disabled={busy}>
              {c.assign}
            </Button>
          )}
          <Button size="sm" variant="outline"
                  className="text-emerald-700 border-emerald-200 hover:bg-emerald-50"
                  onClick={handleResolve} disabled={busy}>
            {c.resolve}
          </Button>
        </div>
      )}
    </div>
  );
}
