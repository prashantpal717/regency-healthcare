import { Navbar } from "@/components/layout/Navbar";

export default function AdminLayout({ children }: { children: React.ReactNode }) {
  // Each portal owns its own auth gate (via <AdminGuard portal="…">) so this
  // layout stays a thin shell — no shared sidebar, no cross-portal navigation.
  return (
    <div className="min-h-screen flex flex-col">
      <Navbar />
      <main
        id="main-content"
        className="flex-1 w-full max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-8"
      >
        {children}
      </main>
    </div>
  );
}
