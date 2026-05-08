"use client";

import { useEffect } from "react";
import { AlertCircle, RefreshCw, Home } from "lucide-react";
import { Button } from "@/components/ui/button";
import Link from "next/link";

interface Props {
  error: Error & { digest?: string };
  reset: () => void;
}

export default function ErrorPage({ error, reset }: Props) {
  useEffect(() => {
    // Log to error reporting service in production
    console.error("[ErrorBoundary]", error);
  }, [error]);

  return (
    <main
      id="main-content"
      className="min-h-[60vh] flex flex-col items-center justify-center px-4 text-center"
    >
      <div className="h-16 w-16 rounded-full bg-destructive/10 flex items-center justify-center mb-6">
        <AlertCircle className="h-8 w-8 text-destructive" aria-hidden />
      </div>
      <h1 className="text-2xl font-bold mb-2">Something went wrong</h1>
      <p className="text-muted-foreground max-w-sm mb-2">
        An unexpected error occurred. Our team has been notified.
      </p>
      {error.digest && (
        <p className="text-xs text-muted-foreground mb-6 font-mono">
          Error ID: {error.digest}
        </p>
      )}
      <div className="flex flex-wrap gap-3 justify-center">
        <Button onClick={reset}>
          <RefreshCw className="h-4 w-4 mr-2" aria-hidden />
          Try Again
        </Button>
        <Button variant="outline" asChild>
          <Link href="/home">
            <Home className="h-4 w-4 mr-2" aria-hidden />
            Go to Home
          </Link>
        </Button>
      </div>
    </main>
  );
}
