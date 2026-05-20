/**
 * Site footer — rendered at the bottom of every public page.
 *
 * Four-column responsive layout:
 *   1. **Brand**          — logo, tagline, NABH accreditation pill.
 *   2. **Quick Links**    — navigation parity with the Navbar.
 *   3 & 4. **Hospitals**  — three facility cards (Kanpur / Lucknow /
 *      Gorakhpur) with address + clickable phone (`tel:` link) +
 *      mailto contact.
 *
 * The hospital list is duplicated here (vs reading from the API) because
 * the footer must render server-side without a DB round trip. Kept in
 * sync with seed data by convention; revisit if the hospital count ever
 * varies.
 */

"use client";

import Link from "next/link";
import { Phone, Mail, MapPin } from "lucide-react";
import { LogoMark } from "@/components/ui/LogoMark";
import { useI18n } from "@/lib/hooks/useI18n";

const HOSPITALS = [
  {
    city: "Kanpur",
    address: "Civil Lines, Kanpur — 208001",
    phone: "0512-1234567",
    email: "kanpur@regencyhealthcare.in",
  },
  {
    city: "Lucknow",
    address: "Hazratganj, Lucknow — 226001",
    phone: "0522-7654321",
    email: "lucknow@regencyhealthcare.in",
  },
  {
    city: "Gorakhpur",
    address: "Medical College Road, Gorakhpur — 273013",
    phone: "0551-9876543",
    email: "gorakhpur@regencyhealthcare.in",
  },
];

const QUICK_LINKS = [
  { href: "/home", labelKey: "home" as const },
  { href: "/specialties", labelKey: "specialties" as const },
  { href: "/hospitals", labelKey: "hospitals" as const },
  { href: "/doctors", labelKey: "doctors" as const },
  { href: "/appointments", labelKey: "appointments" as const },
  { href: "/grievance", labelKey: "grievance" as const },
];

export function Footer() {
  const { t } = useI18n();

  return (
    <footer className="border-t bg-muted/40 mt-auto">
      <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-12">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-8">
          {/* Brand */}
          <div className="sm:col-span-2 lg:col-span-1">
            <Link href="/home" className="inline-flex items-center gap-2 font-bold text-lg mb-3">
              <LogoMark size="sm" />
              <span className="text-sm font-bold tracking-tight">
                <span className="text-gray-700 dark:text-gray-200">REGENCY</span>{" "}
                <span className="text-blue-600">HEALTH</span>
              </span>
            </Link>
            <p className="text-sm text-muted-foreground mb-4">{t.common.tagline}</p>
            <span className="inline-flex items-center rounded-full bg-green-100 text-green-800 text-xs font-semibold px-2.5 py-0.5">
              {t.common.nabh}
            </span>
          </div>

          {/* Quick links */}
          <div>
            <h3 className="font-semibold text-sm mb-3 uppercase tracking-wide text-muted-foreground">
              Quick Links
            </h3>
            <ul className="space-y-2">
              {QUICK_LINKS.map(({ href, labelKey }) => (
                <li key={href}>
                  <Link
                    href={href}
                    className="text-sm text-muted-foreground hover:text-foreground transition-colors"
                  >
                    {t.nav[labelKey]}
                  </Link>
                </li>
              ))}
            </ul>
          </div>

          {/* Hospitals */}
          <div className="sm:col-span-2">
            <h3 className="font-semibold text-sm mb-3 uppercase tracking-wide text-muted-foreground">
              {t.nav.hospitals}
            </h3>
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
              {HOSPITALS.map(({ city, address, phone, email }) => (
                <div key={city} className="space-y-1.5">
                  <p className="font-semibold text-sm">{city}</p>
                  <p className="text-xs text-muted-foreground flex gap-1.5">
                    <MapPin className="h-3.5 w-3.5 mt-0.5 shrink-0 text-primary" aria-hidden />
                    {address}
                  </p>
                  <a
                    href={`tel:${phone.replace(/-/g, "")}`}
                    className="text-xs text-muted-foreground flex gap-1.5 hover:text-foreground transition-colors"
                  >
                    <Phone className="h-3.5 w-3.5 shrink-0 text-primary" aria-hidden />
                    {phone}
                  </a>
                  <a
                    href={`mailto:${email}`}
                    className="text-xs text-muted-foreground flex gap-1.5 hover:text-foreground transition-colors"
                  >
                    <Mail className="h-3.5 w-3.5 shrink-0 text-primary" aria-hidden />
                    {email}
                  </a>
                </div>
              ))}
            </div>
          </div>
        </div>

        <div className="mt-10 pt-6 border-t flex flex-col sm:flex-row items-center justify-between gap-3 text-xs text-muted-foreground">
          <p>© {new Date().getFullYear()} {t.common.appName}. All rights reserved.</p>
          <p>Powered by Aria AI · Built with ♥ for better healthcare</p>
        </div>
      </div>
    </footer>
  );
}
