"use client";

/**
 * ESS Payslip detail — /employee/payslips/[id] (HR programme S3).
 *
 * Print-friendly bilingual payslip (browser print = the MVP "PDF"; a
 * server-side PDF is a later refinement). Money is integer paise → formatINR.
 * TODO(prashant): server-side PDF generation for payslips (S3.1).
 */

import { use } from "react";
import Link from "next/link";
import { useQuery } from "@tanstack/react-query";
import { ArrowLeft, Printer } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { employeeApi, type PayslipLine } from "@/lib/api";
import { formatINR } from "@/lib/utils/format";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

const MONTHS = [
  "", "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];

function LineRows({ lines, isHindi }: { lines: PayslipLine[]; isHindi: boolean }) {
  return (
    <>
      {lines.map((l) => (
        <div key={l.code} className="flex justify-between py-1.5 text-sm border-b last:border-0">
          <span>{isHindi && l.name_hi ? l.name_hi : l.name_en}</span>
          <span className="font-medium tabular-nums">{formatINR(l.amount_paise, 2)}</span>
        </div>
      ))}
    </>
  );
}

function PayslipInner({ id }: { id: string }) {
  const { t, isHindi } = useI18n();
  const p = t.payroll;
  const { data, isLoading, isError } = useQuery({
    queryKey: ["employee", "me", "payslip", id],
    queryFn: () => employeeApi.payslip(id),
    retry: false,
  });

  if (isLoading) return <Skeleton className="h-96 w-full rounded-xl" />;
  if (isError || !data) return <p className="text-sm text-muted-foreground">{p.noPayslips}</p>;

  return (
    <div className="max-w-2xl">
      <div className="flex items-center justify-between mb-4 print:hidden">
        <Link href="/employee/payslips" className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-primary">
          <ArrowLeft className="h-4 w-4" aria-hidden />
          {p.back}
        </Link>
        <Button size="sm" variant="outline" onClick={() => window.print()}>
          <Printer className="h-4 w-4 mr-1.5" aria-hidden />
          {p.print}
        </Button>
      </div>

      <Card className="print:shadow-none print:border-0">
        <CardContent className="p-6">
          {/* Header */}
          <div className="flex items-center justify-between border-b pb-4 mb-4">
            <div>
              <p className="font-bold text-lg">Regency Healthcare</p>
              <p className="text-xs text-muted-foreground">{p.payslip} · {MONTHS[data.period_month]} {data.period_year}</p>
            </div>
            <div className="text-right text-xs text-muted-foreground">
              <p className="font-medium text-foreground">{data.employee_name}</p>
              <p>{p.paidDays}: {data.paid_days} / {data.total_calendar_days}</p>
              {data.lop_days > 0 && <p>{p.lopDays}: {data.lop_days}</p>}
            </div>
          </div>

          {/* Earnings + deductions */}
          <div className="grid sm:grid-cols-2 gap-6">
            <div>
              <h2 className={cn("text-sm font-semibold mb-2", isHindi && "font-hindi")}>{p.earnings}</h2>
              <LineRows lines={data.earnings} isHindi={isHindi} />
              <div className="flex justify-between pt-2 mt-1 border-t text-sm font-semibold">
                <span>{p.grossEarnings}</span>
                <span className="tabular-nums">{formatINR(data.gross_paise, 2)}</span>
              </div>
            </div>
            <div>
              <h2 className={cn("text-sm font-semibold mb-2", isHindi && "font-hindi")}>{p.deductionsHead}</h2>
              <LineRows lines={data.deductions} isHindi={isHindi} />
              <div className="flex justify-between pt-2 mt-1 border-t text-sm font-semibold">
                <span>{p.totalDeductions}</span>
                <span className="tabular-nums">{formatINR(data.deductions_paise, 2)}</span>
              </div>
            </div>
          </div>

          {/* Net */}
          <div className="flex justify-between items-center mt-6 pt-4 border-t-2">
            <span className="font-bold">{p.netPay}</span>
            <span className="text-xl font-bold text-emerald-700 tabular-nums">{formatINR(data.net_paise, 2)}</span>
          </div>
        </CardContent>
      </Card>
    </div>
  );
}

export default function EmployeePayslipDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  return <PayslipInner id={id} />;
}
