"use client";

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { notificationsApi, type NotificationItem } from "@/lib/api";
import { useToast } from "@/lib/hooks/useToast";
import { useI18n } from "@/lib/hooks/useI18n";
import { PortalEmptyState } from "@/components/patient/PortalEmptyState";
import { PortalPageHero } from "@/components/patient/PortalPageHero";
import { useAppStore } from "@/lib/store";
import { useRequireAuth } from "@/lib/hooks/useRequireAuth";
import { Card, CardContent } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import {
  Bell,
  CalendarCheck,
  TestTube2,
  Pill,
  Receipt,
  MessageSquare,
  CheckCheck,
  ExternalLink,
} from "lucide-react";
import { useRouter } from "next/navigation";

function formatRelativeTime(dateStr: string) {
  const diff = Date.now() - new Date(dateStr).getTime();
  const mins = Math.floor(diff / 60000);
  if (mins < 60) return `${mins}m ago`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours}h ago`;
  const days = Math.floor(hours / 24);
  if (days < 7) return `${days}d ago`;
  return new Date(dateStr).toLocaleDateString("en-IN", { day: "numeric", month: "short" });
}

function eventIcon(eventType: string) {
  switch (eventType) {
    case "appointment_confirmed":
    case "appointment_reminder":
    case "appointment_cancelled":
      return <CalendarCheck className="h-5 w-5 text-blue-600" />;
    case "lab_report_released":
    case "critical_lab_value":
      return <TestTube2 className="h-5 w-5 text-purple-600" />;
    case "prescription_ready":
    case "refill_approved":
    case "refill_rejected":
      return <Pill className="h-5 w-5 text-green-600" />;
    case "invoice_generated":
    case "payment_recorded":
      return <Receipt className="h-5 w-5 text-orange-600" />;
    default:
      return <MessageSquare className="h-5 w-5 text-gray-600" />;
  }
}

function eventBgColor(eventType: string) {
  switch (eventType) {
    case "appointment_confirmed":
    case "appointment_reminder":
    case "appointment_cancelled":
      return "bg-blue-100";
    case "lab_report_released":
    case "critical_lab_value":
      return "bg-purple-100";
    case "prescription_ready":
    case "refill_approved":
    case "refill_rejected":
      return "bg-green-100";
    case "invoice_generated":
    case "payment_recorded":
      return "bg-orange-100";
    default:
      return "bg-gray-100";
  }
}

export default function NotificationsPage() {
  useRequireAuth();
  const store = useAppStore();
  const queryClient = useQueryClient();
  const router = useRouter();

  const userId = store.patientId;

  const { data, isLoading } = useQuery({
    queryKey: ["notifications", userId],
    queryFn: () => notificationsApi.list(userId!),
    enabled: !!userId,
    refetchInterval: 30000,
  });

  const { t } = useI18n();
  const { toast } = useToast();
  // Single-notification read is intentionally silent (clicking the card is
  // implicit acknowledgement — a toast on every click would be noisy).
  const markRead = useMutation({
    mutationFn: (notifId: string) => notificationsApi.markRead(notifId, userId!),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ["notifications"] }),
  });

  // "Mark all as read" is an explicit user action — confirm it.
  const markAllRead = useMutation({
    mutationFn: () => notificationsApi.markAllRead(userId!),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ["notifications"] });
      toast({ title: t.portal.toasts.allNotifsRead });
    },
    onError: () => {
      toast({ title: t.portal.toasts.markAllFailed, variant: "destructive" });
    },
  });

  const notifications = data?.notifications ?? [];
  const unreadCount = data?.unread_count ?? 0;

  return (
    <div className="space-y-6">
      <PortalPageHero
        title="Notifications"
        subtitle={
          unreadCount > 0
            ? `${unreadCount} unread — stay on top of your care`
            : "All caught up — no new updates"
        }
        live
        actions={unreadCount > 0 ? (
          <Button
            variant="outline"
            size="sm"
            onClick={() => markAllRead.mutate()}
            disabled={markAllRead.isPending}
            className="gap-2"
          >
            <CheckCheck className="h-4 w-4" />
            Mark all read
          </Button>
        ) : undefined}
      />

      {isLoading ? (
        <div className="space-y-3">
          {[1, 2, 3, 4, 5].map((i) => <Skeleton key={i} className="h-20 rounded-lg" />)}
        </div>
      ) : notifications.length === 0 ? (
        <PortalEmptyState
          icon={Bell}
          title={t.portal.empty.notifsTitle}
          description={t.portal.empty.notifsDesc}
          iconColor="text-blue-600"
        />
      ) : (
        <div className="space-y-2">
          {notifications.map((notif: NotificationItem, idx) => {
            const isUnread = !notif.read_at;
            return (
              <Card
                key={notif.id}
                className={`cursor-pointer transition-all duration-300 hover:-translate-y-0.5 hover:shadow-lg hover:shadow-blue-500/5 animate-in fade-in slide-in-from-bottom-3 duration-500 ${isUnread ? "border-l-4 border-l-blue-500 bg-blue-500/5 hover:shadow-blue-500/10" : ""}`}
                style={{ animationDelay: `${40 * idx}ms` }}
                onClick={() => {
                  if (isUnread) markRead.mutate(notif.id);
                  if (notif.action_url) router.push(notif.action_url);
                }}
              >
                <CardContent className="py-4">
                  <div className="flex items-start gap-3">
                    <div className={`rounded-full p-2 ${eventBgColor(notif.event_type)}`}>
                      {eventIcon(notif.event_type)}
                    </div>
                    <div className="flex-1 min-w-0">
                      <div className="flex items-center justify-between gap-2">
                        <h3 className={`font-medium truncate ${isUnread ? "text-foreground" : "text-muted-foreground"}`}>
                          {notif.title_en}
                        </h3>
                        <div className="flex items-center gap-2 shrink-0">
                          <span className="text-xs text-muted-foreground">
                            {formatRelativeTime(notif.created_at)}
                          </span>
                          {isUnread && (
                            <span className="h-2 w-2 rounded-full bg-primary" />
                          )}
                        </div>
                      </div>
                      <p className="text-sm text-muted-foreground mt-0.5 line-clamp-2">
                        {notif.message_en}
                      </p>
                      {notif.action_url && (
                        <span className="inline-flex items-center gap-1 text-xs text-primary mt-1">
                          <ExternalLink className="h-3 w-3" /> View details
                        </span>
                      )}
                    </div>
                  </div>
                </CardContent>
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}
