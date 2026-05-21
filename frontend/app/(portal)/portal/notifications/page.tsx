"use client";

import { useQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { notificationsApi, type NotificationItem } from "@/lib/api";
import { useToast } from "@/lib/hooks/useToast";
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
      toast({ title: "All notifications marked as read" });
    },
    onError: () => {
      toast({ title: "Could not mark all as read", variant: "destructive" });
    },
  });

  const notifications = data?.notifications ?? [];
  const unreadCount = data?.unread_count ?? 0;

  return (
    <div className="space-y-6">
      <div className="flex items-start justify-between gap-4 flex-wrap">
        <div>
          <p className="text-[11px] font-semibold tracking-[0.15em] uppercase text-blue-600/80 mb-1">
            PATIENT PORTAL
          </p>
          <h1 className="text-2xl sm:text-3xl font-bold tracking-tight">Notifications</h1>
          <p className="text-sm text-muted-foreground mt-1">
            {unreadCount > 0
              ? `${unreadCount} unread — stay on top of your care`
              : "All caught up — no new updates"}
          </p>
        </div>
        {unreadCount > 0 && (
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
        )}
      </div>

      {isLoading ? (
        <div className="space-y-3">
          {[1, 2, 3, 4, 5].map((i) => <Skeleton key={i} className="h-20 rounded-lg" />)}
        </div>
      ) : notifications.length === 0 ? (
        <Card>
          <CardContent className="py-12 text-center">
            <Bell className="h-12 w-12 mx-auto text-muted-foreground/50 mb-3" />
            <p className="text-muted-foreground">No notifications yet</p>
          </CardContent>
        </Card>
      ) : (
        <div className="space-y-2">
          {notifications.map((notif: NotificationItem) => {
            const isUnread = !notif.read_at;
            return (
              <Card
                key={notif.id}
                className={`cursor-pointer transition-all hover:shadow-md ${isUnread ? "border-l-4 border-l-primary bg-primary/5" : ""}`}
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
