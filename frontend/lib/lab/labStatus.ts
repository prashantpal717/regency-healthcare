/**
 * Badge-variant mapping for lab statuses, priorities, and result flags.
 *
 * Keeps the colour language consistent across the worklist, accession,
 * result-entry, and validation screens. Labels come from i18n
 * (`t.lab.status.*` / `t.lab.priority.*` / `t.lab.flags.*`); this only
 * decides the visual variant.
 */

export type LabBadgeVariant =
  | "default"
  | "secondary"
  | "destructive"
  | "outline"
  | "success"
  | "warning";

export function orderStatusVariant(status: string): LabBadgeVariant {
  switch (status) {
    case "released":
    case "validated":
      return "success";
    case "in_progress":
    case "resulted":
      return "warning";
    case "rejected":
    case "cancelled":
      return "destructive";
    case "collected":
    case "received":
      return "secondary";
    default:
      return "outline"; // ordered
  }
}

export function priorityVariant(priority: string): LabBadgeVariant {
  switch (priority) {
    case "stat":
      return "destructive";
    case "urgent":
      return "warning";
    default:
      return "secondary"; // routine
  }
}

export function flagVariant(flag: string): LabBadgeVariant {
  switch (flag) {
    case "critical":
      return "destructive";
    case "high":
    case "low":
      return "warning";
    default:
      return "success"; // normal
  }
}
