"use client";

/**
 * Reusable empty-state card for the patient portal.
 *
 * Replaces lines like `<p>No appointments found</p>` with a polished card:
 *   - Tinted gradient icon chip on top
 *   - Bold title + muted body copy
 *   - Optional CTA button (link or click handler) for the next obvious action
 *
 * Used by Prescriptions / Lab Reports / Billing / Appointments / Notifications
 * to keep "you have nothing here yet" pages visually consistent with the
 * rest of the portal aesthetic.
 */

import Link from "next/link";

import { Card, CardContent } from "@/components/ui/card";
import { Button } from "@/components/ui/button";
import { cn } from "@/lib/utils";

interface PortalEmptyStateProps {
  icon: React.ElementType;
  title: string;
  description?: string;
  /** Tailwind colour class for the icon — defaults to brand blue. */
  iconColor?: string;
  /** Optional primary action. Renders as `<Link>` if `href`, otherwise `<button>`. */
  action?: {
    label: string;
    href?: string;
    onClick?: () => void;
    icon?: React.ElementType;
  };
  className?: string;
}

export function PortalEmptyState({
  icon: Icon,
  title,
  description,
  iconColor = "text-blue-600",
  action,
  className,
}: PortalEmptyStateProps) {
  return (
    <Card className={cn("border-dashed", className)}>
      <CardContent className="py-12 sm:py-16 px-6 text-center">
        {/* Icon chip — gradient halo + the lucide glyph */}
        <div className="relative inline-flex items-center justify-center mb-4">
          <div
            aria-hidden
            className="absolute inset-0 rounded-full bg-blue-500/15 blur-xl"
          />
          <div className="relative h-14 w-14 rounded-2xl bg-gradient-to-br from-blue-500/15 to-blue-500/5 ring-1 ring-blue-500/20 flex items-center justify-center">
            <Icon className={cn("h-7 w-7", iconColor)} aria-hidden />
          </div>
        </div>

        <h3 className="font-semibold text-base text-foreground">{title}</h3>
        {description && (
          <p className="text-sm text-muted-foreground mt-1.5 max-w-sm mx-auto leading-relaxed">
            {description}
          </p>
        )}

        {action && (
          <div className="mt-5">
            {action.href ? (
              <Button asChild>
                <Link href={action.href}>
                  {action.icon && <action.icon className="h-4 w-4 mr-1.5" aria-hidden />}
                  {action.label}
                </Link>
              </Button>
            ) : (
              <Button onClick={action.onClick}>
                {action.icon && <action.icon className="h-4 w-4 mr-1.5" aria-hidden />}
                {action.label}
              </Button>
            )}
          </div>
        )}
      </CardContent>
    </Card>
  );
}
