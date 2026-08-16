/**
 * Staff-portal registry — the single source of truth for every staff-facing
 * surface behind the unified Staff Login.
 *
 * Key responsibilities:
 * - Declares each portal's identity (accent, icon, name, home route, roles)
 *   and its grouped navigation tree, with labels resolved lazily from the
 *   active i18n dictionary so English/Hindi stay in sync automatically.
 * - Feeds every piece of shared staff chrome from one place: the sidebar,
 *   breadcrumbs, the mobile drawer, the ⌘K command palette, the portal
 *   switcher, and the /staff-portal hub tiles. Because they all render from
 *   this registry they can never drift apart.
 *
 * Notes:
 * - `roles` mirrors the access lists that were previously hard-coded in
 *   `app/(admin)/staff-portal/page.tsx` and each route guard. The registry is
 *   UX-level only — real authorization stays with the route guards and the
 *   FastAPI role dependencies; never rely on this file for access control.
 * - Accent classes are written as complete literals (never interpolated) so
 *   Tailwind's scanner keeps them in the build.
 *
 * @module
 */

import type { LucideIcon } from "lucide-react";
import {
  Activity, AlertTriangle, ArrowLeftRight, BadgeCheck, BarChart3, BedDouble,
  Boxes, Briefcase, Brush, Building2, CalendarCheck, CalendarClock, CalendarDays,
  CalendarPlus, CalendarRange, CheckSquare, ClipboardCheck, ClipboardList,
  ClipboardPlus, DoorOpen, Droplet, FileSignature, FileText, FlaskConical, FlaskRound,
  GraduationCap, HeartPulse, History, Home, Hourglass, IndianRupee, Landmark,
  LayoutDashboard, LayoutGrid, LineChart, LockKeyhole, MessageCircle,
  MessageSquareWarning,
  Microscope, MonitorCheck, PhoneCall, Pill, Radio, Receipt, ScanLine, Search,
  Settings2, ShieldCheck, ShoppingCart, Sparkles, Star, Stethoscope, Tent,
  Thermometer, Timer, Tv, Undo2, UserCircle, UserCog, UserPlus, UserSearch,
  Users, Wallet,
} from "lucide-react";

import type { Translations } from "@/lib/i18n";
import type { StaffRole } from "@/lib/store";

// ─── Accent system ───────────────────────────────────────────────────────────

/** Wayfinding accents. One per portal; structure never varies, colour does. */
export type StaffAccent =
  | "emerald" | "violet" | "teal" | "rose" | "blue" | "amber"
  | "orange" | "indigo" | "pink" | "cyan" | "sky" | "fuchsia";

/** Accent key accepted by `StaffUserMenu` (kept in sync with its ACCENT map). */
export type MenuAccent = StaffAccent;

/**
 * Literal Tailwind classes per accent.
 *
 * `rail*` classes style the dark sidebar (scoped `.dark`); the rest style
 * light-canvas chrome (hub tiles, mobile pills, kit accents).
 */
export interface AccentStyles {
  /** Active nav item on the dark rail — background tint + readable text. */
  railActive: string;
  /** 4px "current page" bar on the left edge of the active rail item. */
  railIndicator: string;
  /** Portal eyebrow under the logo on the dark rail. */
  railEyebrow: string;
  /** Ambient glow gradient at the top of the rail (`from-*` stop). */
  railGlow: string;
  /** Icon squircle on hub tiles / page headers (light canvas). */
  tileIcon: string;
  /** Hover ring for hub tiles. */
  tileHover: string;
  /** Active pill in the mobile drawer's light contexts + kit accents. */
  pillActive: string;
  /** Accent text on light canvas (eyebrows, "Open" links). */
  text: string;
}

export const ACCENTS: Record<StaffAccent, AccentStyles> = {
  emerald: {
    railActive: "bg-emerald-400/10 text-emerald-200", railIndicator: "bg-emerald-400",
    railEyebrow: "text-emerald-300", railGlow: "from-emerald-500/25",
    tileIcon: "bg-emerald-500/10 text-emerald-600 ring-emerald-500/20",
    tileHover: "hover:ring-emerald-500/40", pillActive: "bg-emerald-500/10 text-emerald-700",
    text: "text-emerald-600",
  },
  violet: {
    railActive: "bg-violet-400/10 text-violet-200", railIndicator: "bg-violet-400",
    railEyebrow: "text-violet-300", railGlow: "from-violet-500/25",
    tileIcon: "bg-violet-500/10 text-violet-600 ring-violet-500/20",
    tileHover: "hover:ring-violet-500/40", pillActive: "bg-violet-500/10 text-violet-700",
    text: "text-violet-600",
  },
  teal: {
    railActive: "bg-teal-400/10 text-teal-200", railIndicator: "bg-teal-400",
    railEyebrow: "text-teal-300", railGlow: "from-teal-500/25",
    tileIcon: "bg-teal-500/10 text-teal-600 ring-teal-500/20",
    tileHover: "hover:ring-teal-500/40", pillActive: "bg-teal-500/10 text-teal-700",
    text: "text-teal-600",
  },
  rose: {
    railActive: "bg-rose-400/10 text-rose-200", railIndicator: "bg-rose-400",
    railEyebrow: "text-rose-300", railGlow: "from-rose-500/25",
    tileIcon: "bg-rose-500/10 text-rose-600 ring-rose-500/20",
    tileHover: "hover:ring-rose-500/40", pillActive: "bg-rose-500/10 text-rose-700",
    text: "text-rose-600",
  },
  blue: {
    railActive: "bg-blue-400/10 text-blue-200", railIndicator: "bg-blue-400",
    railEyebrow: "text-blue-300", railGlow: "from-blue-500/25",
    tileIcon: "bg-blue-500/10 text-blue-600 ring-blue-500/20",
    tileHover: "hover:ring-blue-500/40", pillActive: "bg-blue-500/10 text-blue-700",
    text: "text-blue-600",
  },
  amber: {
    railActive: "bg-amber-400/10 text-amber-200", railIndicator: "bg-amber-400",
    railEyebrow: "text-amber-300", railGlow: "from-amber-500/25",
    tileIcon: "bg-amber-500/10 text-amber-600 ring-amber-500/20",
    tileHover: "hover:ring-amber-500/40", pillActive: "bg-amber-500/10 text-amber-700",
    text: "text-amber-600",
  },
  orange: {
    railActive: "bg-orange-400/10 text-orange-200", railIndicator: "bg-orange-400",
    railEyebrow: "text-orange-300", railGlow: "from-orange-500/25",
    tileIcon: "bg-orange-500/10 text-orange-600 ring-orange-500/20",
    tileHover: "hover:ring-orange-500/40", pillActive: "bg-orange-500/10 text-orange-700",
    text: "text-orange-600",
  },
  indigo: {
    railActive: "bg-indigo-400/10 text-indigo-200", railIndicator: "bg-indigo-400",
    railEyebrow: "text-indigo-300", railGlow: "from-indigo-500/25",
    tileIcon: "bg-indigo-500/10 text-indigo-600 ring-indigo-500/20",
    tileHover: "hover:ring-indigo-500/40", pillActive: "bg-indigo-500/10 text-indigo-700",
    text: "text-indigo-600",
  },
  pink: {
    railActive: "bg-pink-400/10 text-pink-200", railIndicator: "bg-pink-400",
    railEyebrow: "text-pink-300", railGlow: "from-pink-500/25",
    tileIcon: "bg-pink-500/10 text-pink-600 ring-pink-500/20",
    tileHover: "hover:ring-pink-500/40", pillActive: "bg-pink-500/10 text-pink-700",
    text: "text-pink-600",
  },
  cyan: {
    railActive: "bg-cyan-400/10 text-cyan-200", railIndicator: "bg-cyan-400",
    railEyebrow: "text-cyan-300", railGlow: "from-cyan-500/25",
    tileIcon: "bg-cyan-500/10 text-cyan-600 ring-cyan-500/20",
    tileHover: "hover:ring-cyan-500/40", pillActive: "bg-cyan-500/10 text-cyan-700",
    text: "text-cyan-600",
  },
  sky: {
    railActive: "bg-sky-400/10 text-sky-200", railIndicator: "bg-sky-400",
    railEyebrow: "text-sky-300", railGlow: "from-sky-500/25",
    tileIcon: "bg-sky-500/10 text-sky-600 ring-sky-500/20",
    tileHover: "hover:ring-sky-500/40", pillActive: "bg-sky-500/10 text-sky-700",
    text: "text-sky-600",
  },
  fuchsia: {
    railActive: "bg-fuchsia-400/10 text-fuchsia-200", railIndicator: "bg-fuchsia-400",
    railEyebrow: "text-fuchsia-300", railGlow: "from-fuchsia-500/25",
    tileIcon: "bg-fuchsia-500/10 text-fuchsia-600 ring-fuchsia-500/20",
    tileHover: "hover:ring-fuchsia-500/40", pillActive: "bg-fuchsia-500/10 text-fuchsia-700",
    text: "text-fuchsia-600",
  },
};

// ─── Nav schema ──────────────────────────────────────────────────────────────

/** Resolves a display string from the active i18n dictionary. */
export type LabelResolver = (t: Translations) => string;

/** A single destination in a portal's navigation tree. */
export interface StaffNavItem {
  href: string;
  icon: LucideIcon;
  label: LabelResolver;
  /** Highlight only on exact pathname match (index routes with children). */
  exact?: boolean;
  /** `false` renders the item disabled with a lock (module not shipped yet). */
  ready?: boolean;
}

/** A labelled section of nav items ("People", "Stock", …). */
export interface StaffNavGroup {
  /** Omit for the top-level ungrouped block (e.g. Dashboard). */
  label?: LabelResolver;
  items: StaffNavItem[];
}

/** Where the portal's tile appears on the /staff-portal hub. */
export type HubGroup = "clinical" | "operations" | "business" | "workforce";

export type StaffPortalId =
  | "doctor" | "frontdesk" | "lab" | "bloodBank" | "employee" | "pharmacy"
  | "billing" | "hr" | "inventory" | "operations" | "nurse" | "grievance"
  | "analytics" | "commandCentre" | "whatsappCentre" | "ipd" | "hub";

export interface StaffPortalDef {
  id: StaffPortalId;
  accent: StaffAccent;
  icon: LucideIcon;
  /** Landing route (sidebar brand + user-menu "portal home" link). */
  homeHref: string;
  /** Where Logout redirects (portal-branded staff login). */
  loginRedirect: string;
  name: LabelResolver;
  description: LabelResolver;
  /**
   * Roles whose hub tile is unlocked and who see this portal in the switcher
   * and the command palette. Mirrors the pre-redesign hub access lists.
   */
  roles: StaffRole[];
  nav: StaffNavGroup[];
  /** Hub section; omitted for the hub pseudo-portal itself. */
  hubGroup?: HubGroup;
}

// ─── Registry ────────────────────────────────────────────────────────────────

export const STAFF_PORTALS: Record<StaffPortalId, StaffPortalDef> = {
  doctor: {
    id: "doctor", accent: "emerald", icon: Stethoscope,
    homeHref: "/doctor/dashboard", loginRedirect: "/staff-login?portal=doctor",
    name: (t) => t.staffPortal.cards.doctor.title,
    description: (t) => t.staffPortal.cards.doctor.description,
    roles: ["doctor"], hubGroup: "clinical",
    nav: [
      { items: [{ href: "/doctor/dashboard", icon: LayoutDashboard, label: (t) => t.doctor.nav.dashboard }] },
      {
        label: (t) => t.staffShell.groups.clinic,
        items: [
          // Exact-match so the legacy board doesn't also light up on /queue/today.
          { href: "/doctor/queue", icon: ClipboardList, label: (t) => t.doctor.nav.queue, exact: true },
          { href: "/doctor/queue/today", icon: Timer, label: (t) => t.doctor.nav.queueToday },
          { href: "/doctor/patients", icon: Users, label: (t) => t.doctor.nav.patients },
          { href: "/doctor/prescriptions", icon: FileSignature, label: (t) => t.doctor.nav.prescriptions },
        ],
      },
      {
        label: (t) => t.staffShell.groups.ward,
        items: [{ href: "/doctor/ipd", icon: BedDouble, label: (t) => t.doctor.nav.ipd }],
      },
      {
        label: (t) => t.staffShell.groups.planning,
        items: [{ href: "/doctor/schedule", icon: CalendarClock, label: (t) => t.doctor.nav.schedule }],
      },
    ],
  },

  frontdesk: {
    id: "frontdesk", accent: "violet", icon: MonitorCheck,
    homeHref: "/frontdesk", loginRedirect: "/staff-login?portal=frontdesk",
    name: (t) => t.staffPortal.cards.frontdesk.title,
    description: (t) => t.staffPortal.cards.frontdesk.description,
    roles: ["front_desk", "admin"], hubGroup: "operations",
    nav: [
      { items: [{ href: "/frontdesk", icon: LayoutDashboard, label: (t) => t.frontDesk.nav.dashboard, exact: true }] },
      {
        label: (t) => t.staffShell.groups.patients,
        items: [
          { href: "/frontdesk/patients", icon: UserSearch, label: (t) => t.frontDesk.nav.patients },
          { href: "/frontdesk/book", icon: CalendarPlus, label: (t) => t.frontDesk.nav.book },
          { href: "/frontdesk/checkin", icon: CheckSquare, label: (t) => t.frontDesk.nav.checkin },
        ],
      },
      {
        label: (t) => t.staffShell.groups.desk,
        items: [
          { href: "/frontdesk/billing", icon: Receipt, label: (t) => t.frontDesk.nav.billing },
          { href: "/frontdesk/enquiry", icon: Search, label: (t) => t.frontDesk.nav.enquiry },
        ],
      },
      {
        // FD1 — the IPD front door (docs/ipd-portal-design.md §4.1).
        label: (t) => t.staffShell.groups.ward,
        items: [
          { href: "/frontdesk/admissions", icon: ClipboardPlus, label: (t) => t.frontDesk.nav.admissionRequests, exact: true },
          { href: "/frontdesk/admissions/admit", icon: UserPlus, label: (t) => t.frontDesk.nav.admit },
          { href: "/frontdesk/admissions/beds", icon: BedDouble, label: (t) => t.frontDesk.nav.bedAvailability },
          { href: "/frontdesk/admissions/discharge", icon: DoorOpen, label: (t) => t.frontDesk.nav.dischargeGatePass },
        ],
      },
    ],
  },

  lab: {
    id: "lab", accent: "teal", icon: FlaskConical,
    homeHref: "/lab", loginRedirect: "/staff-login?portal=lab",
    name: (t) => t.staffPortal.cards.lab.title,
    description: (t) => t.staffPortal.cards.lab.description,
    roles: ["admin", "lab_technician", "pathologist"], hubGroup: "clinical",
    nav: [
      { items: [{ href: "/lab", icon: LayoutDashboard, label: (t) => t.lab.nav.dashboard, exact: true }] },
      {
        label: (t) => t.staffShell.groups.worklists,
        items: [
          { href: "/lab/accession", icon: ScanLine, label: (t) => t.lab.nav.accession },
          { href: "/lab/validations", icon: ClipboardCheck, label: (t) => t.lab.nav.validations },
          { href: "/lab/home-collections", icon: Home, label: (t) => t.lab.nav.home },
          { href: "/lab/histopath", icon: Microscope, label: (t) => t.lab.nav.histopath },
          {
            href: "/lab/discharge-clearances", icon: ClipboardList,
            label: (t) => t.ipd.dischargeClearances.title,
          },
        ],
      },
      {
        label: (t) => t.staffShell.groups.quality,
        items: [
          { href: "/lab/qc", icon: Activity, label: (t) => t.lab.nav.qc },
          { href: "/lab/reagents", icon: FlaskRound, label: (t) => t.lab.nav.reagents },
          { href: "/lab/audit", icon: History, label: (t) => t.lab.nav.audit },
        ],
      },
    ],
  },

  bloodBank: {
    id: "bloodBank", accent: "rose", icon: Droplet,
    homeHref: "/blood-bank", loginRedirect: "/staff-login?portal=blood-bank",
    name: (t) => t.staffPortal.cards.bloodBank.title,
    description: (t) => t.staffPortal.cards.bloodBank.description,
    roles: ["admin", "blood_bank_technician", "blood_bank_officer"], hubGroup: "clinical",
    nav: [
      { items: [{ href: "/blood-bank", icon: LayoutDashboard, label: (t) => t.bloodBank.nav.dashboard, exact: true }] },
      {
        label: (t) => t.staffShell.groups.donors,
        items: [
          { href: "/blood-bank/donors", icon: Users, label: (t) => t.bloodBank.nav.donors },
          { href: "/blood-bank/donations", icon: HeartPulse, label: (t) => t.bloodBank.nav.donations },
          { href: "/blood-bank/screening", icon: ShieldCheck, label: (t) => t.bloodBank.nav.screening },
          { href: "/blood-bank/camps", icon: Tent, label: (t) => t.bloodBank.nav.camps },
        ],
      },
      {
        label: (t) => t.staffShell.groups.bank,
        items: [
          { href: "/blood-bank/requests", icon: ClipboardList, label: (t) => t.bloodBank.nav.requests },
          { href: "/blood-bank/inventory", icon: Boxes, label: (t) => t.bloodBank.nav.inventory },
          { href: "/blood-bank/analytics", icon: BarChart3, label: (t) => t.bloodBank.nav.analytics },
        ],
      },
    ],
  },

  employee: {
    id: "employee", accent: "blue", icon: Users,
    homeHref: "/employee", loginRedirect: "/staff-login?portal=employee",
    name: (t) => t.staffPortal.cards.employee.title,
    description: (t) => t.staffPortal.cards.employee.description,
    roles: ["employee", "hr_manager", "payroll_admin", "admin"], hubGroup: "workforce",
    nav: [
      { items: [{ href: "/employee", icon: LayoutDashboard, label: (t) => t.employee.nav.dashboard, exact: true }] },
      {
        label: (t) => t.staffShell.groups.me,
        items: [
          { href: "/employee/profile", icon: UserCircle, label: (t) => t.employee.nav.profile },
          { href: "/employee/attendance", icon: CalendarClock, label: (t) => t.employee.nav.attendance },
          { href: "/employee/leave", icon: CalendarDays, label: (t) => t.employee.nav.leave },
          { href: "/employee/payslips", icon: Receipt, label: (t) => t.employee.nav.payslips },
          // Not shipped yet — rendered locked. Flip `ready` as each page lands.
          { href: "/employee/licenses", icon: BadgeCheck, label: (t) => t.employee.nav.licenses, ready: false },
          { href: "/employee/roster", icon: CalendarRange, label: (t) => t.employee.nav.roster, ready: false },
        ],
      },
      {
        label: (t) => t.staffShell.groups.growth,
        items: [
          { href: "/employee/credentials", icon: ShieldCheck, label: (t) => t.employee.nav.credentials },
          { href: "/employee/performance", icon: Star, label: (t) => t.employee.nav.performance },
          { href: "/employee/training", icon: GraduationCap, label: (t) => t.employee.nav.training },
        ],
      },
      {
        label: (t) => t.staffShell.groups.money,
        items: [
          { href: "/employee/reimbursements", icon: Receipt, label: (t) => t.employee.nav.reimbursements },
          { href: "/employee/loans", icon: Landmark, label: (t) => t.employee.nav.loans },
        ],
      },
    ],
  },

  pharmacy: {
    id: "pharmacy", accent: "amber", icon: Pill,
    homeHref: "/pharmacy", loginRedirect: "/staff-login",
    name: (t) => t.staffPortal.cards.pharmacy.title,
    description: (t) => t.staffPortal.cards.pharmacy.description,
    roles: ["pharmacist"], hubGroup: "clinical",
    nav: [
      {
        items: [
          { href: "/pharmacy", icon: LayoutDashboard, label: (t) => t.staffShell.nav.pharmacyDesk, exact: true },
          { href: "/pharmacy/audit", icon: History, label: (t) => t.staffShell.nav.pharmacyAudit },
          { href: "/pharmacy/counter-display", icon: Tv, label: (t) => t.staffShell.nav.pharmacyCounter },
          {
            href: "/pharmacy/discharge-clearances", icon: ClipboardList,
            label: (t) => t.ipd.dischargeClearances.title,
          },
        ],
      },
    ],
  },

  billing: {
    id: "billing", accent: "emerald", icon: IndianRupee,
    homeHref: "/billing/dashboard", loginRedirect: "/staff-login",
    name: (t) => t.staffPortal.cards.billing.title,
    description: (t) => t.staffPortal.cards.billing.description,
    roles: ["finance", "billing_exec", "cashier", "admin"], hubGroup: "business",
    nav: [
      {
        items: [
          { href: "/billing/dashboard", icon: LayoutDashboard, label: (t) => t.billingPortal.nav.dashboard },
          { href: "/billing/accounts", icon: Receipt, label: (t) => t.billingPortal.nav.accounts },
          { href: "/billing/claims", icon: ShieldCheck, label: (t) => t.billingPortal.nav.claims },
          { href: "/billing/day-close", icon: CalendarCheck, label: (t) => t.billingPortal.nav.dayClose },
          { href: "/billing", icon: Settings2, label: (t) => t.billingPortal.nav.config, exact: true },
        ],
      },
    ],
  },

  hr: {
    id: "hr", accent: "indigo", icon: Briefcase,
    homeHref: "/hr", loginRedirect: "/staff-login",
    name: (t) => t.staffPortal.cards.hr.title,
    description: (t) => t.staffPortal.cards.hr.description,
    roles: ["hr_manager", "admin"], hubGroup: "workforce",
    nav: [
      {
        label: (t) => t.staffShell.groups.people,
        items: [
          { href: "/hr", icon: Users, label: (t) => t.staffShell.nav.hrDirectory, exact: true },
          { href: "/hr/onboarding", icon: UserPlus, label: (t) => t.staffShell.nav.hrOnboarding },
          { href: "/hr/recruitment", icon: UserSearch, label: (t) => t.staffShell.nav.hrRecruitment },
          { href: "/hr/exits", icon: DoorOpen, label: (t) => t.staffShell.nav.hrExits },
        ],
      },
      {
        label: (t) => t.staffShell.groups.timePay,
        items: [
          { href: "/hr/leave", icon: CalendarDays, label: (t) => t.staffShell.nav.hrLeave },
          // Exact so /hr/payroll/anomalies highlights only its own AI entry below.
          { href: "/hr/payroll", icon: Wallet, label: (t) => t.staffShell.nav.hrPayroll, exact: true },
          { href: "/hr/reimbursements", icon: Receipt, label: (t) => t.staffShell.nav.hrReimbursements },
          { href: "/hr/loans", icon: Landmark, label: (t) => t.staffShell.nav.hrLoans },
        ],
      },
      {
        label: (t) => t.staffShell.groups.clinicalWorkforce,
        items: [
          { href: "/hr/credentialing", icon: BadgeCheck, label: (t) => t.staffShell.nav.hrCredentialing },
          { href: "/hr/rostering", icon: CalendarRange, label: (t) => t.staffShell.nav.hrRostering },
          { href: "/hr/duty", icon: PhoneCall, label: (t) => t.staffShell.nav.hrDuty },
          { href: "/hr/locum", icon: UserCog, label: (t) => t.staffShell.nav.hrLocum },
        ],
      },
      {
        label: (t) => t.staffShell.groups.growthQuality,
        items: [
          { href: "/hr/performance", icon: Star, label: (t) => t.staffShell.nav.hrPerformance },
          { href: "/hr/training", icon: GraduationCap, label: (t) => t.staffShell.nav.hrTraining },
          { href: "/hr/nabh", icon: ShieldCheck, label: (t) => t.staffShell.nav.hrNabh },
        ],
      },
      {
        label: (t) => t.staffShell.groups.aiTools,
        items: [
          { href: "/hr/copilot", icon: Sparkles, label: (t) => t.staffShell.nav.hrCopilot },
          { href: "/hr/attrition", icon: AlertTriangle, label: (t) => t.staffShell.nav.hrAttrition },
          { href: "/hr/payroll/anomalies", icon: LineChart, label: (t) => t.staffShell.nav.hrPayrollAnomalies },
        ],
      },
    ],
  },

  inventory: {
    id: "inventory", accent: "orange", icon: Boxes,
    homeHref: "/inventory", loginRedirect: "/staff-login",
    name: (t) => t.staffPortal.cards.inventory.title,
    description: (t) => t.staffPortal.cards.inventory.description,
    roles: ["inventory_manager", "store_keeper", "procurement_officer", "admin"],
    hubGroup: "business",
    nav: [
      { items: [{ href: "/inventory", icon: LayoutDashboard, label: (t) => t.inventory.nav.dashboard, exact: true }] },
      {
        label: (t) => t.staffShell.groups.stock,
        items: [
          { href: "/inventory/items", icon: Boxes, label: (t) => t.inventory.nav.items },
          { href: "/inventory/receive", icon: ClipboardCheck, label: (t) => t.inventory.nav.receive },
          { href: "/inventory/indents", icon: ArrowLeftRight, label: (t) => t.inventory.nav.indents },
          { href: "/inventory/counts", icon: CheckSquare, label: (t) => t.inventory.nav.counts },
          { href: "/inventory/expiry", icon: Hourglass, label: (t) => t.inventory.nav.expiry },
        ],
      },
      {
        label: (t) => t.staffShell.groups.procurement,
        items: [
          { href: "/inventory/vendors", icon: Building2, label: (t) => t.inventory.nav.vendors },
          { href: "/inventory/requisitions", icon: FileText, label: (t) => t.inventory.nav.requisitions },
          { href: "/inventory/purchase-orders", icon: ShoppingCart, label: (t) => t.inventory.nav.purchaseOrders },
          { href: "/inventory/returns", icon: Undo2, label: (t) => t.inventory.nav.returns },
        ],
      },
      {
        label: (t) => t.staffShell.groups.compliance,
        items: [
          { href: "/inventory/recalls", icon: AlertTriangle, label: (t) => t.inventory.nav.recalls },
          { href: "/inventory/cold-chain", icon: Thermometer, label: (t) => t.inventory.nav.coldChain },
          { href: "/inventory/controlled", icon: LockKeyhole, label: (t) => t.inventory.nav.controlled },
        ],
      },
      {
        label: (t) => t.staffShell.groups.insights,
        items: [
          { href: "/inventory/analytics", icon: LineChart, label: (t) => t.inventory.nav.analytics },
          { href: "/inventory/forecasts", icon: Sparkles, label: (t) => t.inventory.nav.forecasts },
        ],
      },
    ],
  },

  operations: {
    id: "operations", accent: "blue", icon: BarChart3,
    homeHref: "/operations", loginRedirect: "/staff-login",
    name: (t) => t.staffPortal.cards.operations.title,
    description: (t) => t.staffPortal.cards.operations.description,
    roles: ["admin"], hubGroup: "operations",
    nav: [
      {
        items: [
          { href: "/operations", icon: LayoutDashboard, label: (t) => t.staffShell.nav.opsDashboard, exact: true },
          { href: "/operations/alerts", icon: AlertTriangle, label: (t) => t.staffShell.nav.opsAlerts },
          { href: "/operations/flow", icon: ArrowLeftRight, label: (t) => t.staffShell.nav.opsFlow },
        ],
      },
    ],
  },

  nurse: {
    id: "nurse", accent: "pink", icon: HeartPulse,
    homeHref: "/nurse", loginRedirect: "/staff-login",
    name: (t) => t.staffPortal.cards.nurse.title,
    description: (t) => t.staffPortal.cards.nurse.description,
    roles: ["nurse"], hubGroup: "clinical",
    nav: [
      { items: [{ href: "/nurse", icon: HeartPulse, label: (t) => t.staffShell.nav.nurseBoard }] },
    ],
  },

  ipd: {
    id: "ipd", accent: "fuchsia", icon: BedDouble,
    homeHref: "/ipd", loginRedirect: "/staff-login?portal=ipd",
    name: (t) => t.staffPortal.cards.ipd.title,
    description: (t) => t.staffPortal.cards.ipd.description,
    // UX-level hub/switcher visibility only (see file header). `housekeeping`
    // is included so turnover staff can reach the hub tile at all — their
    // per-page access is narrowed to /ipd/housekeeping by that page's own
    // <AdminGuard>, matching the backend's get_current_housekeeping scope.
    roles: ["ipd_coordinator", "admin", "front_desk", "nurse", "housekeeping"],
    hubGroup: "clinical",
    nav: [
      { items: [{ href: "/ipd", icon: LayoutDashboard, label: (t) => t.ipd.nav.dashboard, exact: true }] },
      {
        label: (t) => t.staffShell.groups.ward,
        items: [
          { href: "/ipd/beds", icon: BedDouble, label: (t) => t.ipd.nav.beds },
          { href: "/ipd/admissions", icon: ClipboardPlus, label: (t) => t.ipd.nav.admissions },
          { href: "/ipd/transfers", icon: ArrowLeftRight, label: (t) => t.ipd.nav.transfers },
          { href: "/ipd/discharges", icon: DoorOpen, label: (t) => t.ipd.nav.discharges },
          { href: "/ipd/ot", icon: CalendarClock, label: (t) => t.ipd.nav.ot },
        ],
      },
      {
        label: (t) => t.staffShell.groups.desk,
        items: [
          { href: "/ipd/housekeeping", icon: Brush, label: (t) => t.ipd.nav.housekeeping },
          { href: "/ipd/reports", icon: BarChart3, label: (t) => t.ipd.nav.reports },
        ],
      },
    ],
  },

  grievance: {
    id: "grievance", accent: "rose", icon: MessageSquareWarning,
    homeHref: "/admin/grievances", loginRedirect: "/staff-login",
    name: (t) => t.staffPortal.cards.grievance.title,
    description: (t) => t.staffPortal.cards.grievance.description,
    roles: ["admin"], hubGroup: "operations",
    nav: [
      {
        items: [
          { href: "/admin/grievances", icon: MessageSquareWarning, label: (t) => t.staffShell.nav.grievances },
          { href: "/admin/feedback", icon: ClipboardList, label: (t) => t.staffShell.nav.feedbackBuilder },
        ],
      },
    ],
  },

  analytics: {
    id: "analytics", accent: "sky", icon: LineChart,
    homeHref: "/analytics", loginRedirect: "/staff-login",
    name: (t) => t.staffPortal.cards.analytics.title,
    description: (t) => t.staffPortal.cards.analytics.description,
    roles: ["leadership_analytics", "admin"], hubGroup: "operations",
    nav: [
      {
        items: [
          { href: "/analytics", icon: LineChart, label: (t) => t.staffShell.nav.analytics, exact: true },
          { href: "/analytics/experience", icon: HeartPulse, label: (t) => t.staffShell.nav.experience },
        ],
      },
    ],
  },

  commandCentre: {
    id: "commandCentre", accent: "cyan", icon: Radio,
    homeHref: "/command-centre", loginRedirect: "/staff-login",
    name: (t) => t.staffPortal.cards.commandCentre.title,
    description: (t) => t.staffPortal.cards.commandCentre.description,
    roles: ["command_centre", "admin"], hubGroup: "operations",
    nav: [
      { items: [{ href: "/command-centre", icon: Radio, label: (t) => t.staffShell.nav.commandCentre }] },
    ],
  },

  /**
   * Aria-on-WhatsApp Phase 7. A sibling of `commandCentre` rather than a tab
   * inside it: the two channels share an audience (`command_centre`/`admin`)
   * but not a shape — six tabs, different filters, and a conversation
   * drill-down that has no voice equivalent. Folding it in would make one page
   * own two channels' state.
   */
  whatsappCentre: {
    id: "whatsappCentre", accent: "emerald", icon: MessageCircle,
    homeHref: "/whatsapp-centre", loginRedirect: "/staff-login",
    name: (t) => t.staffPortal.cards.whatsappCentre.title,
    description: (t) => t.staffPortal.cards.whatsappCentre.description,
    roles: ["command_centre", "admin"], hubGroup: "operations",
    nav: [
      {
        items: [
          {
            href: "/whatsapp-centre",
            icon: MessageCircle,
            label: (t) => t.staffShell.nav.whatsappCentre,
          },
        ],
      },
    ],
  },

  /**
   * Pseudo-portal for hub-level chrome (/staff-portal, /staff/profile).
   * Empty nav → StaffShell renders topbar-only, no sidebar rail.
   */
  hub: {
    id: "hub", accent: "blue", icon: LayoutGrid,
    homeHref: "/staff-portal", loginRedirect: "/staff-login",
    name: (t) => t.staffShell.hubName,
    description: (t) => t.staffPortal.subtitle,
    roles: [], nav: [],
  },
};

/** Hub sections in display order (clinical work first). */
export const HUB_GROUPS: HubGroup[] = ["clinical", "operations", "business", "workforce"];

/** Tile order within the hub — mirrors the pre-redesign card order per group. */
export const HUB_PORTAL_ORDER: StaffPortalId[] = [
  "doctor", "nurse", "ipd", "pharmacy", "lab", "bloodBank",
  "frontdesk", "operations", "grievance", "commandCentre", "whatsappCentre", "analytics",
  "billing", "inventory",
  "employee", "hr",
];

/** True when `role` unlocks `portal` (admin lists are explicit per portal). */
export function portalAllowed(portal: StaffPortalDef, role: string | null): boolean {
  return !!role && role !== "patient" && portal.roles.includes(role as StaffRole);
}

/** Active-state test shared by the rail, drawer, and breadcrumb. */
export function isActivePath(pathname: string, href: string, exact?: boolean): boolean {
  return exact ? pathname === href : pathname === href || pathname.startsWith(href + "/");
}

/** Flattened nav items for a portal (breadcrumb + palette source). */
export function flattenNav(portal: StaffPortalDef): StaffNavItem[] {
  return portal.nav.flatMap((g) => g.items);
}

/**
 * Best breadcrumb match for the current pathname — the *longest* nav href
 * that prefixes it, so `/hr/payroll/anomalies` resolves to the anomalies
 * entry rather than Payroll.
 */
export function findBreadcrumbItem(
  portal: StaffPortalDef,
  pathname: string,
): StaffNavItem | undefined {
  let best: StaffNavItem | undefined;
  for (const item of flattenNav(portal)) {
    if (item.ready === false) continue;
    const matches = item.exact
      ? pathname === item.href
      : pathname === item.href || pathname.startsWith(item.href + "/");
    if (matches && (!best || item.href.length > best.href.length)) best = item;
  }
  return best;
}
