"use client";

import { PageTransition } from "@/components/layout/PageTransition";
import { DoctorSidebar } from "./DoctorSidebar";
import { DoctorHeader } from "./DoctorHeader";

/**
 * Layout chrome for the entire (doctor) route group.
 *
 * Self-contained — does NOT render the public site Navbar. The doctor portal
 * has its own sidebar (brand + nav) and header (breadcrumb + user chip +
 * sign-out), so the patient-facing top bar would be redundant and confusing
 * for clinical users.
 */
export function DoctorShell({ children }: { children: React.ReactNode }) {
  return (
    <div className="min-h-screen flex w-full max-w-[100rem] mx-auto">
      <DoctorSidebar />
      <div className="flex-1 flex flex-col min-w-0">
        <DoctorHeader />
        <main
          id="main-content"
          className="flex-1 px-4 sm:px-6 lg:px-8 py-6 sm:py-8"
        >
          <PageTransition>{children}</PageTransition>
        </main>
      </div>
    </div>
  );
}
