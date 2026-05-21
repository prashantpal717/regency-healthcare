import { PatientSidebar } from "./PatientSidebar";
import { PatientHeader } from "./PatientHeader";
import { PatientMobileNav } from "./PatientMobileNav";

/**
 * Layout chrome for the entire (portal) route group.
 *
 * Mirrors DoctorShell: left sidebar (brand + nav + patient info) and a
 * sticky top header (breadcrumb + notification bell + user chip + sign-out).
 * The public Navbar is NOT rendered here — the patient portal is a fully
 * self-contained authenticated workspace.
 */
export function PatientShell({ children }: { children: React.ReactNode }) {
  return (
    <div className="min-h-screen flex w-full max-w-[100rem] mx-auto">
      <PatientSidebar />
      <div className="flex-1 flex flex-col min-w-0">
        <PatientHeader />
        <main
          id="main-content"
          className="flex-1 px-4 sm:px-6 lg:px-8 py-6 sm:py-8"
        >
          {children}
        </main>
      </div>
      {/* Mobile-only slide-in drawer. Toggle lives in PatientHeader. */}
      <PatientMobileNav />
    </div>
  );
}
