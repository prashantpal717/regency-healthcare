import { PortalLogoBar } from "@/components/layout/PortalLogoBar";
import { PageTransition } from "@/components/layout/PageTransition";

/**
 * Layout for the Aria-Voice Command Centre route group.
 *
 * Aligned with every other staff portal: the shared `PortalLogoBar` chrome and
 * a centred `max-w-7xl` shell in the app's default (light) theme — identical to
 * `(admin)/layout.tsx`. (Earlier this group used a dark scope; removed for
 * consistency with the rest of the platform.) Role gating lives on the page via
 * `<AdminGuard allow={["command_centre","admin"]}>`.
 */
export default function CommandCentreLayout({ children }: { children: React.ReactNode }) {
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
