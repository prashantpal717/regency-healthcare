import { LogoMark } from "@/components/ui/LogoMark";

export default function RootLoading() {
  return (
    <div
      className="min-h-screen flex flex-col items-center justify-center gap-4"
      aria-label="Loading, please wait"
    >
      <div className="animate-pulse">
        <LogoMark size="lg" />
      </div>
      <p className="text-sm text-muted-foreground animate-pulse">Loading...</p>
    </div>
  );
}
