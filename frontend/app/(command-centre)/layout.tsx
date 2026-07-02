/**
 * Layout for the Aria-Voice Command Centre route group.
 *
 * Uses the unified `StaffShell` (cyan accent) like every other staff
 * portal, so voice-ops monitoring shares the same rail/topbar/palette
 * chrome. Role gating stays on the page via
 * `<AdminGuard allow={["command_centre","admin"]}>`.
 */

import { StaffShell } from "@/components/staff/shell/StaffShell";

export default function CommandCentreLayout({ children }: { children: React.ReactNode }) {
  return <StaffShell portalId="commandCentre">{children}</StaffShell>;
}
