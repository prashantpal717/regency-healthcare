"use client";

import * as React from "react";
import { Eye, EyeOff } from "lucide-react";

import { Input, type InputProps } from "@/components/ui/input";
import { cn } from "@/lib/utils";

export interface PasswordInputProps extends Omit<InputProps, "type"> {
  /** Optional left-side icon (e.g. `Lock` from lucide-react) — matches the existing left-icon inputs. */
  icon?: React.ElementType;
  /** aria-label while the password is hidden (i18n — pass `t.a11y.showPassword`). */
  showLabel?: string;
  /** aria-label while the password is visible (i18n — pass `t.a11y.hidePassword`). */
  hideLabel?: string;
}

/**
 * Password field with a show/hide (eye icon) toggle, matching the pattern
 * already shipped on the staff-login page. Centralised here so every
 * patient-facing password field (register, login, change-password,
 * forgot-password) gets the same behaviour instead of re-implementing the
 * toggle at each call site.
 */
const PasswordInput = React.forwardRef<HTMLInputElement, PasswordInputProps>(
  ({ className, icon: Icon, showLabel = "Show password", hideLabel = "Hide password", ...props }, ref) => {
    const [visible, setVisible] = React.useState(false);

    return (
      <div className="relative">
        {Icon && (
          <Icon
            className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-muted-foreground"
            aria-hidden
          />
        )}
        <Input
          ref={ref}
          type={visible ? "text" : "password"}
          className={cn(Icon && "pl-9", "pr-10", className)}
          {...props}
        />
        <button
          type="button"
          onClick={() => setVisible((v) => !v)}
          aria-label={visible ? hideLabel : showLabel}
          className="absolute right-2 top-1/2 -translate-y-1/2 h-7 w-7 inline-flex items-center justify-center rounded text-muted-foreground hover:text-foreground hover:bg-muted"
        >
          {visible ? <EyeOff className="h-4 w-4" aria-hidden /> : <Eye className="h-4 w-4" aria-hidden />}
        </button>
      </div>
    );
  }
);
PasswordInput.displayName = "PasswordInput";

export { PasswordInput };
