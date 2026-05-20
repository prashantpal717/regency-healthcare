"use client";

import { useQuery } from "@tanstack/react-query";
import { User, Phone, Calendar, Droplets, Heart, Shield, MapPin, Sparkles } from "lucide-react";
import { useI18n } from "@/lib/hooks/useI18n";
import { useRequireAuth } from "@/lib/hooks/useRequireAuth";
import { useAppStore } from "@/lib/store";
import { portalApi } from "@/lib/api";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Skeleton } from "@/components/ui/skeleton";
import { formatDate } from "@/lib/utils/format";

function ProfileField({ label, value, icon: Icon }: {
  label: string;
  value?: string | null;
  icon: React.ElementType;
}) {
  return (
    <div className="flex items-start gap-3 py-3 border-b last:border-0">
      <div className="h-8 w-8 rounded-full bg-muted/60 flex items-center justify-center shrink-0 mt-0.5">
        <Icon className="h-3.5 w-3.5 text-muted-foreground" aria-hidden />
      </div>
      <div className="min-w-0">
        <p className="text-xs text-muted-foreground">{label}</p>
        <p className="text-sm font-medium mt-0.5 truncate">{value ?? "—"}</p>
      </div>
    </div>
  );
}

function HealthScoreBadge({ score }: { score: number }) {
  const color = score >= 80 ? "text-green-700 bg-green-100 border-green-200"
    : score >= 60 ? "text-amber-700 bg-amber-100 border-amber-200"
    : "text-red-700 bg-red-100 border-red-200";
  const label = score >= 80 ? "Excellent" : score >= 60 ? "Fair" : "Needs Attention";

  return (
    <div className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full border text-xs font-semibold ${color}`}>
      <Heart className="h-3 w-3" aria-hidden />
      {score}/100 · {label}
    </div>
  );
}

export default function ProfilePage() {
  const { t } = useI18n();
  const { isAuthenticated } = useRequireAuth();
  const mobile = useAppStore((s) => s.mobile);
  const displayName = useAppStore((s) => s.displayName);

  const { data, isLoading } = useQuery({
    queryKey: ["portal", "dashboard"],
    queryFn: portalApi.dashboard,
    enabled: isAuthenticated,
  });

  if (!isAuthenticated) return null;

  const patient = data?.patient;
  const initials = (patient?.name ?? displayName ?? "P")
    .split(" ")
    .map((n: string) => n[0])
    .join("")
    .slice(0, 2)
    .toUpperCase();

  return (
    <div className="space-y-6 max-w-2xl">
      {/* Page header */}
      <div>
        <p className="text-[11px] font-semibold tracking-[0.15em] uppercase text-blue-600/80 mb-1">
          PATIENT PORTAL
        </p>
        <h1 className="text-2xl sm:text-3xl font-bold tracking-tight">{t.portal.profile}</h1>
        <p className="text-sm text-muted-foreground mt-1">{t.portal.profileSubtitle}</p>
      </div>

      {isLoading ? (
        <div className="space-y-4">
          <Skeleton className="h-40 rounded-xl" />
          <Skeleton className="h-56 rounded-xl" />
        </div>
      ) : (
        <>
          {/* Avatar + identity card */}
          <Card>
            <CardContent className="pt-6 pb-6">
              <div className="flex flex-col sm:flex-row items-center sm:items-start gap-5">
                {/* Avatar ring */}
                <div className="relative shrink-0">
                  <div className="h-20 w-20 rounded-full bg-gradient-to-br from-blue-500/20 to-blue-600/10 ring-2 ring-blue-500/30 flex items-center justify-center">
                    <span className="text-2xl font-bold text-blue-600">{initials}</span>
                  </div>
                  <div className="absolute -bottom-1 -right-1 h-6 w-6 rounded-full bg-green-500 border-2 border-background flex items-center justify-center">
                    <Shield className="h-3 w-3 text-white" aria-label="Verified" />
                  </div>
                </div>

                {/* Name + score */}
                <div className="flex-1 text-center sm:text-left">
                  <h2 className="text-xl font-bold">{patient?.name ?? displayName ?? "Patient"}</h2>
                  <p className="text-sm text-muted-foreground mt-0.5">
                    {mobile ? `+91 ${mobile}` : "Mobile not on file"}
                  </p>
                  {patient?.health_score != null && (
                    <div className="mt-2">
                      <HealthScoreBadge score={patient.health_score} />
                    </div>
                  )}
                </div>
              </div>
            </CardContent>
          </Card>

          {/* Details card */}
          <Card>
            <CardHeader className="pb-2">
              <CardTitle className="text-base flex items-center gap-2">
                <User className="h-4 w-4 text-blue-600" aria-hidden />
                Personal Information
              </CardTitle>
            </CardHeader>
            <CardContent>
              <ProfileField
                label={t.common.phone}
                value={mobile ? `+91 ${mobile}` : null}
                icon={Phone}
              />
              <ProfileField
                label="Date of Birth"
                value={patient?.dob ? formatDate(patient.dob) : null}
                icon={Calendar}
              />
              <ProfileField
                label="Gender"
                value={patient?.gender
                  ? patient.gender.charAt(0).toUpperCase() + patient.gender.slice(1)
                  : null}
                icon={User}
              />
              <ProfileField
                label="Blood Group"
                value={patient?.blood_group}
                icon={Droplets}
              />
            </CardContent>
          </Card>

          {/* AI health summary */}
          {patient?.ai_summary && (
            <Card className="border-blue-200/60 bg-blue-50/40">
              <CardHeader className="pb-2">
                <CardTitle className="text-base flex items-center gap-2">
                  <Sparkles className="h-4 w-4 text-blue-600" aria-hidden />
                  {t.portal.aiSummary}
                </CardTitle>
              </CardHeader>
              <CardContent>
                <p className="text-sm text-foreground/80 leading-relaxed">
                  {patient.ai_summary}
                </p>
              </CardContent>
            </Card>
          )}
        </>
      )}
    </div>
  );
}
