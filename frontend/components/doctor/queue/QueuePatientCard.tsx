"use client";

import Link from "next/link";
import { ArrowRight, Clock, Siren, User } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { Card, CardContent } from "@/components/ui/card";
import { cn } from "@/lib/utils";
import type { QueueAppointment, QueueStatus } from "@/lib/api";
import { StatusDropdown } from "./StatusDropdown";

interface QueuePatientCardProps {
  appointment: QueueAppointment;
  onChangeStatus: (id: string, next: QueueStatus) => void;
  isUpdating?: boolean;
}

function formatScheduledTime(iso: string): string {
  const d = new Date(iso);
  return d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", hour12: true });
}

const GENDER_LABEL: Record<QueueAppointment["patient_gender"], string> = {
  M: "M", F: "F", O: "—",
};

export function QueuePatientCard({ appointment, onChangeStatus, isUpdating }: QueuePatientCardProps) {
  const { t } = useI18n();
  const a = appointment;

  const ageGender = t.doctor.queue.ageGenderFmt
    .replace("{age}", a.patient_age > 0 ? String(a.patient_age) : "—")
    .replace("{gender}", GENDER_LABEL[a.patient_gender]);

  const tokenLabel = a.is_emergency ? t.doctor.queue.emergencyToken : `#${a.token}`;

  const waitingNote =
    a.status === "WAITING" && a.wait_minutes > 0
      ? t.doctor.queue.minutesAgo.replace("{n}", String(a.wait_minutes))
      : a.status === "ARRIVED" && a.wait_minutes > 0
      ? t.doctor.queue.sinceArrived.replace("{n}", String(a.wait_minutes))
      : null;

  return (
    <Card
      className={cn(
        "transition-all hover:shadow-md hover:-translate-y-0.5",
        a.is_emergency && "ring-1 ring-rose-500/40 bg-rose-50/40",
        a.status === "DONE" && "opacity-60"
      )}
    >
      <CardContent className="p-4 sm:p-5 space-y-3">
        {/* Token + emergency chip */}
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 min-w-0">
            <span
              className={cn(
                "inline-flex items-center justify-center min-w-[2.5rem] h-6 px-2 rounded-md text-xs font-bold tabular-nums",
                a.is_emergency
                  ? "bg-rose-600 text-white"
                  : "bg-emerald-500/10 text-emerald-700"
              )}
            >
              {a.is_emergency && <Siren className="h-3 w-3 mr-1" aria-hidden />}
              {tokenLabel}
            </span>
            <span className="text-[11px] text-muted-foreground tabular-nums">
              {formatScheduledTime(a.scheduled_at)}
            </span>
          </div>
          <StatusDropdown
            value={a.status}
            onChange={(next) => onChangeStatus(a.id, next)}
            disabled={isUpdating}
          />
        </div>

        {/* Patient line */}
        <div className="flex items-start gap-2.5 min-w-0">
          <div className="h-8 w-8 rounded-full bg-muted flex items-center justify-center shrink-0 mt-0.5">
            <User className="h-4 w-4 text-muted-foreground" aria-hidden />
          </div>
          <div className="min-w-0 flex-1">
            <p className="font-semibold text-sm truncate">{a.patient_name}</p>
            <p className="text-[11px] text-muted-foreground">{ageGender}</p>
          </div>
        </div>

        {/* Complaint */}
        <p className="text-xs text-muted-foreground leading-relaxed line-clamp-2">
          {a.chief_complaint}
        </p>

        {/* Emergency reason */}
        {a.is_emergency && a.emergency_reason && (
          <p className="text-[11px] text-rose-700 bg-rose-100/70 rounded-md px-2 py-1.5 leading-snug">
            <span className="font-semibold">Reason: </span>{a.emergency_reason}
          </p>
        )}

        {/* Footer: waiting time + open link */}
        <div className="flex items-center justify-between gap-2 pt-1">
          {waitingNote ? (
            <span className="inline-flex items-center gap-1 text-[11px] text-amber-700">
              <Clock className="h-3 w-3" aria-hidden />
              {waitingNote}
            </span>
          ) : (
            <span />
          )}
          <Link
            href={`/doctor/patients/${a.patient_id}`}
            className="inline-flex items-center gap-1 text-xs font-medium text-emerald-700 hover:text-emerald-800"
          >
            {t.doctor.queue.openCanvas}
            <ArrowRight className="h-3.5 w-3.5" aria-hidden />
          </Link>
        </div>
      </CardContent>
    </Card>
  );
}
