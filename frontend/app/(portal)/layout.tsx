import { Navbar } from "@/components/layout/Navbar";
import { PortalSidebar } from "@/components/layout/PortalSidebar";

export default function PortalLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="min-h-screen flex flex-col">
      <Navbar />
      <div className="flex flex-1 max-w-7xl mx-auto w-full px-4 sm:px-6 lg:px-8 gap-6">
        <PortalSidebar />
        <main id="main-content" className="flex-1 py-6 min-w-0">
          {children}
        </main>
      </div>
    </div>
  );
}
