/** Badge tone for an insurance-claim status (Epic E6). Shared by the
 *  claims queue + claim detail pages. */
export function statusTone(
  status: string,
): "secondary" | "warning" | "success" | "destructive" | "outline" {
  switch (status) {
    case "settled":
    case "approved":
      return "success";
    case "denied":
      return "destructive";
    case "queried":
      return "warning";
    case "submitted":
    case "preauth":
      return "secondary";
    default:
      return "outline";
  }
}
