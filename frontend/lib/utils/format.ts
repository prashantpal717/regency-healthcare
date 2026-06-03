/**
 * Date / time formatting helpers.
 *
 * All functions are defensive: invalid or empty input returns "" rather than
 * throwing, so a single bad row in an API response can't crash the page.
 */

const TIME_ONLY_RE = /^(\d{1,2}):(\d{2})(?::\d{2})?$/;

/** Build a Date from either an ISO datetime string or a bare "HH:MM" wall clock. */
function toDate(input: string | Date | null | undefined): Date | null {
  if (input == null || input === "") return null;
  if (input instanceof Date) {
    return Number.isNaN(input.getTime()) ? null : input;
  }

  // Bare time strings like "10:00" — anchor to today so Intl.DateTimeFormat
  // can format them. The date portion is irrelevant for formatTime callers.
  const timeMatch = TIME_ONLY_RE.exec(input);
  if (timeMatch) {
    const [, h, m] = timeMatch;
    const d = new Date();
    d.setHours(Number(h), Number(m), 0, 0);
    return d;
  }

  const d = new Date(input);
  return Number.isNaN(d.getTime()) ? null : d;
}

export function formatDate(
  iso: string | Date | null | undefined,
  locale = "en-IN"
): string {
  const d = toDate(iso);
  if (!d) return "";
  return new Intl.DateTimeFormat(locale, {
    day: "numeric",
    month: "short",
    year: "numeric",
  }).format(d);
}

export function formatTime(
  iso: string | Date | null | undefined,
  locale = "en-IN"
): string {
  const d = toDate(iso);
  if (!d) return "";
  return new Intl.DateTimeFormat(locale, {
    hour: "2-digit",
    minute: "2-digit",
    hour12: true,
  }).format(d);
}

export function formatDateTime(
  iso: string | Date | null | undefined,
  locale = "en-IN"
): string {
  const date = formatDate(iso, locale);
  const time = formatTime(iso, locale);
  if (!date && !time) return "";
  if (!time) return date;
  if (!date) return time;
  return `${date}, ${time}`;
}

/**
 * Format an integer-**paise** amount as Indian rupees.
 *
 * Money crosses the API as integer paise (1 rupee = 100 paise) — the E1
 * billing invariant — and is only converted to rupees here, at the UI edge.
 *
 * @param paise   Amount in paise (e.g. 157500 → "₹1,575").
 * @param decimals 0 for whole-rupee display (default), 2 to show paise.
 */
export function formatINR(
  paise: number | null | undefined,
  decimals: 0 | 2 = 0,
): string {
  const rupees = (paise ?? 0) / 100;
  return `₹${rupees.toLocaleString("en-IN", {
    minimumFractionDigits: decimals,
    maximumFractionDigits: decimals,
  })}`;
}

export function daysUntil(iso: string | Date | null | undefined): number {
  const target = toDate(iso);
  if (!target) return 0;
  const now = new Date();
  return Math.ceil((target.getTime() - now.getTime()) / (1000 * 60 * 60 * 24));
}
