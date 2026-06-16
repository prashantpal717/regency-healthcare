/**
 * Badge-variant mapping for blood-bank statuses.
 *
 * Keeps the colour language consistent across the dashboard, donor registry,
 * donation worklist, screening review, and inventory screens. Labels come
 * from i18n (`t.bloodBank.*`); this only decides the visual variant. Mirrors
 * `lib/lab/labStatus.ts`.
 */

export type BloodBankBadgeVariant =
  | "default"
  | "secondary"
  | "destructive"
  | "outline"
  | "success"
  | "warning";

/** Donor registry status. */
export function donorStatusVariant(status: string): BloodBankBadgeVariant {
  switch (status) {
    case "active":
      return "success";
    case "deferred":
      return "warning";
    case "blacklisted":
      return "destructive";
    default:
      return "outline";
  }
}

/** Blood-unit inventory state. */
export function unitStatusVariant(status: string): BloodBankBadgeVariant {
  switch (status) {
    case "available":
      return "success";
    case "reserved":
    case "crossmatched":
      return "warning";
    case "quarantine":
      return "secondary";
    case "discarded":
    case "expired":
      return "destructive";
    default:
      return "outline"; // issued / transfused
  }
}

/** Donation + screening roll-up status. */
export function screeningStatusVariant(status: string): BloodBankBadgeVariant {
  switch (status) {
    case "passed":
    case "completed":
      return "success";
    case "entered":
    case "separated":
    case "collected":
      return "warning";
    case "failed":
    case "discarded":
      return "destructive";
    default:
      return "outline"; // pending
  }
}

/** A single TTI marker result. */
export function markerVariant(result: string): BloodBankBadgeVariant {
  switch (result) {
    case "non_reactive":
      return "success";
    case "reactive":
      return "destructive";
    default:
      return "secondary"; // pending
  }
}

/** Blood group always rendered as a strong red chip — the brand cue. */
export function groupVariant(): BloodBankBadgeVariant {
  return "destructive";
}

// ── Phase 2 — clinical transfusion loop ──────────────────────────────────────

/** Clinical request urgency. */
export function priorityVariant(priority: string): BloodBankBadgeVariant {
  switch (priority) {
    case "emergency":
      return "destructive";
    case "urgent":
      return "warning";
    default:
      return "secondary"; // routine
  }
}

/** Blood-request header status. */
export function requestStatusVariant(status: string): BloodBankBadgeVariant {
  switch (status) {
    case "fulfilled":
      return "success";
    case "issued":
    case "crossmatched":
      return "warning";
    case "reserved":
      return "secondary";
    case "cancelled":
      return "destructive";
    default:
      return "outline"; // pending
  }
}

/** Crossmatch HITL status. */
export function crossmatchStatusVariant(status: string): BloodBankBadgeVariant {
  switch (status) {
    case "reviewed":
      return "success";
    case "rejected":
      return "destructive";
    default:
      return "secondary"; // pending
  }
}

/** Crossmatch / compatibility result. */
export function crossmatchResultVariant(result: string): BloodBankBadgeVariant {
  switch (result) {
    case "compatible":
      return "success";
    case "incompatible":
      return "destructive";
    default:
      return "secondary"; // pending
  }
}

/** Bedside transfusion status. */
export function transfusionStatusVariant(status: string): BloodBankBadgeVariant {
  switch (status) {
    case "completed":
      return "success";
    case "started":
      return "warning";
    case "stopped":
      return "destructive";
    default:
      return "secondary"; // issued
  }
}

/** Donation camp status. */
export function campStatusVariant(status: string): BloodBankBadgeVariant {
  switch (status) {
    case "active":
      return "success";
    case "completed":
      return "secondary";
    case "cancelled":
      return "destructive";
    default:
      return "warning"; // planned
  }
}

/** Adverse-reaction severity. */
export function reactionSeverityVariant(severity: string): BloodBankBadgeVariant {
  switch (severity) {
    case "mild":
      return "warning";
    case "moderate":
    case "severe":
    case "life_threatening":
      return "destructive";
    default:
      return "secondary";
  }
}
