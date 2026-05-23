import { EmergencyBanner } from "@/components/layout/EmergencyBanner";
import { Navbar } from "@/components/layout/Navbar";
import { Footer } from "@/components/layout/Footer";
import { AriaWidget } from "@/components/aria/AriaWidget";

/**
 * Public layout — wraps every visitor-facing page.
 *
 * Sticky top-cluster
 * ------------------
 * The EmergencyBanner + Navbar live inside a single sticky group so the
 * red emergency strip is always visible at the very top of the viewport
 * regardless of scroll position. Previously the banner scrolled away with
 * the page, which is the wrong default for a healthcare site — the
 * emergency number should always be one tap away.
 *
 * The Navbar itself was already sticky; nesting it inside this group
 * keeps its own ``top-0`` reference accurate (relative to the group, not
 * the viewport) so both bands stay glued together as the user scrolls.
 */
export default function PublicLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="min-h-screen flex flex-col">
      {/* Sticky cluster — banner above navbar, always visible. */}
      <div className="sticky top-0 z-50 print:static">
        <EmergencyBanner />
        <Navbar />
      </div>
      <main id="main-content" className="flex-1">
        {children}
      </main>
      <Footer />
      <AriaWidget />
    </div>
  );
}
