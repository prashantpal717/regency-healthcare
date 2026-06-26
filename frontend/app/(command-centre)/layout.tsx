/**
 * Layout for the Aria-Voice Command Centre route group.
 *
 * Wraps the dashboard in a dark theme scope (`darkMode: "class"`) — this is an
 * internal ops tool, dark-mode-first by design — and centres it in a wide
 * shell. Role gating lives on the page via `<AdminGuard allow={["command_centre","admin"]}>`,
 * mirroring how the other staff portals self-guard.
 */

export default function CommandCentreLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="dark min-h-screen bg-background text-foreground antialiased">
      <main
        id="main-content"
        className="mx-auto w-full max-w-7xl px-4 py-6 sm:px-6 lg:px-8 sm:py-8"
      >
        {children}
      </main>
    </div>
  );
}
