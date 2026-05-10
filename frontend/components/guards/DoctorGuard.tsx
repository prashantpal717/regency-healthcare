"use client";

import { AdminGuard } from "@/components/layout/AdminGuard";

/**
 * Doctor-only gate. Thin wrapper around <AdminGuard> so we keep one source of
 * truth for staff auth — only the role list and the login portal slug differ.
 */
export function DoctorGuard({ children }: { children: React.ReactNode }) {
  return (
    <AdminGuard allow={["doctor"]} portal="doctor">
      {children}
    </AdminGuard>
  );
}
