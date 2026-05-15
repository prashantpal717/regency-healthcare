/**
 * Generic UI utilities.
 *
 * Currently exposes a single helper, `cn()`, which merges Tailwind CSS
 * class strings while resolving conflicts. Used by every component in the
 * design system to compose conditional class lists without producing
 * `class="px-4 px-2"` duplicates.
 */

import { clsx, type ClassValue } from "clsx"
import { twMerge } from "tailwind-merge"

/**
 * Merge any number of class-name fragments into a single deduplicated
 * string. Falsy entries are dropped (so conditional classes "just work").
 *
 * - `clsx` flattens arrays / objects / conditionals into a class string.
 * - `tailwind-merge` then collapses Tailwind utility conflicts (the *last*
 *   value wins, matching Tailwind's specificity rules).
 *
 * @example
 * ```tsx
 * <div className={cn("px-4 py-2", isPrimary && "bg-primary", className)} />
 * ```
 */
export function cn(...inputs: ClassValue[]) {
  return twMerge(clsx(inputs))
}
