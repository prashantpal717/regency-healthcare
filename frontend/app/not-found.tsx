import Link from "next/link";
import { Home, Search } from "lucide-react";
import { LogoMark } from "@/components/ui/LogoMark";
import { Button } from "@/components/ui/button";

export default function NotFoundPage() {
  return (
    <div className="min-h-screen flex flex-col">
      {/* Minimal header */}
      <header className="border-b px-6 py-4">
        <Link href="/home" className="inline-flex items-center gap-2 font-bold">
          <LogoMark size="sm" />
          <span className="text-sm font-bold tracking-tight">
            <span className="text-gray-700 dark:text-gray-200">REGENCY</span>{" "}
            <span className="text-blue-600">HEALTH</span>
          </span>
        </Link>
      </header>

      <main
        id="main-content"
        className="flex-1 flex flex-col items-center justify-center px-4 text-center"
      >
        <p className="text-8xl font-black text-primary/20 select-none" aria-hidden>
          404
        </p>
        <h1 className="text-2xl font-bold mt-4 mb-2">Page Not Found</h1>
        <p className="text-muted-foreground max-w-sm mb-8">
          The page you&apos;re looking for doesn&apos;t exist or has been moved.
        </p>
        <div className="flex flex-wrap gap-3 justify-center">
          <Button asChild>
            <Link href="/home">
              <Home className="h-4 w-4 mr-2" aria-hidden />
              Go to Home
            </Link>
          </Button>
          <Button variant="outline" asChild>
            <Link href="/doctors">
              <Search className="h-4 w-4 mr-2" aria-hidden />
              Find a Doctor
            </Link>
          </Button>
        </div>
      </main>
    </div>
  );
}
