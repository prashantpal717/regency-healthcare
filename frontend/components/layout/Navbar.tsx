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
import { Menu, X, LogOut, User, Stethoscope } from "lucide-react";
import { LogoMark } from "@/components/ui/LogoMark";
import { useI18n } from "@/lib/hooks/useI18n";
import { useAppStore } from "@/lib/store";
import { Button } from "@/components/ui/button";
import { LanguageToggle } from "./LanguageToggle";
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
  const clearAuth = useAppStore((s) => s.clearAuth);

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
      className={cn(
        "sticky top-0 z-40 w-full border-b bg-background/95 backdrop-blur transition-shadow print:hidden",
        scrolled && "shadow-sm"
      )}
    >
      <nav
        className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between"
        aria-label="Main navigation"
      >
        {/* Logo */}
        <Link
          href="/home"
          className="flex items-center gap-2 font-bold text-primary text-lg shrink-0"
          aria-label={t.common.appName}
        >
          <LogoMark size="sm" />
          <div className="hidden sm:flex flex-col leading-none">
            <span className="text-sm font-bold tracking-tight">
              <span className="text-gray-700 dark:text-gray-200">REGENCY</span>{" "}
              <span className="text-blue-600">HEALTH</span>
            </span>
            <span className="text-[7px] font-semibold tracking-[0.12em] text-muted-foreground">
              BHAROSE KA SPECIALIST
            </span>
          </div>
          <span className="sm:hidden text-sm font-bold">
            <span className="text-foreground">RH</span>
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

          {/* Quick link: Doctor's Portal — visible on sm+ only.
              Goes through staff-login so the role gate stays intact. */}
          <Button
            variant="outline"
            size="sm"
            asChild
            className="hidden sm:inline-flex border-emerald-500/30 text-emerald-700 hover:bg-emerald-50 hover:text-emerald-800"
          >
            <Link
              href="/staff-login?portal=doctor&next=/doctor/dashboard"
              aria-label={t.doctor.shell.portal}
            >
              <Stethoscope className="h-4 w-4 mr-1.5" aria-hidden />
              {t.doctor.shell.portal}
            </Link>
          </Button>

          {token ? (
            <>
              <Button variant="ghost" size="sm" asChild className="hidden sm:flex">
                <Link href="/portal" aria-label={t.nav.portal}>
                  <User className="h-4 w-4 mr-1.5" aria-hidden />
                  {t.nav.portal}
                </Link>
              </Button>
              <Button
                variant="ghost"
                size="icon"
                onClick={clearAuth}
                aria-label={t.nav.logout}
                className="hidden sm:flex"
              >
                <LogOut className="h-4 w-4" aria-hidden />
              </Button>
            </>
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
          <Link
            href="/staff-login?portal=doctor&next=/doctor/dashboard"
            className="flex items-center gap-2 px-3 py-2 mt-1 text-sm font-medium rounded-md border border-emerald-500/30 text-emerald-700 hover:bg-emerald-50"
          >
            <Stethoscope className="h-4 w-4" aria-hidden />
            {t.doctor.shell.portal}
          </Link>

          <div className="pt-2 border-t flex flex-col gap-2">
            {token ? (
              <>
                <Link
                  href="/portal"
                  className="flex items-center gap-2 px-3 py-2 text-sm font-medium rounded-md hover:bg-accent"
                >
                  <User className="h-4 w-4" aria-hidden />
                  {t.nav.portal}
                </Link>
                <button
                  onClick={clearAuth}
                  className="flex items-center gap-2 px-3 py-2 text-sm font-medium rounded-md text-destructive hover:bg-destructive/10 text-left"
                >
                  <LogOut className="h-4 w-4" aria-hidden />
                  {t.nav.logout}
                </button>
              </>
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
