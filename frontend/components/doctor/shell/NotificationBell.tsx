/**
 * Doctor-portal notification bell — Phase 5 implementation.
 *
 * Shows a badge with the unread count (capped at 99+), opens a popover
 * dropdown listing the 10 most-recent notifications, and allows the
 * doctor to mark individual notifications read or dismiss all at once.
 *
 * Polling strategy:
 *   React Query `refetchInterval: 30_000` (30 s) keeps the unread count
 *   fresh without SSE infra. The bell still highlights immediately when
 *   the doctor receives a new notification on the next poll cycle.
 *
 * Notification types rendered:
 *   - COUNTERSIGN_NEEDED  → orange ring, links to the note in canvas
 *   - QUEUE_ARRIVAL       → blue ring, links to the queue page
 *   - DISCHARGE_PENDING   → amber ring, links to the IPD admission
 *
 * Accessibility:
 *   - `aria-live="polite"` region inside the popover announces changes.
 *   - `aria-label` on the bell includes the unread count.
 *   - Each notification row has a "Mark read" action for keyboard users.
 */

"use client";

import { useRef, useState, useEffect } from "react";
import { Bell, CheckCheck, FileSignature, UserCheck, BedDouble, X } from "lucide-react";
import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";

import { doctorApi, type DoctorNotification, type DoctorNotificationType } from "@/lib/api";
import { useI18n } from "@/lib/hooks/useI18n";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

// ── helpers ───────────────────────────────────────────────────────────────────

function typeIcon(type: DoctorNotificationType) {
  switch (type) {
    case "COUNTERSIGN_NEEDED":  return FileSignature;
    case "QUEUE_ARRIVAL":       return UserCheck;
    case "DISCHARGE_PENDING":   return BedDouble;
  }
}

function typeRing(type: DoctorNotificationType) {
  switch (type) {
    case "COUNTERSIGN_NEEDED":  return "ring-orange-400/50 bg-orange-50 dark:bg-orange-900/20";
    case "QUEUE_ARRIVAL":       return "ring-blue-400/50 bg-blue-50 dark:bg-blue-900/20";
    case "DISCHARGE_PENDING":   return "ring-amber-400/50 bg-amber-50 dark:bg-amber-900/20";
  }
}

function typeIconColor(type: DoctorNotificationType) {
  switch (type) {
    case "COUNTERSIGN_NEEDED":  return "text-orange-600";
    case "QUEUE_ARRIVAL":       return "text-blue-600";
    case "DISCHARGE_PENDING":   return "text-amber-600";
  }
}

function relativeTime(iso: string): string {
  const diff = Date.now() - new Date(iso).getTime();
  const m = Math.floor(diff / 60_000);
  if (m < 1)  return "just now";
  if (m < 60) return `${m}m ago`;
  const h = Math.floor(m / 60);
  if (h < 24) return `${h}h ago`;
  return `${Math.floor(h / 24)}d ago`;
}

// ── component ─────────────────────────────────────────────────────────────────

export function NotificationBell() {
  const { t } = useI18n();
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const containerRef = useRef<HTMLDivElement>(null);

  // Poll every 30 seconds
  const { data: notifications = [] } = useQuery({
    queryKey: ["doctor", "notifications"],
    queryFn: doctorApi.listNotifications,
    refetchInterval: 30_000,
    staleTime: 25_000,
  });

  const unread = notifications.filter((n) => !n.is_read).length;
  const displayCount = unread > 99 ? "99+" : String(unread);

  // Mark single notification read
  const markReadMutation = useMutation({
    mutationFn: (id: string) => doctorApi.markNotificationRead(id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["doctor", "notifications"] }),
  });

  // Mark all read
  const markAllMutation = useMutation({
    mutationFn: () => doctorApi.markAllNotificationsRead(),
    onSuccess: () => qc.invalidateQueries({ queryKey: ["doctor", "notifications"] }),
  });

  // Close on outside click
  useEffect(() => {
    if (!open) return;
    function handleClick(e: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    }
    document.addEventListener("mousedown", handleClick);
    return () => document.removeEventListener("mousedown", handleClick);
  }, [open]);

  // Close on Escape
  useEffect(() => {
    if (!open) return;
    function handleKey(e: KeyboardEvent) {
      if (e.key === "Escape") setOpen(false);
    }
    document.addEventListener("keydown", handleKey);
    return () => document.removeEventListener("keydown", handleKey);
  }, [open]);

  const sorted = [...notifications].sort(
    (a, b) => new Date(b.created_at).getTime() - new Date(a.created_at).getTime()
  );
  const recent = sorted.slice(0, 10);

  return (
    <div ref={containerRef} className="relative">
      {/* Bell trigger */}
      <Button
        variant="ghost"
        size="icon"
        className="relative"
        aria-label={
          unread > 0
            ? `${t.doctor.notifications.ariaLabel} — ${displayCount} ${t.doctor.notifications.unread}`
            : t.doctor.notifications.ariaLabel
        }
        aria-expanded={open}
        aria-haspopup="true"
        onClick={() => setOpen((v) => !v)}
      >
        <Bell className="h-4 w-4" aria-hidden />
        {unread > 0 && (
          <span
            aria-hidden
            className={cn(
              "absolute -top-0.5 -right-0.5 flex items-center justify-center",
              "h-4 min-w-[1rem] rounded-full bg-red-500 text-white text-[9px] font-bold px-0.5",
              "ring-2 ring-background"
            )}
          >
            {displayCount}
          </span>
        )}
      </Button>

      {/* Dropdown panel */}
      {open && (
        <div
          className={cn(
            "absolute right-0 top-full mt-2 z-50",
            "w-80 sm:w-96 rounded-xl border bg-popover shadow-lg",
            "divide-y divide-border overflow-hidden"
          )}
          role="dialog"
          aria-label={t.doctor.notifications.panelLabel}
        >
          {/* Header */}
          <div className="flex items-center justify-between px-4 py-3">
            <p className="text-sm font-semibold">
              {t.doctor.notifications.title}
              {unread > 0 && (
                <span className="ml-2 rounded-full bg-red-100 text-red-700 text-[10px] font-bold px-2 py-0.5">
                  {displayCount} {t.doctor.notifications.unread}
                </span>
              )}
            </p>
            <div className="flex items-center gap-1">
              {unread > 0 && (
                <Button
                  variant="ghost"
                  size="sm"
                  className="h-7 text-xs text-muted-foreground hover:text-foreground"
                  onClick={() => markAllMutation.mutate()}
                  disabled={markAllMutation.isPending}
                >
                  <CheckCheck className="h-3.5 w-3.5 mr-1" aria-hidden />
                  {t.doctor.notifications.markAllRead}
                </Button>
              )}
              <Button
                variant="ghost"
                size="icon"
                className="h-7 w-7"
                onClick={() => setOpen(false)}
                aria-label={t.common.close}
              >
                <X className="h-3.5 w-3.5" aria-hidden />
              </Button>
            </div>
          </div>

          {/* List */}
          <div
            className="max-h-[400px] overflow-y-auto"
            aria-live="polite"
            aria-atomic="false"
          >
            {recent.length === 0 ? (
              <div className="flex flex-col items-center justify-center py-10 text-center px-4">
                <Bell className="h-8 w-8 text-muted-foreground/30 mb-2" aria-hidden />
                <p className="text-sm text-muted-foreground">{t.doctor.notifications.empty}</p>
              </div>
            ) : (
              recent.map((notif) => {
                const Icon = typeIcon(notif.type);
                const row = (
                  <div
                    key={notif.id}
                    className={cn(
                      "flex items-start gap-3 px-4 py-3 transition-colors",
                      !notif.is_read ? "bg-muted/40" : "bg-background",
                      "hover:bg-accent/60"
                    )}
                  >
                    {/* Icon bubble */}
                    <div
                      className={cn(
                        "mt-0.5 h-8 w-8 shrink-0 rounded-lg flex items-center justify-center ring-1",
                        typeRing(notif.type)
                      )}
                    >
                      <Icon className={cn("h-4 w-4", typeIconColor(notif.type))} aria-hidden />
                    </div>

                    {/* Content */}
                    <div className="flex-1 min-w-0">
                      <p
                        className={cn(
                          "text-sm leading-snug",
                          !notif.is_read ? "font-semibold text-foreground" : "text-muted-foreground"
                        )}
                      >
                        {notif.title}
                      </p>
                      <p className="text-xs text-muted-foreground mt-0.5 line-clamp-2">
                        {notif.body}
                      </p>
                      <p className="text-[10px] text-muted-foreground/60 mt-1">
                        {relativeTime(notif.created_at)}
                      </p>
                    </div>

                    {/* Unread dot + dismiss */}
                    <div className="shrink-0 flex flex-col items-end gap-1.5 mt-0.5">
                      {!notif.is_read && (
                        <span
                          aria-hidden
                          className="h-2 w-2 rounded-full bg-blue-500"
                        />
                      )}
                      {!notif.is_read && (
                        <button
                          onClick={(e) => { e.stopPropagation(); markReadMutation.mutate(notif.id); }}
                          aria-label={t.doctor.notifications.markRead}
                          className="text-[10px] text-muted-foreground hover:text-foreground underline underline-offset-2"
                        >
                          {t.doctor.notifications.dismiss}
                        </button>
                      )}
                    </div>
                  </div>
                );

                return notif.action_url ? (
                  <Link
                    key={notif.id}
                    href={notif.action_url}
                    onClick={() => { setOpen(false); if (!notif.is_read) markReadMutation.mutate(notif.id); }}
                    className="block focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    {row}
                  </Link>
                ) : (
                  <div key={notif.id}>
                    {row}
                  </div>
                );
              })
            )}
          </div>

          {/* Footer */}
          {notifications.length > 10 && (
            <div className="px-4 py-2 text-center">
              <p className="text-xs text-muted-foreground">
                {t.doctor.notifications.showingRecent.replace("{n}", "10")}
              </p>
            </div>
          )}
        </div>
      )}
    </div>
  );
}
