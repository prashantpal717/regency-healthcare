import { Heart } from "lucide-react";

export default function RootLoading() {
  return (
    <div
      className="min-h-screen flex flex-col items-center justify-center gap-4"
      aria-label="Loading, please wait"
    >
      <Heart className="h-10 w-10 text-primary fill-primary animate-pulse" aria-hidden />
      <p className="text-sm text-muted-foreground animate-pulse">Loading...</p>
    </div>
  );
}
