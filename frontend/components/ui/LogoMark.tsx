"use client";

import { useId } from "react";
import { cn } from "@/lib/utils";

interface LogoMarkProps {
  className?: string;
  size?: "sm" | "md" | "lg" | "xl";
}

const SIZES = {
  sm: "h-8 w-8",
  md: "h-10 w-10",
  lg: "h-14 w-14",
  xl: "h-20 w-20",
} as const;

export function LogoMark({ className, size = "md" }: LogoMarkProps) {
  const uid = useId().replace(/:/g, "");

  return (
    <svg
      viewBox="0 0 200 200"
      fill="none"
      xmlns="http://www.w3.org/2000/svg"
      className={cn(SIZES[size], className)}
      aria-hidden
    >
      <defs>
        <linearGradient id={`ring-${uid}`} x1="100" y1="0" x2="100" y2="200" gradientUnits="userSpaceOnUse">
          <stop offset="0%"   stopColor="#2563EB" />
          <stop offset="55%"  stopColor="#3B82F6" />
          <stop offset="100%" stopColor="#94A3B8" />
        </linearGradient>
        <linearGradient id={`dot-${uid}`} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%"   stopColor="#3B82F6" />
          <stop offset="100%" stopColor="#1D4ED8" />
        </linearGradient>
      </defs>

      {/* ECG heartbeat line — left */}
      <polyline
        points="4,100 28,100 34,100 39,84 44,116 49,92 54,108 59,100 72,100"
        stroke="#2563EB"
        strokeWidth="2.2"
        strokeLinecap="round"
        strokeLinejoin="round"
        fill="none"
      />

      {/* ECG heartbeat line — right */}
      <polyline
        points="128,100 141,100 146,84 151,116 156,92 161,108 166,100 172,100 196,100"
        stroke="#2563EB"
        strokeWidth="2.2"
        strokeLinecap="round"
        strokeLinejoin="round"
        fill="none"
      />

      {/* Main circle ring */}
      <circle cx="100" cy="100" r="64" stroke={`url(#ring-${uid})`} strokeWidth="3.5" fill="none" />

      {/* Dashed arc accent — upper right */}
      <path
        d="M 141 50 A 64 64 0 0 1 152 73"
        stroke="#3B82F6"
        strokeWidth="3.5"
        strokeDasharray="4.5 3"
        strokeLinecap="round"
        fill="none"
      />

      {/* Node dot — top left */}
      <circle cx="66" cy="40" r="5" fill={`url(#dot-${uid})`} />
      <circle cx="66" cy="40" r="9" fill="#3B82F6" opacity="0.14" />

      {/* Node dot — bottom */}
      <circle cx="60" cy="157" r="4" fill="#94A3B8" />
      <circle cx="60" cy="157" r="7.5" fill="#94A3B8" opacity="0.12" />

      {/* Small accent dot — upper right arc */}
      <circle cx="140" cy="47" r="3.5" fill={`url(#dot-${uid})`} />

      {/* Letter R — dark charcoal, bold geometric */}
      <path
        d="M66 68h22c10 0 18 7 18 16.5 0 8-5 14-13 16L107 130H93L81 104h-2v26H66V68z
           M79 78v16h8c5.5 0 9-3.5 9-8s-3.5-8-9-8H79z"
        fill="#374151"
      />

      {/* Medical cross — vivid blue, centred between R and H */}
      <rect x="100" y="86" width="5.5" height="27" rx="2" fill="#2563EB" />
      <rect x="90"  y="96" width="25"  height="5.5" rx="2" fill="#2563EB" />

      {/* Letter H — vivid blue, bold geometric */}
      <path
        d="M116 68h12v26h14V68h12v62h-12V105h-14v25h-12V68z"
        fill="#2563EB"
      />
    </svg>
  );
}

export function LogoFull({ className }: { className?: string }) {
  return (
    <div className={cn("flex items-center gap-2.5", className)}>
      <LogoMark size="md" />
      <div className="flex flex-col leading-none">
        <span className="text-sm font-bold tracking-tight">
          <span className="text-gray-700 dark:text-gray-200">REGENCY</span>{" "}
          <span className="text-blue-600">HEALTH</span>
        </span>
        <span className="text-[8px] font-semibold tracking-[0.18em] text-muted-foreground uppercase">
          Bharose Ka Specialist
        </span>
      </div>
    </div>
  );
}
