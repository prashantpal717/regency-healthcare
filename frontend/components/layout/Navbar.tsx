/**
 * Public-facing top navigation bar.
 *
 * Rendered by the `(public)` and `(portal)` layouts. Hidden by `print:hidden`
 * so prescription / record exports don't carry the marketing chrome.
 *
 * Sections (left → right):
 *  - Brand logo → `/home`
 *  - Primary nav links (Home, Specialties, Hospitals, Doctors, Appointments)
 *  - Language toggle (EN / हिंदी)
 *  - Doctor's Portal quick-link (green outline) — routes through
 *    `/staff-login` so the role gate stays intact
 *  - Patient action: "Login" when signed out, "Patient Portal" + logout
 *    icon when signed in
 *  - Mobile hamburger that mirrors the same links in a slide-down menu
 *
 * Auth state is read from the Zustand store (`useAppStore`); the navbar
 * itself never decodes the JWT — it just shows different chrome based on
 * the presence of a `token`.
 */

"use client";

import { useState, useEffect } from "react";
import Link from "next/link";
import { usePathname } from "next/navigation";
import { Menu, X, LogOut, User } from "lucide-react";
import { LogoMark, LogoText } from "@/components/ui/LogoMark";
import { useI18n } from "@/lib/hooks/useI18n";
import { useAppStore } from "@/lib/store";
import { Button } from "@/components/ui/button";
import { LanguageToggle } from "./LanguageToggle";
// M19.8 — shared "patient name + dropdown" widget so the public Navbar
// shows the same chip pattern as the patient portal's PatientHeader,
// with logout living inside the dropdown.
import { PatientUserMenu, usePatientDisplayName } from "@/components/patient/PatientUserMenu";
import { useSignOut } from "@/lib/hooks/useSignOut";
import { cn } from "@/lib/utils";

const NAV_LINKS = [
  { href: "/home", key: "home" as const },
  { href: "/specialties", key: "specialties" as const },
  { href: "/hospitals", key: "hospitals" as const },
  { href: "/doctors", key: "doctors" as const },
  { href: "/appointments", key: "appointments" as const },
];

export function Navbar() {
  const { t } = useI18n();
  const pathname = usePathname();
  const [menuOpen, setMenuOpen] = useState(false);
  const [scrolled, setScrolled] = useState(false);

  const token = useAppStore((s) => s.token);
  const role = useAppStore((s) => s.role);
  // The public navbar's patient chip is only for signed-in *patients*. A
  // staff token (doctor / admin) has no patient identity here, so it must
  // still see the "Login" action — otherwise the patient chip renders empty
  // and the Login button disappears entirely.
  const isPatient = !!token && role === "patient";
  // `clearAuth` removed in M19.8 — sign-out now goes through the
  // shared <PatientUserMenu> / <MobilePatientMenu>'s `useSignOut`
  // hook so the refresh token is revoked server-side too.

  useEffect(() => {
    const onScroll = () => setScrolled(window.scrollY > 8);
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  useEffect(() => {
    setMenuOpen(false);
  }, [pathname]);

  return (
    <header
      // Stickiness is driven by the parent in (public)/layout.tsx, which
      // clusters the EmergencyBanner above the Navbar so the two travel
      // together. The previous `bg-background/95 backdrop-blur` recipe
      // let the red banner above bleed through as a faint pink edge and
      // browser sub-pixel rounding rendered a 1px white hairline between
      // the bands — visible "behind" the logo. Fixes:
      //   • Fully opaque ``bg-background`` (no bleed-through).
      //   • Drop ``backdrop-blur`` — unnecessary now that the cluster
      //     is sticky-grouped and nothing scrolls behind it.
      //   • ``-mt-px`` pulls the navbar one pixel up so its top edge
      //     overlaps the banner's bottom edge — eliminates the sub-pixel
      //     seam that read as a thin white line.
      className={cn(
        "relative z-40 w-full -mt-px border-b bg-background transition-shadow print:hidden",
        scrolled && "shadow-sm"
      )}
    >
      <nav
        className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between"
        aria-label="Main navigation"
      >
        {/* Logo — inline-flex avoids the baseline whitespace that ends up
            as a faint line under the SVG in some browsers; the wrapper
            stays the same height as the LogoMark so vertical alignment
            with the LogoText doesn't shift. */}
        <Link
          href="/home"
          className="group inline-flex items-center gap-2 shrink-0 leading-none"
          aria-label={t.common.appName}
        >
          <LogoMark size="sm" />
          <LogoText size="md" className="hidden sm:flex" />
          <span className="sm:hidden text-sm font-bold tracking-tight">
            <span className="bg-clip-text text-transparent bg-gradient-to-br from-slate-700 to-blue-600 dark:from-slate-200 dark:to-cyan-400">
              RH
            </span>
          </span>
        </Link>

        {/* Desktop nav */}
        <ul className="hidden md:flex items-center gap-1" role="list">
          {NAV_LINKS.map(({ href, key }) => (
            <li key={key}>
              <Link
                href={href}
                className={cn(
                  "px-3 py-2 rounded-md text-sm font-medium transition-colors hover:bg-accent hover:text-accent-foreground",
                  pathname === href || pathname.startsWith(href + "/")
                    ? "bg-accent text-accent-foreground"
                    : "text-muted-foreground"
                )}
                aria-current={pathname === href ? "page" : undefined}
              >
                {t.nav[key]}
              </Link>
            </li>
          ))}
        </ul>

        {/* Right actions */}
        <div className="flex items-center gap-2">
          <LanguageToggle />

          {isPatient ? (
            // M19.8 — signed-in patients see the same name-chip + dropdown
            // (Open portal · My Profile · Logout) as the patient portal's
            // PatientHeader, instead of a generic "Patient Portal" link +
            // a standalone logout icon. Hidden on <sm — the mobile drawer
            // below carries the same options.
            <PatientUserMenu />
          ) : (
            <Button size="sm" asChild className="hidden sm:flex">
              <Link href="/portal/login">{t.nav.login}</Link>
            </Button>
          )}

          {/* Mobile menu toggle */}
          <Button
            variant="ghost"
            size="icon"
            className="md:hidden"
            onClick={() => setMenuOpen((v) => !v)}
            aria-label={menuOpen ? t.a11y.closeMenu : t.a11y.openMenu}
            aria-expanded={menuOpen}
            aria-controls="mobile-menu"
          >
            {menuOpen ? (
              <X className="h-5 w-5" aria-hidden />
            ) : (
              <Menu className="h-5 w-5" aria-hidden />
            )}
          </Button>
        </div>
      </nav>

      {/* Mobile menu */}
      {menuOpen && (
        <div
          id="mobile-menu"
          className="md:hidden border-t bg-background px-4 pb-4 pt-2 space-y-1"
        >
          {NAV_LINKS.map(({ href, key }) => (
            <Link
              key={key}
              href={href}
              className={cn(
                "block px-3 py-2 rounded-md text-sm font-medium transition-colors",
                pathname === href
                  ? "bg-accent text-accent-foreground"
                  : "text-muted-foreground hover:bg-accent hover:text-accent-foreground"
              )}
              aria-current={pathname === href ? "page" : undefined}
            >
              {t.nav[key]}
            </Link>
          ))}

          {/* M19.8 — Mobile drawer footer mirrors the desktop chip's
              dropdown: name header (real patient name from store /
              dashboard query), then "Open portal" + "My Profile" +
              "Logout" rows. The standalone "Patient Portal" link + free-
              standing logout button were retired. */}
          <div className="pt-2 border-t flex flex-col gap-1">
            {isPatient ? (
              <MobilePatientMenu onNavigate={() => setMenuOpen(false)} />
            ) : (
              <Link
                href="/portal/login"
                className="block px-3 py-2 text-sm font-medium rounded-md bg-primary text-primary-foreground text-center"
              >
                {t.nav.login}
              </Link>
            )}
          </div>
        </div>
      )}
    </header>
  );
}

/**
 * MobilePatientMenu — the contents of the public Navbar's mobile drawer
 * when a patient is signed in. Mirrors the desktop `<PatientUserMenu>`
 * dropdown (identity header + Open portal + My Profile + Logout) as
 * flat stacked rows so the drawer reads top-to-bottom.
 *
 * Defined here rather than in `PatientUserMenu.tsx` because it's a
 * drawer-shaped rendering of the same data, not a separate widget —
 * the dropdown is what most users (desktop) see, this is just its
 * mobile equivalent.
 */
function MobilePatientMenu({ onNavigate }: { onNavigate: () => void }) {
  const { t } = useI18n();
  const mobile = useAppStore((s) => s.mobile);
  const nameLabel = usePatientDisplayName();
  const signOut = useSignOut();
  const showPhoneLine = !!mobile && !nameLabel.startsWith("+91 ");

  return (
    <>
      {/* Identity header — same shape as the desktop dropdown header */}
      <div className="px-3 pt-2 pb-1.5">
        <p className="text-sm font-semibold truncate">{nameLabel}</p>
        {showPhoneLine && (
          <p className="text-[11px] text-muted-foreground">+91 {mobile}</p>
        )}
      </div>

      <Link
        href="/portal"
        onClick={onNavigate}
        className="flex items-center gap-2 px-3 py-2 text-sm font-medium rounded-md hover:bg-accent"
      >
        <User className="h-4 w-4 text-blue-600" aria-hidden />
        {t.nav.portal}
      </Link>

      <Link
        href="/portal/profile"
        onClick={onNavigate}
        className="flex items-center gap-2 px-3 py-2 text-sm font-medium rounded-md hover:bg-accent"
      >
        <User className="h-4 w-4 text-blue-600" aria-hidden />
        {t.portal.profile}
      </Link>

      <button
        onClick={() => { onNavigate(); void signOut(); }}
        className="flex items-center gap-2 px-3 py-2 text-sm font-medium rounded-md text-destructive hover:bg-destructive/10 text-left"
      >
        <LogOut className="h-4 w-4" aria-hidden />
        {t.nav.logout}
      </button>
    </>
  );
}
