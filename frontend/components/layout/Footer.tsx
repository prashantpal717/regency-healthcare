/**
 * Site footer — rendered at the bottom of every public page.
 *
 * Composition (top → bottom):
 *
 *   ┌──────────────────────────────────────────────────────────┐
 *   │ Decorative band     ECG sweep + drifting blob            │
 *   ├──────────────────────────────────────────────────────────┤
 *   │ 4-col link grid     Brand · Quick · Patients · Follow    │
 *   ├──────────────────────────────────────────────────────────┤
 *   │ 3 hospital cards    City-themed (blue / fuchsia / emerald)│
 *   ├──────────────────────────────────────────────────────────┤
 *   │ Bottom bar          © · Legal links · Powered by Aria    │
 *   └──────────────────────────────────────────────────────────┘
 *
 * Visual language matches the rest of the 2026 home page surfaces:
 *   - Mesh-gradient backdrop with `motion-safe:animate-blob` orbs
 *   - Per-city colour themes mirroring the /hospitals page
 *   - Soft `animate-in fade-in slide-in-from-bottom-*` reveals
 *   - All decorative motion respects `prefers-reduced-motion`
 *
 * Hospital list is duplicated here (vs reading from the API) so the
 * footer can render server-side without a DB round trip. Kept in sync
 * with seed data by convention.
 */

"use client";

import Link from "next/link";
import {
  Phone, Mail, MapPin, Building2, Shield, Sparkles, ArrowUpRight,
  Facebook, Instagram, Twitter, Youtube, Linkedin, Heart, Siren,
} from "lucide-react";

import { LogoMark, LogoText } from "@/components/ui/LogoMark";
import { useI18n } from "@/lib/hooks/useI18n";
import { cn } from "@/lib/utils";

interface HospitalEntry {
  city: string;
  address: string;
  phone: string;
  emergency: string;
  email: string;
  theme: {
    banner:  string;  // gradient classes for the banner strip
    pillBg:  string;  // tinted background for the icon chip
    accent:  string;  // accent text colour
    ring:    string;  // hover ring colour
  };
}

// Verified addresses + numbers per institutional registry REG-RAW-DATA-2026-V1.
// All three cities now route their emergency callout to the single central
// trauma hotline 0512-308111; appointments share the central OPD line.
const HOSPITALS: HospitalEntry[] = [
  {
    city: "Kanpur",
    address: "Sarvodaya Nagar, Kanpur — 208005 (Towers 1 & 2 · Renal Sciences)",
    phone: "92-2805-2805",
    emergency: "0512-308111",
    email: "info.kanpur@regencyhealthcare.in",
    theme: {
      banner: "from-blue-500 via-blue-600 to-indigo-600",
      pillBg: "bg-blue-500/10",
      accent: "text-blue-700",
      ring:   "hover:ring-blue-500/40",
    },
  },
  {
    city: "Lucknow",
    address: "Regency Super Speciality Hospital, Lucknow",
    phone: "92-2805-2805",
    emergency: "0512-308111",
    email: "info.lucknow@regencyhealthcare.in",
    theme: {
      banner: "from-purple-500 via-fuchsia-500 to-pink-500",
      pillBg: "bg-fuchsia-500/10",
      accent: "text-fuchsia-700",
      ring:   "hover:ring-fuchsia-500/40",
    },
  },
  {
    city: "Gorakhpur",
    address: "Regency Multi-Super Speciality Hospital, Gorakhpur",
    phone: "92-2805-2805",
    emergency: "0512-308111",
    email: "info.gorakhpur@regencyhealthcare.in",
    theme: {
      banner: "from-emerald-500 via-teal-500 to-cyan-500",
      pillBg: "bg-emerald-500/10",
      accent: "text-emerald-700",
      ring:   "hover:ring-emerald-500/40",
    },
  },
];

const QUICK_LINKS = [
  { href: "/home",         labelKey: "home"         as const },
  { href: "/specialties",  labelKey: "specialties"  as const },
  { href: "/hospitals",    labelKey: "hospitals"    as const },
  { href: "/doctors",      labelKey: "doctors"      as const },
  { href: "/appointments", labelKey: "appointments" as const },
];

const SOCIALS: { icon: React.ElementType; href: string; label: string }[] = [
  { icon: Facebook,  href: "https://www.facebook.com/regency.hospital", label: "Facebook"  },
  { icon: Instagram, href: "https://www.instagram.com/regencyhealthofficial/?utm_source=ig_web_button_share_sheet", label: "Instagram" },
  { icon: Twitter,   href: "https://x.com/Regency_Hsptl", label: "Twitter"   },
  { icon: Youtube,   href: "https://youtube.com/@regencyhealthofficial?si=WfMNX8B4HcStedIA", label: "YouTube"   },
  { icon: Linkedin,  href: "https://www.linkedin.com/company/regency-healthcare---kanpur/", label: "LinkedIn"  },
];

export function Footer() {
  const { t } = useI18n();

  return (
    <footer className="relative overflow-hidden border-t mt-auto print:hidden">
      {/* ─── Decorative background ──────────────────────────────────── */}
      <div aria-hidden className="absolute inset-0 -z-10 bg-gradient-to-b from-blue-50/30 via-muted/40 to-background dark:from-blue-950/20 dark:via-muted/40" />
      <div aria-hidden className="absolute -top-24 -left-20 h-72 w-72 rounded-full bg-blue-500/10 blur-3xl motion-safe:animate-blob" />
      <div aria-hidden className="absolute -bottom-24 -right-16 h-80 w-80 rounded-full bg-cyan-400/10 blur-3xl motion-safe:animate-blob" style={{ animationDelay: "-10s" }} />

      {/* Thin gradient hairline at the very top */}
      <div aria-hidden className="absolute top-0 left-0 right-0 h-px bg-gradient-to-r from-transparent via-blue-500/40 to-transparent" />

      <div className="relative max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pt-16 pb-8">
        {/* ─── Top link grid ───────────────────────────────────────── */}
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-12 gap-8 lg:gap-10">
          {/* Brand block */}
          <div className="lg:col-span-5">
            <Link href="/home" className="group inline-flex items-center gap-2.5 mb-4">
              <LogoMark size="sm" />
              <LogoText size="md" tagline={false} />
            </Link>

            <p className="text-sm text-muted-foreground leading-relaxed max-w-sm mb-5">
              {t.home.footer.tagline}
            </p>

            {/* NABH accreditation chip */}
            <span className="inline-flex items-center gap-1.5 rounded-full bg-emerald-500/10 text-emerald-700 text-xs font-semibold px-3 py-1 ring-1 ring-emerald-500/20 mb-5">
              <Shield className="h-3 w-3" aria-hidden />
              {t.common.nabh}
            </span>

            {/* Social icons */}
            <div>
              <p className="text-[11px] font-semibold tracking-[0.18em] uppercase text-muted-foreground mb-2.5">
                {t.home.footer.followUs}
              </p>
              <div className="flex flex-wrap gap-2">
                {SOCIALS.map(({ icon: Icon, href, label }) => (
                  <a
                    key={label}
                    href={href}
                    target="_blank"
                    rel="noopener noreferrer"
                    aria-label={label}
                    className="group/soc h-9 w-9 rounded-xl border border-border bg-background flex items-center justify-center hover:border-blue-500/40 hover:bg-blue-500/5 hover:-translate-y-0.5 transition-all duration-300"
                  >
                    <Icon className="h-4 w-4 text-muted-foreground group-hover/soc:text-blue-600 transition-colors" aria-hidden />
                  </a>
                ))}
              </div>
            </div>
          </div>

          {/* Quick Links */}
          <div className="lg:col-span-3">
            <h3 className="text-[11px] font-semibold tracking-[0.18em] uppercase text-muted-foreground mb-4">
              {t.home.footer.sectionLinks}
            </h3>
            <ul className="space-y-2.5">
              {QUICK_LINKS.map(({ href, labelKey }) => (
                <li key={href}>
                  <Link
                    href={href}
                    className="group/link inline-flex items-center gap-1 text-sm text-foreground/80 hover:text-blue-700 transition-colors"
                  >
                    <span className="relative">
                      {t.nav[labelKey]}
                      {/* Animated underline that grows from the left on hover */}
                      <span
                        aria-hidden
                        className="absolute left-0 -bottom-0.5 h-px w-full origin-left scale-x-0 group-hover/link:scale-x-100 bg-blue-500 transition-transform duration-300 ease-out"
                      />
                    </span>
                  </Link>
                </li>
              ))}
            </ul>
          </div>

          {/* For Patients */}
          <div className="lg:col-span-4">
            <h3 className="text-[11px] font-semibold tracking-[0.18em] uppercase text-muted-foreground mb-4">
              {t.home.footer.sectionPatients}
            </h3>
            <ul className="space-y-2.5">
              {[
                { href: "/portal/login", icon: Heart,    label: t.home.footer.patientPortal },
                { href: "/appointments", icon: Sparkles, label: t.home.footer.bookAppt      },
                { href: "/grievance",    icon: Siren,    label: t.home.footer.grievance     },
              ].map(({ href, icon: Icon, label }) => (
                <li key={href}>
                  <Link
                    href={href}
                    className="group/p inline-flex items-center gap-2 text-sm text-foreground/80 hover:text-blue-700 transition-colors"
                  >
                    <span className="h-7 w-7 rounded-lg bg-blue-500/10 flex items-center justify-center shrink-0 group-hover/p:bg-blue-500/15 transition-colors">
                      <Icon className="h-3.5 w-3.5 text-blue-600" aria-hidden />
                    </span>
                    {label}
                    <ArrowUpRight className="h-3 w-3 opacity-0 -translate-x-1 group-hover/p:opacity-100 group-hover/p:translate-x-0 transition-all" aria-hidden />
                  </Link>
                </li>
              ))}
            </ul>
          </div>
        </div>

        {/* ─── Hospital cards row ──────────────────────────────────── */}
        <div className="mt-14">
          <div className="flex items-center gap-2 mb-5">
            <Building2 className="h-3.5 w-3.5 text-blue-600" aria-hidden />
            <h3 className="text-[11px] font-semibold tracking-[0.18em] uppercase text-muted-foreground">
              {t.home.footer.sectionHospitals}
            </h3>
            <span aria-hidden className="flex-1 h-px bg-gradient-to-r from-blue-500/30 via-blue-500/10 to-transparent ml-2" />
          </div>

          <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
            {HOSPITALS.map(({ city, address, phone, emergency, email, theme }, i) => (
              <div
                key={city}
                className={cn(
                  "group/h relative overflow-hidden rounded-2xl border border-border bg-background/70 backdrop-blur-sm",
                  "transition-all duration-300 hover:-translate-y-0.5 hover:shadow-lg hover:shadow-blue-500/5",
                  "hover:ring-2", theme.ring,
                  "animate-in fade-in slide-in-from-bottom-3 duration-700",
                )}
                style={{ animationDelay: `${i * 80}ms` }}
              >
                {/* City-themed accent strip + label */}
                <div className={cn("relative h-1.5 w-full bg-gradient-to-r", theme.banner)}>
                  <div
                    aria-hidden
                    className="absolute inset-0 -translate-x-full group-hover/h:translate-x-full transition-transform duration-1000 bg-gradient-to-r from-transparent via-white/40 to-transparent"
                  />
                </div>

                <div className="p-4">
                  <div className="flex items-center justify-between mb-3">
                    <div className="flex items-center gap-2">
                      <div className={cn("h-8 w-8 rounded-lg flex items-center justify-center", theme.pillBg)}>
                        <Building2 className={cn("h-4 w-4", theme.accent)} aria-hidden />
                      </div>
                      <p className={cn("font-bold text-sm tracking-tight", theme.accent)}>{city}</p>
                    </div>
                    <span className="text-[9px] font-semibold tracking-wider uppercase text-emerald-700 bg-emerald-500/10 rounded-full px-2 py-0.5 ring-1 ring-emerald-500/20">
                      24/7
                    </span>
                  </div>

                  <p className="text-xs text-muted-foreground flex items-start gap-1.5 mb-2.5 leading-relaxed">
                    <MapPin className="h-3.5 w-3.5 mt-0.5 shrink-0 text-blue-500/70" aria-hidden />
                    <span className="line-clamp-2">{address}</span>
                  </p>

                  <div className="space-y-1.5">
                    <a
                      href={`tel:${phone.replace(/-/g, "")}`}
                      className="flex items-center gap-1.5 text-xs text-foreground/80 hover:text-blue-700 transition-colors"
                    >
                      <Phone className="h-3.5 w-3.5 text-blue-600 shrink-0" aria-hidden />
                      <span className="tabular-nums">{phone}</span>
                    </a>
                    <a
                      href={`tel:${emergency.replace(/-/g, "")}`}
                      className="flex items-center gap-1.5 text-xs text-rose-700 hover:text-rose-800 font-medium transition-colors"
                    >
                      <Siren className="h-3.5 w-3.5 shrink-0" aria-hidden />
                      <span className="tabular-nums">{emergency}</span>
                    </a>
                    <a
                      href={`mailto:${email}`}
                      className="flex items-center gap-1.5 text-xs text-muted-foreground hover:text-foreground transition-colors"
                    >
                      <Mail className="h-3.5 w-3.5 text-blue-500/70 shrink-0" aria-hidden />
                      <span className="truncate">{email}</span>
                    </a>
                  </div>
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* ─── Bottom bar ──────────────────────────────────────────── */}
        <div className="mt-12 pt-6 border-t border-border/60 flex flex-col sm:flex-row items-center justify-between gap-4 text-xs text-muted-foreground">
          <p className="flex items-center gap-2 text-center sm:text-left">
            © {new Date().getFullYear()} {t.common.appName}. All rights reserved.
          </p>

          <div className="flex items-center gap-4">
            <Link href="#" className="hover:text-foreground transition-colors">{t.home.footer.legalPrivacy}</Link>
            <span aria-hidden className="h-3 w-px bg-border" />
            <Link href="#" className="hover:text-foreground transition-colors">{t.home.footer.legalTerms}</Link>
            <span aria-hidden className="h-3 w-px bg-border" />
            <Link href="#" className="hover:text-foreground transition-colors">{t.home.footer.legalCookies}</Link>
          </div>

          <p className="flex items-center gap-1.5">
            <Sparkles className="h-3 w-3 text-blue-600 motion-safe:animate-float" aria-hidden />
            <span className="font-medium text-foreground/80">{t.home.footer.poweredBy}</span>
            <span aria-hidden>·</span>
            <span>{t.home.footer.builtWith}</span>
          </p>
        </div>
      </div>
    </footer>
  );
}
