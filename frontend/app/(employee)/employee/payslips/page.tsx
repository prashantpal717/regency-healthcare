"use client";

/**
 * ESS Payslips — /employee/payslips (HR programme S3).
 *
 * Lists the signed-in employee's payslips from finalised runs; each links to
 * the print-friendly detail. Money is integer paise from the API, rendered
 * with formatINR at the edge.
 */

import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { Receipt, ChevronRight } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { employeeApi } from "@/lib/api";
import { formatINR } from "@/lib/utils/format";
import { Card, CardContent } from "@/components/ui/card";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

const MONTHS = [
  "", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
];

export default function EmployeePayslipsPage() {
  const { t, isHindi } = useI18n();
  const p = t.payroll;
  const { data, isLoading } = useQuery({
    queryKey: ["employee", "me", "payslips"],
    queryFn: () => employeeApi.payslips(),
    retry: false,
  });

  return (
    <div className="max-w-3xl">
      <div className="mb-6">
        <h1 className={cn("text-2xl font-bold tracking-tight", isHindi && "font-hindi")}>{p.payslips}</h1>
        <p className="text-sm text-muted-foreground mt-1">{t.employee.modules.payslips.description}</p>
      </div>

      {isLoading ? (
        <Skeleton className="h-48 w-full rounded-xl" />
      ) : !data || data.length === 0 ? (
        <Card>
          <CardContent className="flex flex-col items-center gap-2 py-12 text-muted-foreground">
            <Receipt className="h-8 w-8" aria-hidden />
            <p className="text-sm">{p.noPayslips}</p>
          </CardContent>
        </Card>
      ) : (
        <div className="space-y-3">
          {data.map((slip) => (
            <Link key={slip.id} href={`/employee/payslips/${slip.id}`} className="block">
              <Card className="transition-all hover:shadow-md hover:-translate-y-0.5">
                <CardContent className="flex items-center justify-between gap-3 p-4">
                  <div>
                    <p className="font-semibold">{MONTHS[slip.period_month]} {slip.period_year}</p>
                    <p className="text-xs text-muted-foreground">
                      {p.paidDays}: {slip.paid_days} · {p.lopDays}: {slip.lop_days}
                    </p>
                  </div>
                  <div className="flex items-center gap-3">
                    <div className="text-right">
                      <p className="text-lg font-bold text-emerald-700">{formatINR(slip.net_paise)}</p>
                      <p className="text-[11px] text-muted-foreground">{p.netPay}</p>
                    </div>
                    <ChevronRight className="h-4 w-4 text-muted-foreground" aria-hidden />
                  </div>
                </CardContent>
              </Card>
            </Link>
          ))}
        </div>
      )}
    </div>
  );
}
