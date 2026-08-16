/**
 * Layout for the WhatsApp Command Centre route group.
 *
 * Uses the unified `StaffShell` (emerald accent) like every other staff portal,
 * so WhatsApp-ops monitoring shares the same rail/topbar/palette chrome. Role
 * gating stays on the page via
 * `<AdminGuard allow={["command_centre","admin"]}>`.
 */

import { StaffShell } from "@/components/staff/shell/StaffShell";

export default function WhatsAppCentreLayout({ children }: { children: React.ReactNode }) {
  return <StaffShell portalId="whatsappCentre">{children}</StaffShell>;
}
