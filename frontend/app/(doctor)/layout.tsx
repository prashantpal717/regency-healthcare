import { DoctorGuard } from "@/components/guards/DoctorGuard";
import { DoctorShell } from "@/components/doctor/shell/DoctorShell";

export default function DoctorLayout({ children }: { children: React.ReactNode }) {
  return (
    <DoctorGuard>
      <DoctorShell>{children}</DoctorShell>
    </DoctorGuard>
  );
}
