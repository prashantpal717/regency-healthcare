"use client";

/**
 * ESS notification bell (HR programme P3.S5).
 *
 * Drops into the employee-shell header. Polls the JWT-resolved
 * `/api/employee/me/notifications` endpoint every 30 s, shows an unread badge,
 * and opens a popover listing the most-recent HR alerts + workflow events
 * (licence expiry, credentialing due, CME shortfall, leave decided, payslip
 * ready). Bilingual — renders the `_hi` strings when the UI is in Hindi.
 */

import { useEffect, useRef, useState } from "react";
import Link from "next/link";
import { Bell, CheckCheck, X } from "lucide-react";
import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { employeeApi, type NotificationItem } from "@/lib/api";
import { useI18n } from "@/lib/hooks/useI18n";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

function relativeTime(iso: string): string {
  const m = Math.floor((Date.now() - new Date(iso).getTime()) / 60_000);
  if (m < 1) return "just now";
  if (m < 60) return `${m}m ago`;
  const h = Math.floor(m / 60);
  if (h < 24) return `${h}h ago`;
  return `${Math.floor(h / 24)}d ago`;
}

export function EmployeeNotificationBell() {
  const { t, isHindi } = useI18n();
  const n = t.employee.notifications;
  const qc = useQueryClient();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  const { data } = useQuery({
    queryKey: ["employee", "notifications"],
    queryFn: employeeApi.notifications,
    refetchInterval: 30_000,
    staleTime: 25_000,
  });

  const invalidate = () => qc.invalidateQueries({ queryKey: ["employee", "notifications"] });
  const markRead = useMutation({
    mutationFn: (id: string) => employeeApi.markNotificationRead(id),
    onSuccess: invalidate,
  });
  const markAll = useMutation({
    mutationFn: () => employeeApi.markAllNotificationsRead(),
    onSuccess: invalidate,
  });

  // Close on outside click / Escape.
  useEffect(() => {
    if (!open) return;
    const onClick = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => e.key === "Escape" && setOpen(false);
    document.addEventListener("mousedown", onClick);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onClick);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  const items: NotificationItem[] = data?.notifications ?? [];
  const unread = data?.unread_count ?? 0;
  const badge = unread > 99 ? "99+" : String(unread);
  const title = (i: NotificationItem) => (isHindi && i.title_hi ? i.title_hi : i.title_en);
  const message = (i: NotificationItem) => (isHindi && i.message_hi ? i.message_hi : i.message_en);

  return (
    <div ref={ref} className="relative">
      <Button
        variant="ghost"
        size="icon"
        className="relative"
        aria-label={unread > 0 ? `${n.ariaLabel} — ${badge} ${n.unread}` : n.ariaLabel}
        aria-expanded={open}
        aria-haspopup="true"
        onClick={() => setOpen((v) => !v)}
      >
        <Bell className="h-4 w-4" aria-hidden />
        {unread > 0 && (
          <span
            aria-hidden
            className="absolute -top-0.5 -right-0.5 flex items-center justify-center h-4 min-w-[1rem] rounded-full bg-red-500 text-white text-[9px] font-bold px-0.5 ring-2 ring-background"
          >
            {badge}
          </span>
        )}
      </Button>

      {open && (
        <div
          role="dialog"
          aria-label={n.panelLabel}
          className="absolute right-0 top-full mt-2 z-50 w-80 sm:w-96 rounded-xl border bg-popover shadow-lg divide-y divide-border overflow-hidden"
        >
          <div className="flex items-center justify-between px-4 py-3">
            <p className="text-sm font-semibold">
              {n.title}
              {unread > 0 && (
                <span className="ml-2 rounded-full bg-red-100 text-red-700 text-[10px] font-bold px-2 py-0.5">
                  {badge} {n.unread}
                </span>
              )}
            </p>
            <div className="flex items-center gap-1">
              {unread > 0 && (
                <Button
                  variant="ghost"
                  size="sm"
                  className="h-7 text-xs text-muted-foreground hover:text-foreground"
                  onClick={() => markAll.mutate()}
                  disabled={markAll.isPending}
                >
                  <CheckCheck className="h-3.5 w-3.5 mr-1" aria-hidden />
                  {n.markAllRead}
                </Button>
              )}
              <Button variant="ghost" size="icon" className="h-7 w-7" onClick={() => setOpen(false)} aria-label={t.common.close}>
                <X className="h-3.5 w-3.5" aria-hidden />
              </Button>
            </div>
          </div>

          <div className="max-h-[400px] overflow-y-auto" aria-live="polite">
            {items.length === 0 ? (
              <div className="flex flex-col items-center justify-center py-10 text-center px-4">
                <Bell className="h-8 w-8 text-muted-foreground/30 mb-2" aria-hidden />
                <p className="text-sm text-muted-foreground">{n.empty}</p>
              </div>
            ) : (
              items.slice(0, 10).map((i) => {
                const row = (
                  <div
                    className={cn(
                      "flex items-start gap-3 px-4 py-3 transition-colors hover:bg-accent/60",
                      !i.read_at ? "bg-muted/40" : "bg-background",
                    )}
                  >
                    <div className="flex-1 min-w-0">
                      <p className={cn("text-sm leading-snug", !i.read_at ? "font-semibold text-foreground" : "text-muted-foreground")}>
                        {title(i)}
                      </p>
                      <p className="text-xs text-muted-foreground mt-0.5 line-clamp-2">{message(i)}</p>
                      <p className="text-[10px] text-muted-foreground/60 mt-1">{relativeTime(i.created_at)}</p>
                    </div>
                    {!i.read_at && (
                      <div className="shrink-0 flex flex-col items-end gap-1.5 mt-0.5">
                        <span aria-hidden className="h-2 w-2 rounded-full bg-blue-500" />
                        <button
                          onClick={(e) => { e.stopPropagation(); markRead.mutate(i.id); }}
                          aria-label={n.markRead}
                          className="text-[10px] text-muted-foreground hover:text-foreground underline underline-offset-2"
                        >
                          {n.dismiss}
                        </button>
                      </div>
                    )}
                  </div>
                );
                return i.action_url ? (
                  <Link
                    key={i.id}
                    href={i.action_url}
                    onClick={() => { setOpen(false); if (!i.read_at) markRead.mutate(i.id); }}
                    className="block focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    {row}
                  </Link>
                ) : (
                  <div key={i.id}>{row}</div>
                );
              })
            )}
          </div>
        </div>
      )}
    </div>
  );
}
