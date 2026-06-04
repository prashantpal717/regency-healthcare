"use client";

/**
 * Home collections (L3-C) — phlebotomy worklist of scheduled home draws.
 *
 * Polls the pending home-collection orders (status `ordered`,
 * collection_type `home`), soonest slot first, each linking into the order
 * workspace where the phlebotomist confirms collection.
 */

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { Home, ChevronRight } from "lucide-react";

import { Badge } from "@/components/ui/badge";
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { useI18n } from "@/lib/hooks/useI18n";
import { labApi } from "@/lib/api";
import { formatDateTime } from "@/lib/utils/format";
import { priorityVariant } from "@/lib/lab/labStatus";

export default function LabHomeCollectionsPage() {
  const { t } = useI18n();
  const h = t.lab.home;

  const orders = useQuery({
    queryKey: ["lab", "home-collections"],
    queryFn: () => labApi.homeCollections(),
    refetchInterval: 10000,
  });

  const priorityLabel = (p: string) => (t.lab.priority as Record<string, string>)[p] ?? p;

  return (
    <div className="space-y-6 max-w-3xl">
      <div>
        <h1 className="text-2xl font-bold text-foreground">{h.title}</h1>
        <p className="text-sm text-muted-foreground mt-1">{h.subtitle}</p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle className="flex items-center gap-2 text-base">
            <Home className="h-4 w-4 text-teal-600" aria-hidden />
            {h.title}
          </CardTitle>
        </CardHeader>
        <CardContent>
          {orders.isLoading ? (
            <div className="space-y-2">{[0, 1].map((i) => <Skeleton key={i} className="h-14 w-full" />)}</div>
          ) : !orders.data || orders.data.length === 0 ? (
            <p className="text-sm text-muted-foreground py-6 text-center">{h.none}</p>
          ) : (
            <div className="space-y-2">
              {orders.data.map((o) => (
                <Link
                  key={o.id}
                  href={`/lab/collection/${o.id}`}
                  className="flex items-center gap-3 rounded-md border px-3 py-2.5 hover:border-teal-500/40 hover:bg-accent/40 transition-colors"
                >
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2">
                      <span className="text-sm font-medium text-foreground truncate">
                        {o.patient_name ?? "—"}
                      </span>
                      <Badge variant={priorityVariant(o.priority)}>{priorityLabel(o.priority)}</Badge>
                    </div>
                    <p className="text-xs text-muted-foreground truncate">
                      {o.home_address ?? "—"}
                      {o.scheduled_at && ` · ${h.scheduled}: ${formatDateTime(o.scheduled_at)}`}
                    </p>
                  </div>
                  <ChevronRight className="h-4 w-4 text-muted-foreground shrink-0" aria-hidden />
                </Link>
              ))}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  );
}
