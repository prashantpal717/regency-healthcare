import { PortalLogoBar } from "@/components/layout/PortalLogoBar";
import { PageTransition } from "@/components/layout/PageTransition";

export default function AdminLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="min-h-screen flex flex-col">
      <PortalLogoBar />
      <main
        id="main-content"
        className="flex-1 w-full max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-8"
      >
        <PageTransition>{children}</PageTransition>
      </main>
    </div>
  );
}
