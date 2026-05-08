"use client";

import { useQuery } from "@tanstack/react-query";
import { User, Phone, Calendar, Droplets, Heart } from "lucide-react";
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
      <Icon className="h-4 w-4 text-muted-foreground mt-0.5 shrink-0" aria-hidden />
      <div>
        <p className="text-xs text-muted-foreground">{label}</p>
        <p className="text-sm font-medium mt-0.5">{value ?? "—"}</p>
      </div>
    </div>
  );
}

export default function ProfilePage() {
  const { t } = useI18n();
  const { isAuthenticated } = useRequireAuth();
  const mobile = useAppStore((s) => s.mobile);

  const { data, isLoading } = useQuery({
    queryKey: ["portal", "dashboard"],
    queryFn: portalApi.dashboard,
    enabled: isAuthenticated,
  });

  if (!isAuthenticated) return null;

  const patient = data?.patient;

  return (
    <div className="space-y-6 max-w-xl">
      <h1 className="text-2xl font-bold">{t.portal.profile}</h1>

      {isLoading ? (
        <Skeleton className="h-72 rounded-xl" />
      ) : (
        <>
          <Card>
            <CardHeader className="pb-3">
              <div className="flex items-center gap-4">
                <div className="h-16 w-16 rounded-full bg-primary/10 flex items-center justify-center">
                  <User className="h-8 w-8 text-primary" aria-hidden />
                </div>
                <div>
                  <CardTitle>{patient?.name ?? "—"}</CardTitle>
                  {patient?.health_score != null && (
                    <Badge variant="success" className="mt-1">
                      <Heart className="h-3 w-3 mr-1" aria-hidden />
                      {t.portal.healthScore}: {patient.health_score}/100
                    </Badge>
                  )}
                </div>
              </div>
            </CardHeader>
            <CardContent>
              <ProfileField
                label={t.common.phone}
                value={mobile ? `+91 ${mobile}` : undefined}
                icon={Phone}
              />
              <ProfileField
                label="Date of Birth"
                value={patient?.dob ? formatDate(patient.dob) : undefined}
                icon={Calendar}
              />
              <ProfileField
                label="Gender"
                value={patient?.gender
                  ? patient.gender.charAt(0).toUpperCase() + patient.gender.slice(1)
                  : undefined}
                icon={User}
              />
              <ProfileField
                label="Blood Group"
                value={patient?.blood_group}
                icon={Droplets}
              />
            </CardContent>
          </Card>

          {patient?.ai_summary && (
            <Card>
              <CardHeader className="pb-3">
                <CardTitle className="text-base">{t.portal.aiSummary}</CardTitle>
              </CardHeader>
              <CardContent>
                <p className="text-sm text-muted-foreground leading-relaxed">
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
