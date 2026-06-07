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
import { Receipt, ChevronRight, FileText, FileDown } from "lucide-react";

import { useI18n } from "@/lib/hooks/useI18n";
import { employeeApi } from "@/lib/api";
import { formatINR } from "@/lib/utils/format";
import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { Skeleton } from "@/components/ui/skeleton";
import { cn } from "@/lib/utils";

const MONTHS = [
  "", "Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
];

function _currentFY(): number {
  const now = new Date();
  return now.getMonth() + 1 >= 4 ? now.getFullYear() : now.getFullYear() - 1;
}

export default function EmployeePayslipsPage() {
  const { t, isHindi } = useI18n();
  const p = t.payroll;
  const tx = t.tax;
  const { data, isLoading } = useQuery({
    queryKey: ["employee", "me", "payslips"],
    queryFn: () => employeeApi.payslips(),
    retry: false,
  });
  const f16 = useQuery({
    queryKey: ["employee", "me", "form16", _currentFY()],
    queryFn: () => employeeApi.form16(_currentFY()),
    retry: false,
  });

  async function downloadPartB() {
    const text = await employeeApi.form16PartB(_currentFY());
    const url = URL.createObjectURL(new Blob([text], { type: "text/plain" }));
    const a = document.createElement("a");
    a.href = url;
    a.download = `form16_partb_${_currentFY()}.txt`;
    a.click();
    URL.revokeObjectURL(url);
  }

  return (
    <div className="max-w-3xl">
      <div className="mb-6">
        <h1 className={cn("text-2xl font-bold tracking-tight", isHindi && "font-hindi")}>{p.payslips}</h1>
        <p className="text-sm text-muted-foreground mt-1">{t.employee.modules.payslips.description}</p>
      </div>

      {/* Form 16 summary (S4.1) */}
      {f16.data && f16.data.months > 0 && (
        <Card className="mb-6 border-blue-500/15 bg-blue-500/[0.03]">
          <CardContent className="p-5">
            <div className="flex items-center justify-between mb-3">
              <h2 className="font-semibold flex items-center gap-2">
                <FileText className="h-4 w-4 text-blue-600" aria-hidden />
                {tx.form16}
              </h2>
              <div className="flex items-center gap-3">
                <span className="text-xs text-muted-foreground">
                  {tx.financialYear} {f16.data.financial_year} · {f16.data.tax_regime.toUpperCase()}
                </span>
                <Button size="sm" variant="outline" onClick={downloadPartB}>
                  <FileDown className="h-3.5 w-3.5 mr-1.5" aria-hidden />
                  {tx.partB}
                </Button>
              </div>
            </div>
            <div className="grid grid-cols-2 sm:grid-cols-4 gap-3 text-sm">
              <div><p className="text-muted-foreground text-xs">{tx.grossEarnings}</p><p className="font-semibold tabular-nums">{formatINR(f16.data.gross_paise)}</p></div>
              <div><p className="text-muted-foreground text-xs">{tx.pf}</p><p className="font-semibold tabular-nums">{formatINR(f16.data.pf_paise)}</p></div>
              <div><p className="text-muted-foreground text-xs">{tx.tds}</p><p className="font-semibold tabular-nums">{formatINR(f16.data.tds_paise)}</p></div>
              <div><p className="text-muted-foreground text-xs">{tx.netPaid}</p><p className="font-semibold tabular-nums text-emerald-700">{formatINR(f16.data.net_paise)}</p></div>
            </div>
            <p className="text-[11px] text-muted-foreground mt-3">{tx.verifyNote}</p>
          </CardContent>
        </Card>
      )}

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
